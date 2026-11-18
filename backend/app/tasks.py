"""Human tasks and discipline queues (T5.2, F4, I12).

A **task** is a human step of a workflow run that is waiting (`step_runs`, kind `human`, status `waiting`). It sits in a **queue** (a discipline:
`structural`, `geotech`, `reviewer`...). Who is in a queue is `queue_members`, set by a county admin or review lead; a queue with no members is open
to all county staff, so a county that has not set queues up still works. A reviewer picks up work from a queue they are in (`claim`); a lead or admin
assigns it to anyone in the queue (`assign`) or takes it back (`release`). Finishing a task is `workflow.complete_human`, allowed to its assignee, to a
member of its queue while nobody has it (that also assigns it), and to a lead or admin.

Routes (`register`): GET /tasks, POST /tasks/{id}/claim|release|assign, GET /queues, PUT /queues/{queue}/members. Actions: `task.read` and `task.claim`
(all county staff), `task.assign` and `queue.manage` (county admin, review lead).
"""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from . import activity, members, workflow
from .models import Membership, Project, QueueMember, StepRun, User, WorkflowRun, now

STAFF = ("county_admin", "review_lead", "reviewer")
LEADS = ("county_admin", "review_lead")
QUEUE = re.compile(r"[a-z0-9_]{1,60}")


def staff_ids(session):
    """{user id: (name, email, role)} of the county's staff with an active membership."""
    rows = session.execute(select(User.id, User.name, User.email, Membership.role).join(Membership, Membership.user_id == User.id)
                           .where(members.ACTIVE, Membership.role.in_(STAFF))).all()
    return {r.id: (r.name, r.email, r.role) for r in rows}


def known_queues():
    """The queue names the shipped workflow templates use."""
    found = set()
    for key in workflow.template_keys():
        found |= {n["queue"] for n in workflow.template(key)["nodes"] if n.get("type") == "human" and n.get("queue")}
    return found


def queue_members(session):
    """{queue: set of user ids}."""
    out = {}
    for row in session.scalars(select(QueueMember)).all():
        out.setdefault(row.queue, set()).add(row.user_id)
    return out


def open_to(who, queue, by_queue):
    """May `who` take work from `queue`? A member; or anyone on the county's staff when the queue has no members."""
    if who.role not in STAFF:
        return False
    people = by_queue.get(queue)
    return not people or who.user.id in people


def _task(session, task_id):
    step = session.scalars(select(StepRun).where(StepRun.id == task_id).with_for_update()).one_or_none()
    run = session.get(WorkflowRun, step.run_id) if step else None
    if step is None or step.kind != "human":
        raise HTTPException(404, "Task not found")
    if step.status != "waiting" or run.status != "running":
        raise HTTPException(409, "This task is not open.")
    return step, run


def _log(session, who, event, step, run, **payload):
    activity.record(session, who, event, project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                    payload={"step": step.node_id, "queue": step.queue, **payload})


def claim(session, who, task_id):
    step, run = _task(session, task_id)
    if step.assignee_user_id and step.assignee_user_id != who.user.id:
        raise HTTPException(409, "Someone else has this task.")
    if not open_to(who, step.queue, queue_members(session)):
        raise HTTPException(403, "You are not in this queue.")
    if step.assignee_user_id != who.user.id:
        step.assignee_user_id, step.assigned_at = who.user.id, now()
        _log(session, who, "task.claimed", step, run)
    return step


def assign(session, who, task_id, user_id):
    step, run = _task(session, task_id)
    people = staff_ids(session)
    if user_id not in people:
        raise HTTPException(422, "That person is not on this county's staff.")
    by_queue = queue_members(session).get(step.queue)
    if by_queue and user_id not in by_queue:
        raise HTTPException(422, "That person is not in this task's queue.")
    if step.assignee_user_id != user_id:
        before = step.assignee_user_id
        step.assignee_user_id, step.assigned_at = user_id, now()
        _log(session, who, "task.assigned", step, run, to=user_id, **({"from": before} if before else {}))
        from . import reminders
        reminders.notify_assigned(session, step, run, user_id, who.user.id)           # "assigned to you" (T5.4, J2)
    return step


def release(session, who, task_id):
    step, run = _task(session, task_id)
    if not step.assignee_user_id:
        return step
    if step.assignee_user_id != who.user.id and who.role not in LEADS:
        raise HTTPException(403, "Only the person who has this task, or a lead, can put it back.")
    _log(session, who, "task.released", step, run, **{"from": step.assignee_user_id})
    step.assignee_user_id, step.assigned_at = None, None
    return step


def may_complete(session, who, step):
    """Who may finish a human step: a lead or admin; its assignee; a member of its queue while nobody has it."""
    if who.role in LEADS:
        return True
    if step.assignee_user_id:
        return step.assignee_user_id == who.user.id
    return open_to(who, step.queue, queue_members(session))


