"""T10.2 checks: supervisor reports (`GET /reports/summary`, `app/supervisor_reports.py`). No Gemini calls: the history is written directly.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test62_reports.py

Two approved applications (two rounds and one round), one at intake, one in review with an overdue person's task; decisions of reviewers on findings of two checks.
1. Backlog by state, tasks waiting and overdue. 2. Days per round (average and median) and submission to the first decision at intake. 3. Rounds per approved application.
4. Findings confirmed, edited and dismissed per check, by each finding's newest decision (reopened ones not counted). 5. The window narrows the numbers; only a lead or admin reads;
nothing is per person.
"""
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice = w.admin, w.alice
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)
        t0 = datetime.now(timezone.utc) - timedelta(days=20)
        day = lambda n: t0 + timedelta(days=n)
        mk = lambda name: admin.post("/projects", json={"name": name, "jurisdiction": "x"}).json()["id"]
        p1, p2, p3, p4 = mk("One"), mk("Two"), mk("Three"), mk("Four")
        version = lambda p: t.scalar("select id from versions where project_id = :p", p=p)

        def act(p, event, at, to=None):
            with t.owner.begin() as c:
                c.execute(text("insert into activity (id, jurisdiction_id, project_id, actor_kind, actor_user_id, event, payload, created_at) values (gen_random_uuid()::text, :j, :p, 'user', :u, :e, cast(:pl as jsonb), :at)"),
                          {"j": w.id, "p": p, "u": lead_u.id, "e": event, "pl": '{"to": "%s"}' % to if to else "{}", "at": at})

        def round_(p, number, at, comments=1):
            with t.owner.begin() as c:
                c.execute(text("insert into rounds (id, jurisdiction_id, project_id, version_id, number, released_by, released_at, comment_count) values (gen_random_uuid()::text, :j, :p, :v, :n, :u, :at, :c)"),
                          {"j": w.id, "p": p, "v": version(p), "n": number, "u": lead_u.id, "at": at, "c": comments})

        act(p1, "application.submitted", day(0)); act(p1, "application.state_changed", day(1), "in_review"); round_(p1, 1, day(4))
        act(p1, "application.state_changed", day(6), "in_review"); round_(p1, 2, day(8)); act(p1, "application.approved", day(9))
        act(p2, "application.submitted", day(2)); act(p2, "application.state_changed", day(3), "in_review"); round_(p2, 1, day(8)); act(p2, "application.approved", day(9))
        with t.owner.begin() as c:
            c.execute(text("update projects set state = 'approved' where id in (:a, :b)"), {"a": p1, "b": p2})
            c.execute(text("update projects set state = 'intake' where id = :p"), {"p": p3})
            run = str(uuid.uuid4())
            c.execute(text("insert into workflow_runs (id, jurisdiction_id, project_id, version_id, template_key, graph, status, created_at) values (:r, :j, :p, :v, 'one_reviewer', '{}', 'running', now())"),
                      {"r": run, "j": w.id, "p": p4, "v": version(p4)})
            c.execute(text("insert into step_runs (id, jurisdiction_id, run_id, node_id, kind, title, queue, status, attempts, result, created_at, due_on) values (gen_random_uuid()::text, :j, :r, 'review', 'human', 'Review', 'reviewer', 'waiting', 0, '{}', now(), current_date - 2)"),
                      {"j": w.id, "r": run})
            c.execute(text("insert into step_runs (id, jurisdiction_id, run_id, node_id, kind, title, queue, status, attempts, result, created_at, due_on) values (gen_random_uuid()::text, :j, :r, 'review2', 'human', 'Review again', 'reviewer', 'waiting', 0, '{}', now(), current_date + 5)"),
                      {"j": w.id, "r": run})

        def decide(agent, fp, decision, at, project=None):
            with t.owner.begin() as c:
                c.execute(text("insert into finding_decisions (id, jurisdiction_id, project_id, version_id, agent, fingerprint, decision, sentence, decided_by, created_at) values (gen_random_uuid()::text, :j, :p, :v, :a, :f, :d, 's', :u, :at)"),
                          {"j": w.id, "p": project or p4, "v": version(project or p4), "a": agent, "f": fp, "d": decision, "u": rev_u.id, "at": at})

        decide("seals", "f1", "confirmed", day(10)); decide("seals", "f2", "confirmed", day(10)); decide("seals", "f2", "dismissed", day(11))
        decide("seals", "f3", "edited", day(11)); decide("seals", "f4", "confirmed", day(11)); decide("seals", "f4", "reopened", day(12))
        decide("references", "g1", "confirmed", day(12))
        decide("references", "old", "dismissed", datetime.now(timezone.utc) - timedelta(days=300), project=p1)

        print("the numbers")
        r = lead.get("/reports/summary")
        j = r.json()
        check(r.status_code == 200 and j["days"] == 90, "a lead reads the summary (90 days)")
        b = j["backlog"]
        check(b["by_state"]["intake"] == 1 and b["by_state"]["in_review"] == 1 and b["closed"]["approved"] == 2 and b["open_total"] == 2, f"backlog: one at intake, one in review, two approved ({b})")
        check(b["tasks_waiting"] == 2 and b["tasks_overdue"] == 1, "two tasks waiting, one overdue")
        rd = j["rounds"]
        check(rd["released"] == 3 and rd["average_days"] == 3.3 and rd["median_days"] == 3.0, f"days per round: three rounds, average 3.3, median 3 ({rd})")
        ii = rd["submission_to_intake_decision_days"]
        check(ii["count"] == 2 and ii["average"] == 1.0, f"submission to the decision at intake: two, one day each ({ii})")
        pa = j["rounds_per_application"]
        check(pa["approved"] == 2 and pa["average_rounds"] == 1.5 and pa["distribution"] == {"1": 1, "2": 1, "3+": 0}, f"rounds per approved application: 1 and 2 ({pa})")
        f = j["findings"]["by_agent"]
        check(f["seals"] == {"confirmed": 1, "edited": 1, "dismissed": 1, "decided": 3, "dismissed_share": 0.333}, f"seals: by each finding's newest decision, reopened not counted ({f['seals']})")
        check(f["references"]["decided"] == 1 and f["references"]["confirmed"] == 1, "references: the dismissal 300 days ago is outside the window")
        check(j["findings"]["decided"] == 4 and j["findings"]["dismissed"] == 1, "and the totals")
        check("by_user" not in str(j) and rev_u.id not in str(j) and lead_u.id not in str(j), "nothing is per person")

        print("window and who")
        check(lead.get("/reports/summary", params={"days": 1}).json()["rounds"]["released"] == 0, "a one-day window has no rounds")
        check(lead.get("/reports/summary", params={"days": 365}).json()["findings"]["by_agent"]["references"]["decided"] == 2, "a year takes in the old dismissal")
        check(lead.get("/reports/summary", params={"days": 0}).status_code == 422, "days must be 1 or more: 422")
        check(admin.get("/reports/summary").status_code == 200, "a county admin reads it")
        check(rev.get("/reports/summary").status_code == 403, "a reviewer cannot")
        check(alice.get("/reports/summary").status_code in (403, 404), "nor the applicant")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
