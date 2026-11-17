"""T5.2 checks: human tasks and discipline queues (`app/tasks.py`). No Gemini calls; the workflow's RQ queue is replaced by a list.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test48_tasks.py

One throwaway county: an admin, a review lead, two reviewers (r1, r2), an applicant; an application in review with a workflow run whose checks are
done, so its human step "Review the findings" (queue `reviewer`) is a waiting task.
1. A queue with no members is open to all staff; the applicant sees nothing. Setting members (lead or admin only; staff only; known queues only)
   closes it to everyone else: r2 stops seeing the task.
2. Claim: only a queue member; once; someone else's task is 409; claiming again is fine.
3. Assign (lead): only to staff in the queue; a reviewer cannot. Release: the assignee or a lead.
4. Complete: the assignee, a lead, or a member of the queue while nobody has it (which takes it); someone outside the queue or another person's task: 403.
5. Filters (mine, unassigned, queue) and the queue list with its open task count; the log has claimed, assigned, released, members changed.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        users = {n: authkit.new_user(t.owner, n) for n in ("lead", "r1", "r2")}
        authkit.add_membership(t.owner, users["lead"], w.id, "review_lead")
        authkit.add_membership(t.owner, users["r1"], w.id, "reviewer")
        authkit.add_membership(t.owner, users["r2"], w.id, "reviewer")
        admin, lead, r1, r2, alice = w.admin, users["lead"].client(w.slug), users["r1"].client(w.slug), users["r2"].client(w.slug), w.alice
        pid = admin.post("/projects", json={"name": "Task house", "jurisdiction": "x"}).json()["id"]

        def fresh_task():
            run = admin.post(f"/projects/{pid}/workflow/run", json={})
            assert run.status_code == 201, run.text
            with t.owner.begin() as c:
                c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id = :r"), {"r": run.json()["id"]})
                c.execute(text("update step_runs set status = 'waiting', started_at = now() where kind = 'human' and run_id = :r"), {"r": run.json()["id"]})
            return next(s["id"] for s in run.json()["steps"] if s["kind"] == "human")

        task = fresh_task()
        ids = lambda client, **q: [x["id"] for x in client.get("/tasks", params=q).json()]

        print("who sees it")
        check(task in ids(r1) and task in ids(r2) and task in ids(lead) and task in ids(admin), "an open queue: every staff member sees the task")
        check(alice.get("/tasks").status_code in (403, 404) and alice.get("/queues").status_code in (403, 404), "the applicant sees no tasks or queues")
        mine = r1.get("/tasks").json()[0]
        check(mine["queue"] == "reviewer" and mine["project"]["name"] == "Task house" and mine["assignee"] is None and mine["can_claim"], "the task names its queue and application")
        qs = {q["queue"]: q for q in admin.get("/queues").json()}
        check(qs["reviewer"]["open"] and qs["reviewer"]["open_tasks"] == 1 and qs["reviewer"]["members"] == [], "the reviewer queue is open, one task waiting")

        print("queue members")
        check(r1.put("/queues/reviewer/members", json={"user_ids": [users["r1"].id]}).status_code == 403, "a reviewer cannot set members")
        check(lead.put("/queues/nope/members", json={"user_ids": []}).status_code == 404, "an unknown queue: 404")
        check(lead.put("/queues/reviewer/members", json={"user_ids": [w.u["alice"].id]}).status_code == 422, "an applicant cannot be in a queue: 422")
        r = lead.put("/queues/reviewer/members", json={"user_ids": [users["r1"].id]})
        check(r.status_code == 200 and [m["user_id"] for m in {q["queue"]: q for q in r.json()}["reviewer"]["members"]] == [users["r1"].id], "the lead sets the queue to r1")
        check(task in ids(r1) and task not in ids(r2) and task in ids(lead), "r1 and the lead see it; r2 no longer does")
        check(lead.put("/queues/reviewer/members", json={"user_ids": [users["r1"].id]}).status_code == 200, "setting the same members again is fine")

        staff = lead.get("/queue-staff").json()
        check({x["user_id"] for x in staff} >= {users["lead"].id, users["r1"].id, users["r2"].id} and w.u["alice"].id not in {x["user_id"] for x in staff}
              and r1.get("/queue-staff").status_code == 403, "the lead lists the county's staff for the queues (not applicants); a reviewer cannot")

        print("claim")
        check(r2.post(f"/tasks/{task}/claim").status_code == 403, "r2 is not in the queue: 403")
        check(r1.post(f"/tasks/{task}/claim").status_code == 200 and t.scalar("select assignee_user_id from step_runs where id = :s", s=task) == users["r1"].id, "r1 claims it")
        check(r1.post(f"/tasks/{task}/claim").status_code == 200 and t.scalar("select count(*) from activity where event = 'task.claimed' and target_id = :s", s=task) == 1,
              "claiming again changes nothing and is logged once")
        check(lead.post(f"/tasks/{task}/claim").status_code == 409, "someone else's task: 409")
        check(r1.get("/tasks", params={"mine": True}).json()[0]["mine"] and ids(r1, unassigned=True) == [], "filters: mine has it, unassigned does not")

        print("assign and release")
        check(r1.post(f"/tasks/{task}/assign", json={"user_id": users["r1"].id}).status_code == 403, "a reviewer cannot assign")
        check(lead.post(f"/tasks/{task}/assign", json={"user_id": users["r2"].id}).status_code == 422, "r2 is not in the queue: 422")
        check(lead.post(f"/tasks/{task}/assign", json={"user_id": w.u["alice"].id}).status_code == 422, "an applicant: 422")
        lead.put("/queues/reviewer/members", json={"user_ids": [users["r1"].id, users["r2"].id]})
        check(lead.post(f"/tasks/{task}/assign", json={"user_id": users["r2"].id}).status_code == 200 and t.scalar("select assignee_user_id from step_runs where id = :s", s=task) == users["r2"].id,
              "the lead assigns it to r2 once r2 is in the queue")
        check(r1.post(f"/tasks/{task}/release").status_code == 403, "r1 does not have it, so cannot put it back")
        check(lead.post(f"/tasks/{task}/release").status_code == 200 and t.scalar("select assignee_user_id from step_runs where id = :s", s=task) is None, "the lead puts it back")
        check(r2.post(f"/tasks/{task}/claim").status_code == 200 and r2.post(f"/tasks/{task}/release").status_code == 200, "r2 claims then releases its own")

        print("complete")
        r1.post(f"/tasks/{task}/claim")
        check(r2.post(f"/projects/{pid}/workflow/steps/{task}/complete").status_code == 403, "another reviewer cannot finish r1's task")
        check(alice.post(f"/projects/{pid}/workflow/steps/{task}/complete").status_code in (403, 404), "the applicant cannot")
        check(r1.post(f"/projects/{pid}/workflow/steps/{task}/complete").status_code == 200 and task not in ids(r1), "the assignee finishes it: it leaves the list")
        t2 = fresh_task()
        check(t2 in ids(r2) and r2.post(f"/projects/{pid}/workflow/steps/{t2}/complete").status_code == 200 and t.scalar("select assignee_user_id from step_runs where id = :s", s=t2) == users["r2"].id,
              "a queue member finishes an unassigned task, which takes it")
        t3 = fresh_task()
        lead.put("/queues/reviewer/members", json={"user_ids": [users["r1"].id]})
        check(r2.post(f"/projects/{pid}/workflow/steps/{t3}/complete").status_code == 403, "outside the queue: cannot finish")
        check(lead.post(f"/projects/{pid}/workflow/steps/{t3}/complete").status_code == 200, "a lead can finish any task")
        check(r1.post(f"/tasks/{t3}/claim").status_code == 409 and r1.post(f"/tasks/nope/claim").status_code == 404, "a finished task cannot be claimed (409); an unknown one is 404")

        print("priority")
        other = admin.post("/projects", json={"name": "Rush house", "jurisdiction": "x"}).json()["id"]
        run = admin.post(f"/projects/{other}/workflow/run", json={}).json()
        with t.owner.begin() as c:
            c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id = :r"), {"r": run["id"]})
            c.execute(text("update step_runs set status = 'waiting', started_at = now() + interval '1 hour' where kind = 'human' and run_id = :r"), {"r": run["id"]})
        rush = next(s["id"] for s in run["steps"] if s["kind"] == "human")
        t4 = fresh_task()
        order = ids(admin)
        check(order.index(t4) < order.index(rush), "set-up: the older task comes before the newer one")
        check(r1.post(f"/projects/{other}/priority", json={"priority": "expedited"}).status_code == 403, "a reviewer cannot flag a priority")
        check(lead.post(f"/projects/{other}/priority", json={"priority": "urgent"}).status_code == 422, "a value that is not normal or expedited: 422")
        check(lead.post(f"/projects/{other}/priority", json={"priority": "expedited"}).json() == {"priority": "expedited"}, "a lead flags it expedited")
        order = ids(admin)
        listed = {x["id"]: x for x in admin.get("/tasks").json()}
        check(order.index(rush) < order.index(t4) and listed[rush]["project"]["priority"] == "expedited", "an expedited application's task comes first")
        check(admin.get(f"/projects/{other}").json()["priority"] == "expedited", "the application carries its priority")
        lead.post(f"/projects/{other}/priority", json={"priority": "expedited"})
        check(t.scalar("select count(*) from activity where event = 'project.priority_changed' and project_id = :p", p=other) == 1, "the change is logged once")
        lead.post(f"/projects/{other}/priority", json={"priority": "normal"})
        check(ids(admin).index(t4) < ids(admin).index(rush), "back to normal: the order follows the dates again")

        print("lists and the log")
        check(t4 in ids(admin, queue="reviewer") and ids(admin, queue="geotech") == [] and t4 in ids(r1, unassigned=True), "filters: by queue, unassigned")
        check({q["queue"]: q for q in admin.get("/queues").json()}["reviewer"]["open_tasks"] == 2, "the queue counts its open tasks")
        events = {r[0] for r in t.owner.connect().execute(text("select event from activity where jurisdiction_id = :j and event like 'task.%' or event = 'queue.members_changed'"), {"j": w.id})}
        check({"task.claimed", "task.assigned", "task.released", "queue.members_changed"} <= events, "the log has claimed, assigned, released and members changed")
        check(t.scalar("select count(*) from activity where event = 'queue.members_changed' and payload->>'queue' = 'reviewer'") >= 3, "each change of members is logged")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
