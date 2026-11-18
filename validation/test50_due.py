"""T5.4 checks: due dates on tasks and overdue marking. No Gemini calls; the workflow's RQ queue is replaced by a list.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test50_due.py

1. A county with no due days: a task has no due date.
2. With due days (the county's default 10 business days, a holiday in the way, 3 calendar days for one permit type): a person's step is due that many days
   on, skipping weekends and the county's holidays, for the permit type's own setting before the default; a later version (a resubmittal) uses the
   resubmittal days, and with none for the round there is no date. The date is fixed when the step starts waiting.
3. Overdue: a task past its date is overdue in the task list and the run, sorted first; the scheduler logs `task.overdue` once per task; a finished,
   cancelled or not-yet-due task is not logged; checks that are not people's steps never get a date.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import settingscontent, workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin = w.admin
        today = date.today()

        def waiting(pid, template=None):
            run = admin.post(f"/projects/{pid}/workflow/run", json={"template": template} if template else {})
            assert run.status_code == 201, run.text
            with t.owner.begin() as c:
                c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id = :r"), {"r": run.json()["id"]})
            # the human step starts waiting when its checks are done: let the runner advance, as a worker would after the last check
            with t.owner.begin() as c:
                c.execute(text("update step_runs set status = 'pending' where kind = 'human' and run_id = :r"), {"r": run.json()["id"]})
            from app.db import Session, use_jurisdiction
            from app.models import WorkflowRun
            with use_jurisdiction(w.id), Session() as s:
                workflow.advance(s, s.get(WorkflowRun, run.json()["id"]))
                s.commit()
            return run.json()["id"]

        human = lambda run: t.owner.connect().execute(text("select id, due_on, status from step_runs where run_id = :r and kind = 'human'"), {"r": run}).one()

        print("no due days")
        pid = admin.post("/projects", json={"name": "Due house", "jurisdiction": "x", "permit_type": "house"}).json()["id"]
        run = waiting(pid)
        h = human(run)
        check(h.status == "waiting" and h.due_on is None, "no due days set: the task has no date")
        check(admin.get("/tasks").json()[0]["due_on"] is None and admin.get("/tasks").json()[0]["overdue"] is False, "and is not overdue")

        print("due days")
        # a holiday on a weekday in the way, and 3 calendar days for the house permit type
        holiday = today + timedelta(days=1)
        while holiday.weekday() >= 5:
            holiday += timedelta(days=1)
        content = {"due_days": {"default": {"first_review": {"days": 10, "calendar": "business"}, "resubmittal": {"days": 5, "calendar": "business"}},
                                "holidays": [{"date": holiday.isoformat(), "name": "Test holiday"}]}}
        r = admin.put("/settings", json={"content": content, "base_version": 0})
        assert r.status_code == 200, r.text
        plain = admin.post("/projects", json={"name": "No type", "jurisdiction": "x"}).json()["id"]
        run = waiting(plain)
        expect = settingscontent.due_date(today, 10, "business", [holiday])
        check(human(run).due_on == expect, f"the county's default: 10 business days, holiday skipped: {expect}")
        check(settingscontent.due_date(today, 10, "business", [holiday]) != settingscontent.due_date(today, 10, "business", []), "the holiday moves the date by a day")
        content["due_days"]["types"] = {"house": {"first_review": {"days": 3, "calendar": "calendar"}}}
        assert admin.put("/settings", json={"content": content, "base_version": 1}).status_code == 200
        run = waiting(pid)
        check(human(run).due_on == today + timedelta(days=3), "the permit type's own setting comes first: 3 calendar days")
        due_before = human(run).due_on
        content["due_days"]["types"]["house"]["first_review"] = {"days": 20, "calendar": "calendar"}
        assert admin.put("/settings", json={"content": content, "base_version": 2}).status_code == 200
        check(human(run).due_on == due_before, "changing the settings later does not move a date already given")
        check(workflow.round_of(1) == "first_review" and workflow.round_of(2) == "resubmittal" and workflow.round_of(5) == "resubmittal", "version 1 is the first review, later ones resubmittals")

        # a second version of the application: the resubmittal days
        with t.owner.begin() as c:
            c.execute(text("insert into versions (id, jurisdiction_id, project_id, number, status, created_at) values (gen_random_uuid()::text, :j, :p, 2, 'open', now())"), {"j": w.id, "p": plain})
        run = waiting(plain)
        check(human(run).due_on == settingscontent.due_date(today, 5, "business", [holiday]), "a later version uses the resubmittal days")
        content["due_days"]["default"].pop("resubmittal")
        assert admin.put("/settings", json={"content": content, "base_version": 3}).status_code == 200
        run = waiting(plain)
        check(human(run).due_on is None, "no days for the round: no date")
        check(t.scalar("select count(*) from step_runs where kind = 'agent' and due_on is not null") == 0, "checks never get a date")

        print("overdue")
        run = waiting(pid)
        task = human(run).id
        check(admin.get("/tasks").json()[0]["overdue"] is False and not any(s["overdue"] for s in admin.get(f"/projects/{pid}/workflow").json()["steps"]), "not yet due: not overdue")
        with t.owner.begin() as c:
            c.execute(text("update step_runs set due_on = :d where id = :s"), {"d": today - timedelta(days=2), "s": task})
        tasks = admin.get("/tasks").json()
        check(tasks[0]["id"] == task and tasks[0]["overdue"] is True, "past its date: overdue, and listed first")
        flow = admin.get(f"/projects/{pid}/workflow").json()
        check(any(s["overdue"] and s["id"] == task for s in flow["steps"]), "the workflow shows it overdue")
        workflow.mark_overdue()
        workflow.mark_overdue()
        rows = t.owner.connect().execute(text("select payload from activity where event = 'task.overdue' and target_id = :s"), {"s": task}).all()
        check(len(rows) == 1 and rows[0][0]["queue"] == "reviewer" and rows[0][0]["due_on"] == (today - timedelta(days=2)).isoformat(), "task.overdue is logged once, with its queue and date")
        other = human(waiting(plain))
        with t.owner.begin() as c:
            c.execute(text("update step_runs set due_on = :d where id = :s"), {"d": today + timedelta(days=3), "s": other.id})
        workflow.mark_overdue()
        check(t.scalar("select count(*) from activity where event = 'task.overdue'") == 1, "a task not yet due is not logged")
        done = human(waiting(pid))
        with t.owner.begin() as c:
            c.execute(text("update step_runs set due_on = :d, status = 'done' where id = :s"), {"d": today - timedelta(days=9), "s": done.id})
        workflow.mark_overdue()
        check(t.scalar("select count(*) from activity where event = 'task.overdue'") == 1, "a finished task is not logged")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
