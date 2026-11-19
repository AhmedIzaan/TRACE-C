"""T5.4 checks: staff emails about tasks (`app/reminders.py`; J2): assigned to you, due soon, overdue, and the daily digest for the leads. No Gemini calls; the workflow's RQ queue is replaced.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test76_reminders.py

1. Assigned: the new assignee is emailed (not when they take it themselves, not twice for the same assignment).
2. Due soon: a waiting task due today or tomorrow is announced once, to the person who has it; not one due later, not a finished one.
3. Overdue: when the task becomes overdue (the same pass that logs `task.overdue`), once. Unassigned: the queue's members; an open queue: only the leads.
4. The digest: one email a day after the set hour to the county admins and review leads while a task is overdue; not before the hour, not twice, not with nothing overdue.
5. The county can switch each off (the settings are checked); every email template renders; the tasks are in the scheduler's list.
"""
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import mailer, reminders, scheduler, settingscontent, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import WorkflowRun  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin = w.admin
        lead_u, rev1_u, rev2_u = (authkit.new_user(t.owner, n) for n in ("lead", "rev1", "rev2"))
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev1_u, w.id, "reviewer")
        authkit.add_membership(t.owner, rev2_u, w.id, "reviewer")
        rev1 = rev1_u.client(w.slug)
        today = date.today()
        emails = {"admin": w.u["admin"].email, "lead": lead_u.email, "rev1": rev1_u.email, "rev2": rev2_u.email}

        def waiting(name):
            pid = admin.post("/projects", json={"name": name, "jurisdiction": "x", "permit_type": "house"}).json()["id"]
            run = admin.post(f"/projects/{pid}/workflow/run", json={})
            assert run.status_code == 201, run.text
            with t.owner.begin() as c:
                c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id = :r"), {"r": run.json()["id"]})
                c.execute(text("update step_runs set status = 'pending' where kind = 'human' and run_id = :r"), {"r": run.json()["id"]})
            with use_jurisdiction(w.id), Session() as s:
                workflow.advance(s, s.get(WorkflowRun, run.json()["id"]))
                s.commit()
            return pid, t.owner.connect().execute(text("select id from step_runs where run_id = :r and kind = 'human'"), {"r": run.json()["id"]}).scalar()

        def due(step, day):
            with t.owner.begin() as c:
                c.execute(text("update step_runs set due_on = :d, overdue_noted_at = null where id = :s"), {"d": day, "s": step})

        def mails(template):
            return sorted(r[0] for r in t.owner.connect().execute(text("select payload->>'to' from outbox where jurisdiction_id = :j and payload->>'template' = :t"), {"j": w.id, "t": template}))

        def county(fn, *args):
            with use_jurisdiction(w.id), Session() as s:
                out = fn(s, *args)
                s.commit()
            return out

        def events(name):
            return t.scalar("select count(*) from activity where jurisdiction_id = :j and event = :e", j=w.id, e=name)

        pid1, step1 = waiting("House one")

        print("assigned to you")
        check(admin.post(f"/tasks/{step1}/assign", json={"user_id": rev1_u.id}).status_code == 200 and mails("task_assigned") == [emails["rev1"]], "assigned by an admin: the new assignee is emailed")
        check(admin.post(f"/tasks/{step1}/assign", json={"user_id": rev1_u.id}).status_code == 200 and len(mails("task_assigned")) == 1, "the same assignment again: no second email")
        check(admin.post(f"/tasks/{step1}/assign", json={"user_id": w.u["admin"].id}).status_code == 200 and len(mails("task_assigned")) == 1, "given to oneself: no email")
        check(rev1.post(f"/tasks/{step1}/claim").status_code == 409, "(set-up: the admin has it now)")
        admin.post(f"/tasks/{step1}/assign", json={"user_id": rev1_u.id})
        check(len(mails("task_assigned")) == 2 and mails("task_assigned") == [emails["rev1"]] * 2, "given to someone else again: they are emailed again")

        print("due soon")
        due(step1, today + timedelta(days=5))
        check(county(reminders.notify_due_soon_county) == 0 and mails("task_due_soon") == [], "due in five days: nothing")
        due(step1, today + timedelta(days=1))
        check(county(reminders.notify_due_soon_county) == 1 and mails("task_due_soon") == [emails["rev1"]], "due tomorrow: the person who has it, once")
        check(county(reminders.notify_due_soon_county) == 0 and len(mails("task_due_soon")) == 1 and events("task.due_soon") == 1, "looking again: nothing more")
        pid2, step2 = waiting("House two")
        due(step2, today)
        check(county(reminders.notify_due_soon_county) == 1 and mails("task_due_soon") == sorted([emails["rev1"], emails["admin"], emails["lead"]]), "due today, unassigned, open queue: only the leads")
        pid3, step3 = waiting("House three")
        with t.owner.begin() as c:
            c.execute(text("update step_runs set status = 'done' where id = :s"), {"s": step3})
        due(step3, today)
        check(county(reminders.notify_due_soon_county) == 0, "a finished task is not announced")

        print("overdue")
        due(step1, today - timedelta(days=1))
        workflow.mark_overdue()
        check(mails("task_overdue") == [emails["rev1"]] and events("task.overdue") >= 1, "overdue and assigned: the assignee, when it is logged")
        workflow.mark_overdue()
        check(len(mails("task_overdue")) == 1, "the next pass: no second email")
        due(step2, today - timedelta(days=2))
        workflow.mark_overdue()
        check(mails("task_overdue") == sorted([emails["rev1"], emails["admin"], emails["lead"]]), "overdue, unassigned, open queue: the leads, not the reviewers")
        assert admin.put("/queues/reviewer/members", json={"user_ids": [rev2_u.id]}).status_code == 200
        pid4, step4 = waiting("House four")
        due(step4, today - timedelta(days=3))
        workflow.mark_overdue()
        check(len(mails("task_overdue")) == 4 and mails("task_overdue").count(emails["rev2"]) == 1, "overdue, unassigned, a queue with members: its members")
        admin.put("/queues/reviewer/members", json={"user_ids": []})

        print("the digest")
        at = lambda hour, days=0: datetime.now(timezone.utc).replace(hour=hour, minute=0) + timedelta(days=days)
        check(county(reminders.digest_county, at(5)) == 0, "before the set hour: nothing")
        n = county(reminders.digest_county, at(15))
        check(n == 2 and mails("overdue_digest") == sorted([emails["admin"], emails["lead"]]), f"after the hour: the leads, one email each ({n})")
        row = t.owner.connect().execute(text("select payload from outbox where jurisdiction_id = :j and payload->>'template' = 'overdue_digest' limit 1"), {"j": w.id}).scalar()
        check(row["context"]["count"] == 3 and len(row["context"]["tasks"]) == 3 and row["context"]["tasks"][0]["days"] >= 1, "it lists the overdue tasks, oldest first, with how late")
        check(county(reminders.digest_county, at(16)) == 0 and len(mails("overdue_digest")) == 2, "the same day: not again")
        for s_ in (step1, step2, step4):
            with t.owner.begin() as c:
                c.execute(text("update step_runs set status = 'done' where id = :s"), {"s": s_})
        check(county(reminders.digest_county, at(15, 1)) == 0, "the next day with nothing overdue: nothing")

        print("the county's choice")
        for key in settingscontent.NOTIFICATIONS:
            check(settingscontent.notification_on({}, key) and settingscontent.notification_on({"notifications": {key: True}}, key) and not settingscontent.notification_on({"notifications": {key: False}}, key), f"{key}: on by default, off when set to false")
        check(admin.put("/settings", json={"content": {"notifications": {"nope": True}}}).status_code == 422 and admin.put("/settings", json={"content": {"notifications": {"task_overdue": "no"}}}).status_code == 422, "an unknown notification or a non-boolean: 422")
        assert admin.put("/settings", json={"content": {"notifications": {"task_assigned": False, "task_due_soon": False, "task_overdue": False, "overdue_digest": False}}}).status_code == 200
        before = {k: len(mails(k)) for k in ("task_assigned", "task_due_soon", "task_overdue", "overdue_digest")}
        pid5, step5 = waiting("House five")
        admin.post(f"/tasks/{step5}/assign", json={"user_id": rev1_u.id})
        due(step5, today)
        county(reminders.notify_due_soon_county)
        due(step5, today - timedelta(days=1))
        workflow.mark_overdue()
        county(reminders.digest_county, at(15, 2))
        check({k: len(mails(k)) for k in before} == before, "all four switched off: no email")
        check(events("task.overdue") >= 4, "(the overdue event is still written: it is the record, the email is the courtesy)")

        print("the pieces")
        ctx = {"name": "Pat", "county": "Test County", "record_number": "HOU-26-0001", "title": "Review the findings", "due": "May 20, 2026", "link": "http://x/queue"}
        for template in ("task_assigned", "task_due_soon", "task_overdue"):
            subject, body, html = mailer.render(template, ctx)
            check(subject and "HOU-26-0001" in body and "May 20, 2026" in body and html and template in mailer.OVERRIDABLE, f"{template} renders, and the county can reword it")
        subject, body, html = mailer.render("overdue_digest", {"name": "Pat", "county": "Test County", "count": 1, "more": 0, "link": "http://x", "tasks": [{"record_number": "R1", "title": "Review", "due": "May 1", "days": 1, "who": "Sam"}]})
        check("1 overdue task in" in subject and "1 day late" in body and "R1" in html, "the digest renders (singular)")
        check(reminders.notify_due_soon in scheduler.TASKS and reminders.send_digests in scheduler.TASKS, "both scheduler tasks are in the list")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