def listing(session, who, *, mine=False, queue=None, unassigned=False):
    """The open tasks `who` may see, oldest first: a lead sees every queue; others see queues they can take work from."""
    by_queue = queue_members(session)
    rows = session.execute(select(StepRun, Project).join(WorkflowRun, WorkflowRun.id == StepRun.run_id).join(Project, Project.id == WorkflowRun.project_id)
                           .where(StepRun.kind == "human", StepRun.status == "waiting", WorkflowRun.status == "running")
                           .order_by((Project.priority == "expedited").desc(), StepRun.due_on.asc().nulls_last(), StepRun.started_at, StepRun.id)).all()
    people = staff_ids(session)
    out = []
    for step, project in rows:
        if who.role not in LEADS and not open_to(who, step.queue, by_queue) and step.assignee_user_id != who.user.id:
            continue
        if queue and step.queue != queue:
            continue
        if mine and step.assignee_user_id != who.user.id:
            continue
        if unassigned and step.assignee_user_id:
            continue
        who_has = people.get(step.assignee_user_id)
        out.append({"id": step.id, "title": step.title, "queue": step.queue, "since": step.started_at, "due_on": step.due_on,
                    "overdue": bool(step.due_on and step.due_on < now().date()),
                    "project": {"id": project.id, "name": project.name, "record_number": project.record_number, "address": project.address, "priority": project.priority},
                    "assignee": {"id": step.assignee_user_id, "name": who_has[0] if who_has else None} if step.assignee_user_id else None,
                    "mine": step.assignee_user_id == who.user.id,
                    "can_claim": not step.assignee_user_id and open_to(who, step.queue, by_queue)})
    return out


def queues(session):
    """Every queue (those templates use and those with members): its members and how many tasks wait in it."""
    by_queue = queue_members(session)
    people = staff_ids(session)
    names = known_queues() | set(by_queue)
    waiting = dict(session.execute(select(StepRun.queue, func.count()).join(WorkflowRun, WorkflowRun.id == StepRun.run_id)
                                   .where(StepRun.kind == "human", StepRun.status == "waiting", WorkflowRun.status == "running").group_by(StepRun.queue)).all())
    return [{"queue": q, "open": q not in by_queue or not by_queue[q], "open_tasks": waiting.get(q, 0),
             "members": [{"user_id": u, "name": people[u][0], "email": people[u][1], "role": people[u][2]} for u in sorted(by_queue.get(q, ()), key=lambda u: people.get(u, ("",))[0]) if u in people]}
            for q in sorted(names)]


def set_members(session, who, queue, user_ids):
    if not QUEUE.fullmatch(queue) or queue not in known_queues() | set(queue_members(session)):
        raise HTTPException(404, "There is no such queue.")
    people = staff_ids(session)
    wanted = set(user_ids)
    if wanted - set(people):
        raise HTTPException(422, "Everyone in a queue must be on this county's staff.")
    have = queue_members(session).get(queue, set())
    session.execute(delete(QueueMember).where(QueueMember.queue == queue, QueueMember.user_id.in_(have - wanted)))
    for u in wanted - have:
        session.add(QueueMember(queue=queue, user_id=u))
    if wanted != have:
        activity.record(session, who, "queue.members_changed", target=("queue", queue),
                        payload={"queue": queue, "added": sorted(wanted - have), "removed": sorted(have - wanted)})


class AssignIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)


class PriorityIn(BaseModel):
    priority: Literal["normal", "expedited"]


class MembersIn(BaseModel):
    user_ids: list[str] = Field(max_length=200)


def register(app, need, get_session):
    from fastapi import Depends

    @app.get("/tasks")
    def list_tasks(mine: bool = False, queue: str | None = None, unassigned: bool = False, who=Depends(need("task.read")), session=Depends(get_session)):
        """The open human tasks the caller may see (a lead sees every queue)."""
        return listing(session, who, mine=mine, queue=queue, unassigned=unassigned)

    @app.post("/tasks/{task_id}/claim")
    def claim_task(task_id: str, who=Depends(need("task.claim")), session=Depends(get_session)):
        claim(session, who, task_id)
        session.commit()
        return {"ok": True}

    @app.post("/tasks/{task_id}/release")
    def release_task(task_id: str, who=Depends(need("task.claim")), session=Depends(get_session)):
        release(session, who, task_id)
        session.commit()
        return {"ok": True}

    @app.post("/tasks/{task_id}/assign")
    def assign_task(task_id: str, body: AssignIn, who=Depends(need("task.assign")), session=Depends(get_session)):
        assign(session, who, task_id, body.user_id)
        session.commit()
        return {"ok": True}

    @app.get("/queues")
    def list_queues(who=Depends(need("task.read")), session=Depends(get_session)):
        return queues(session)

    @app.post("/projects/{project_id}/priority")
    def set_priority(project_id: str, body: PriorityIn, who=Depends(need("task.assign")), session=Depends(get_session)):
        """Flag an application expedited, or back to normal (I14): it sorts first in the queue. A paid expedite is the county's own policy, only recorded here."""
        project = session.get(Project, project_id)
        if project is None:
            raise HTTPException(404, "Project not found")
        if project.priority != body.priority:
            activity.record(session, who, "project.priority_changed", project_id=project.id, target=("project", project.id),
                            payload={"from": project.priority, "to": body.priority})
            project.priority = body.priority
        session.commit()
        return {"priority": project.priority}

    @app.get("/queue-staff")
    def queue_staff(who=Depends(need("queue.manage")), session=Depends(get_session)):
        """The county's staff who can be put in a queue."""
        return sorted(({"user_id": u, "name": v[0], "email": v[1], "role": v[2]} for u, v in staff_ids(session).items()), key=lambda x: x["name"].lower())

    @app.put("/queues/{queue}/members")
    def put_members(queue: str, body: MembersIn, who=Depends(need("queue.manage")), session=Depends(get_session)):
        set_members(session, who, queue, body.user_ids)
        session.commit()
        return queues(session)
