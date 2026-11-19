"""Staff emails about their tasks (T5.4, J2): given to you, due soon, overdue, and a daily digest of what is overdue for the leads.

All of them are written to the outbox in the caller's transaction (so a rolled-back change sends nothing) and sent by the outbox worker. The county can switch each off (`notifications` in its settings,
`settingscontent.notification_on`; all on by default) and reword the first three (`mailer.OVERRIDABLE`).

**Who gets it.** The person who has the task; if it is unassigned, the members of its queue; if the queue is open to all staff, only the leads (county admins and review leads), who should hand it out: an
open queue never mails everyone.

**Once.** Each notice is an activity event that names the task (`task.due_soon`; `task.overdue` is written by `workflow.mark_overdue`, which calls `notify_overdue`; `task.digest` names the day), and a notice is
not sent twice because the event is already there. "Due soon" means due today or tomorrow and not yet overdue. The digest goes once a day after `DIGEST_HOUR_UTC` while any task is overdue, to the county admins and
review leads, as one email listing up to 15 tasks. Dates are UTC, as the due dates are (county time zones are not built).
"""
from datetime import timedelta

from sqlalchemy import select, text

from . import activity, config, county_settings, members, outbox, settingscontent
from .models import Membership, Project, QueueMember, StepRun, User, WorkflowRun, now

STAFF = ("county_admin", "review_lead", "reviewer")
LEADS = ("county_admin", "review_lead")
DIGEST_LIMIT = 15


def _people(session, roles, ids=None):
    query = select(User.id, User.name, User.email).join(Membership, Membership.user_id == User.id).where(members.ACTIVE, Membership.role.in_(roles), User.disabled_at.is_(None))
    if ids is not None:
        query = query.where(User.id.in_(ids))
    return {r.id: (r.name, r.email) for r in session.execute(query.order_by(User.email)).all()}


def recipients(session, step):
    """`{user id: (name, email)}` for a waiting task: its assignee; else its queue's members; else (an open queue) the leads."""
    if step.assignee_user_id:
        return _people(session, STAFF, [step.assignee_user_id])
    queue = {r.user_id for r in session.scalars(select(QueueMember).where(QueueMember.queue == step.queue)).all()}
    return _people(session, STAFF, queue) if queue else _people(session, LEADS)


def _context(session, step, run, name, county_name):
    project = session.get(Project, run.project_id)
    return {"name": name, "county": county_name, "record_number": (project.record_number or project.name) if project else "", "title": step.title or step.node_id,
            "due": step.due_on.strftime("%B %-d, %Y") if step.due_on else "no date", "link": f"{config.APP_URL}/queue"}


def _county_name(session):
    from .models import Jurisdiction
    return session.get(Jurisdiction, session.execute(text("select current_setting('app.jurisdiction', true)")).scalar()).name


def _mail(session, template, step, run, people):
    county = _county_name(session)
    for name, email in people.values():
        outbox.add(session, "email", {"to": email, "template": template, "context": _context(session, step, run, name, county)})
    return len(people)


def notify_assigned(session, step, run, user_id, by_user_id):
    """The new assignee is told (not when they gave the task to themselves, or when the county switched it off). Returns True when an email was queued."""
    if user_id == by_user_id or not settingscontent.notification_on(county_settings.content_now(session), "task_assigned"):
        return False
    return bool(_mail(session, "task_assigned", step, run, _people(session, STAFF, [user_id])))


def notify_overdue(session, step, run):
    """Called when a task becomes overdue (`workflow.mark_overdue`, once per task)."""
    if not settingscontent.notification_on(county_settings.content_now(session), "task_overdue"):
        return 0
    return _mail(session, "task_overdue", step, run, recipients(session, step))


def _already(session, event, step_id):
    return session.execute(text("select 1 from activity where event = :e and target_id = :t limit 1"), {"e": event, "t": step_id}).first() is not None


def notify_due_soon_county(session, today=None):
    """For this county: tell the people with a task due today or tomorrow, once per task. Returns the number of tasks announced."""
    today = today or now().date()
    if not settingscontent.notification_on(county_settings.content_now(session), "task_due_soon"):
        return 0
    soon = session.scalars(select(StepRun).where(StepRun.kind == "human", StepRun.status == "waiting", StepRun.due_on.is_not(None), StepRun.due_on >= today,
                                                 StepRun.due_on <= today + timedelta(days=1)).with_for_update(skip_locked=True)).all()
    n = 0
    for step in soon:
        run = session.get(WorkflowRun, step.run_id)
        if run.status != "running" or _already(session, "task.due_soon", step.id):
            continue
        activity.record(session, None, "task.due_soon", project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                        payload={"step": step.node_id, "queue": step.queue, "due_on": step.due_on.isoformat(), "assignee": step.assignee_user_id})
        _mail(session, "task_due_soon", step, run, recipients(session, step))
        n += 1
    return n


def digest_county(session, moment=None):
    """For this county: one email to the leads listing the overdue tasks, once a day after DIGEST_HOUR_UTC. Returns how many leads were written to."""
    moment = moment or now()
    if moment.hour < config.DIGEST_HOUR_UTC or not settingscontent.notification_on(county_settings.content_now(session), "overdue_digest"):
        return 0
    day = moment.date().isoformat()
    if session.execute(text("select 1 from activity where event = 'task.digest' and payload ->> 'day' = :d limit 1"), {"d": day}).first():
        return 0
    late = session.scalars(select(StepRun).where(StepRun.kind == "human", StepRun.status == "waiting", StepRun.due_on < moment.date()).order_by(StepRun.due_on, StepRun.id)).all()
    late = [s for s in late if session.get(WorkflowRun, s.run_id).status == "running"]
    if not late:
        return 0
    who = _people(session, LEADS)
    names = {r.id: r.name for r in session.execute(select(User.id, User.name)).all()}
    county = _county_name(session)
    lines = []
    for step in late[:DIGEST_LIMIT]:
        run = session.get(WorkflowRun, step.run_id)
        project = session.get(Project, run.project_id)
        lines.append({"record_number": (project.record_number or project.name) if project else "", "title": step.title or step.node_id, "due": step.due_on.strftime("%B %-d"),
                      "days": (moment.date() - step.due_on).days, "who": names.get(step.assignee_user_id) or f"unassigned ({step.queue})"})
    activity.record(session, None, "task.digest", payload={"day": day, "overdue": len(late), "to": len(who)})
    for name, email in who.values():
        outbox.add(session, "email", {"to": email, "template": "overdue_digest", "context": {"name": name, "county": county, "count": len(late), "tasks": lines,
                                                                                         "more": max(len(late) - DIGEST_LIMIT, 0), "link": f"{config.APP_URL}/queue"}})
    return len(who)


def _each_county(fn):
    from .db import Session, use_jurisdiction
    from .models import Jurisdiction
    with Session() as session:
        ids = session.scalars(select(Jurisdiction.id)).all()
    for county_id in ids:
        with use_jurisdiction(county_id), Session() as session:
            if fn(session):
                session.commit()


def notify_due_soon():
    """Scheduler task: announce tasks due today or tomorrow, in every county."""
    _each_county(notify_due_soon_county)


def send_digests():
    """Scheduler task: the daily digest of overdue tasks to the leads, in every county."""
    _each_county(digest_county)
