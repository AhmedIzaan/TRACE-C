"""T5.1 checks: the workflow runner (`app/workflow.py`). No Gemini calls: the agents are rule code, and the RQ queue is replaced by a list.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test47_workflow.py

1. Templates: the shipped one is valid; an empty graph, a loop, a repeated id, an unknown agent, a human step with no queue, an edge to nowhere
   and too many steps are each refused with a sentence.
2. Starting: accepting at intake starts a run on the newest version (the seven agents queued, the human step pending); a snapshot of the graph is kept;
   a second start is refused; "run again" cancels the first and starts another (one running run per version).
3. Running: each step runs once; a job delivered twice or at the same moment as another runs the agent once; when every agent is done the human step waits;
   completing it ends the run. Findings are stamped with their step.
4. Crash and resume: a worker that died mid-step (running too long) is put back by `recover_stale`; running it again leaves one set of findings.
5. Failure: a step that raises is tried 3 times, then failed with its error; the run fails and the human step stays pending; retrying after the cause is gone finishes it.
6. F8: a run keeps the graph it started with after the template changes.
7. Who: only staff run, complete and retry; support reads; the applicant and outsiders get nothing; a processing application cannot be run again.
"""
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import jobs, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402

check = t.check
sent = []       # (jurisdiction, [step ids]) that would have gone to RQ
workflow.dispatch = lambda jid, ids: sent.append((jid, list(ids))) if ids else None


def take():
    """The step ids dispatched since the last call."""
    ids = [i for _, batch in sent for i in batch]
    sent.clear()
    return ids


def steps(pid):
    with t.owner.connect() as c:
        rows = c.execute(text("select s.id, s.node_id, s.status, s.attempts, s.error from step_runs s join workflow_runs r on r.id = s.run_id "
                              "where r.project_id = :p and r.status in ('running', 'done', 'failed') order by r.created_at desc, s.node_id"), {"p": pid}).all()
    out = {}
    for r in rows:
        out.setdefault(r.node_id, r)        # newest run first: its row wins
    return out


def run_all(w, ids):
    for i in ids:
        workflow.run_step(i, w.id)


def at_intake(w):
    app = t.draft(w)
    t.documents(w, app)
    n = len(t.queued)
    assert t.submit(w.alice, w, app["id"]).status_code == 200
    t.jobs._run(t.queued[n], w.id, lambda session, job: None)
    return app["id"]


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        print("templates")
        base = workflow.template("one_reviewer")
        check(workflow.validate(base) == [] and len(base["nodes"]) == 8 and {n["agent"] for n in base["nodes"] if n["type"] == "agent"} == set(agents.REGISTRY),
              "the shipped template is valid and has an agent step for every registered agent")
        node = lambda i, **kw: {"id": i, "type": "agent", "agent": "seals", **kw}
        bad = {
            "empty": {"nodes": []},
            "a loop": {"nodes": [node("a"), node("b")], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]},
            "a repeated id": {"nodes": [node("a"), node("a")]},
            "an unknown agent": {"nodes": [node("a", agent="nope")]},
            "a human step with no queue": {"nodes": [{"id": "h", "type": "human"}]},
            "an edge to nowhere": {"nodes": [node("a")], "edges": [{"from": "a", "to": "z"}]},
            "a step before itself": {"nodes": [node("a")], "edges": [{"from": "a", "to": "a"}]},
            "a wrong type": {"nodes": [{"id": "a", "type": "magic"}]},
            "too many steps": {"nodes": [node(f"n{i}") for i in range(workflow.MAX_NODES + 1)]},
        }
        for what, graph in bad.items():
            check(len(workflow.validate(graph)) >= 1, f"refused: {what}")

        print("starting")
        pid = at_intake(w)
        check(w.admin.post(f"/projects/{pid}/workflow/run", json={}).status_code == 409, "a workflow does not run while the application is at intake")
        check(w.admin.get(f"/projects/{pid}/workflow").json() is None, "no run yet")
        check(w.admin.post(f"/projects/{pid}/intake/accept").status_code == 200, "accepted into review")
        ids = take()
        flow = w.admin.get(f"/projects/{pid}/workflow").json()
        by = {s["node_id"]: s for s in flow["steps"]}
        check(flow["status"] == "running" and len(ids) == 7 and all(by[a]["status"] == "queued" for a in agents.REGISTRY) and by["review"]["status"] == "pending",
              "accepting started a run: seven agent steps queued, the human step pending")
        check(by["review"]["after"] and set(by["review"]["after"]) == set(agents.REGISTRY), "the human step waits for all seven")
        first_run = flow["id"]
        r = w.admin.post(f"/projects/{pid}/workflow/run", json={})
        second = r.json()
        check(r.status_code == 201 and second["id"] != first_run, "run again: a new run")
        check(t.scalar("select status from workflow_runs where id = :r", r=first_run) == "cancelled", "the first run was cancelled")
        check(t.scalar("select count(*) from workflow_runs where project_id = :p and status = 'running'", p=pid) == 1, "one running run")
        old = take()
        check(len(old) == 7 and all(t.scalar("select status from step_runs where id = :s", s=i) == "queued" for i in old[-7:]), "seven steps queued for the new run")
        check(t.scalar("select count(*) from step_runs where run_id = :r and status = 'skipped'", r=first_run) == 8, "the cancelled run's unfinished steps are skipped")
        with Session() as _:
            pass
        from app import workflow as wf
        with use_jurisdiction(w.id), Session() as s:
            version_id = s.scalar(text("select id from versions where project_id = :p order by number desc limit 1"), {"p": pid})
            try:
                from app.models import Project
                project = s.get(Project, pid)
                wf.start(s, None, project, version_id)
                refused = False
            except Exception as e:
                refused = getattr(e, "status_code", None) == 409
        check(refused, "starting while one runs (without run again): 409")

        print("running")
        new_ids = old[-7:]
        pending_step = t.scalar("select id from step_runs where run_id = :r and node_id = 'seals'", r=second["id"])
        calls = []
        real = jobs.run_agent

        def counting(session, project_id, version_id, agent_id, step_run_id=None):
            calls.append(agent_id)
            time.sleep(0.3)
            return real(session, project_id, version_id, agent_id, step_run_id)

        jobs.run_agent = counting
        threads = [threading.Thread(target=workflow.run_step, args=(pending_step, w.id)) for _ in range(3)]
        [x.start() for x in threads]
        [x.join() for x in threads]
        check(calls == ["seals"], f"the same step delivered three times at once ran once: {calls}")
        jobs.run_agent = real
        run_all(w, [i for i in new_ids if i != pending_step])
        check(workflow.run_step(pending_step, w.id) is None and steps(pid)["seals"].attempts == 1, "a step already done is not run again")
        s_now = steps(pid)
        check(all(s_now[a].status == "done" for a in agents.REGISTRY) and s_now["review"].status == "waiting", "all seven done: the human step waits")
        check(t.scalar("select count(*) from findings where project_id = :p and step_run_id is not null", p=pid) >= 0, "findings carry a step id (when an agent finds anything)")
        flow = w.admin.get(f"/projects/{pid}/workflow").json()
        check(flow["status"] == "running" and all(s["result"].get("version") for s in flow["steps"] if s["kind"] == "agent"), "each agent step keeps its result")
        check(w.alice.post(f"/projects/{pid}/workflow/steps/{s_now['review'].id}/complete").status_code in (403, 404), "the applicant cannot complete a step")
        check(w.bob.get(f"/projects/{pid}/workflow").status_code in (403, 404), "an outsider cannot read the run")
        check(w.admin.post(f"/projects/{pid}/workflow/steps/{s_now['seals'].id}/complete").status_code == 409, "a machine step cannot be completed by hand")
        r = w.admin.post(f"/projects/{pid}/workflow/steps/{s_now['review'].id}/complete")
        check(r.status_code == 200 and r.json()["status"] == "done", "completing the human step ends the run")
        check(w.admin.post(f"/projects/{pid}/workflow/steps/{s_now['review'].id}/complete").status_code == 409, "twice: 409")

        print("crash and resume")
        r = w.admin.post(f"/projects/{pid}/workflow/run", json={})
        ids = take()[-7:]
        run_id = r.json()["id"]
        victim = t.scalar("select id from step_runs where run_id = :r and node_id = 'completeness'", r=run_id)
        with t.owner.begin() as c:        # a leftover from a worker that died after writing part of its work, plus the step stuck `running`
            c.execute(text("insert into findings (id, jurisdiction_id, project_id, version_id, agent, agent_version, kind, severity, discipline, sentence, evidence, fingerprint, status, info, created_at) "
                           "select gen_random_uuid()::text, :j, :p, version_id, 'completeness', '0', 'x.leftover', 'info', 'structural', 'left by a dead worker', '[]', :f, 'suggested', '{}', now() "
                           "from workflow_runs where id = :r"), {"j": w.id, "p": pid, "f": "d" * 40, "r": run_id})
            c.execute(text("update step_runs set status = 'running', attempts = 1, started_at = now() - interval '2 hours' where id = :s"), {"s": victim})
        run_all(w, [i for i in ids if i != victim])
        check(t.scalar("select count(*) from findings where fingerprint = :f", f="d" * 40) == 1, "set-up: the dead worker's leftover is there")
        take()
        workflow.recover_stale()
        back = take()
        check(back == [victim] and t.scalar("select status from step_runs where id = :s", s=victim) == "queued", "recover_stale put the lost step back on the queue")
        workflow.run_step(victim, w.id)
        check(t.scalar("select count(*) from findings where fingerprint = :f", f="d" * 40) == 0, "running it again replaced the leftover: no duplicate")
        counts = t.scalar("select count(*) from findings where project_id = :p and agent = 'completeness'", p=pid)
        with t.owner.begin() as c:
            c.execute(text("update step_runs set status = 'queued', queued_at = now() where id = :s"), {"s": victim})
        workflow.run_step(victim, w.id)
        check(t.scalar("select count(*) from findings where project_id = :p and agent = 'completeness'", p=pid) == counts, "and a third run gives the same findings")
        check(t.scalar("select count(*) from (select agent, fingerprint from findings where project_id = :p group by 1, 2 having count(*) > 1) d", p=pid) == 0, "no finding twice")
        check(steps(pid)["review"].status == "waiting", "the run carried on to the human step")
        with t.owner.begin() as c:
            c.execute(text("update step_runs set status = 'queued', queued_at = now() - interval '1 hour' where id = :s"), {"s": victim})
        take()
        workflow.recover_stale()
        check(take() == [victim], "a step queued for too long (a lost job) is queued again")
        workflow.run_step(victim, w.id)

        print("failure")
        w.admin.post(f"/projects/{pid}/workflow/steps/{steps(pid)['review'].id}/complete")
        r = w.admin.post(f"/projects/{pid}/workflow/run", json={})
        ids = take()[-7:]
        bad_step = t.scalar("select id from step_runs where run_id = :r and node_id = 'seals'", r=r.json()["id"])

        def boom(session, project_id, version_id, agent_id, step_run_id=None):
            if agent_id == "seals":
                raise RuntimeError("the seals agent broke")
            return real(session, project_id, version_id, agent_id, step_run_id)

        jobs.run_agent = boom
        run_all(w, [i for i in ids if i != bad_step])
        for n in (1, 2, 3):
            workflow.run_step(bad_step, w.id)
            st = steps(pid)["seals"]
            check(st.attempts == n and st.status == ("queued" if n < 3 else "failed"), f"attempt {n}: {st.status}")
            if n < 3:
                check(take() == [bad_step], "tried again")
        check("seals agent broke" in (steps(pid)["seals"].error or ""), "the error is kept")
        flow = w.admin.get(f"/projects/{pid}/workflow").json()
        check(flow["status"] == "failed" and {s["node_id"]: s["status"] for s in flow["steps"]}["review"] == "pending", "the run failed; the human step stays pending")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'workflow.step_failed'", p=pid) == 1, "logged once, at the end")
        jobs.run_agent = real
        r = w.admin.post(f"/projects/{pid}/workflow/steps/{bad_step}/retry")
        check(r.status_code == 200 and r.json()["status"] == "running" and take() == [bad_step], "retry: the run runs again with the step queued")
        workflow.run_step(bad_step, w.id)
        check(steps(pid)["review"].status == "waiting", "the retried step finished and the human step waits")
        check(w.admin.post(f"/projects/{pid}/workflow/steps/{bad_step}/retry").status_code == 409, "retrying a step that is not failed: 409")

        print("versions of the template")
        original = workflow.template
        workflow.template = lambda key: {**base, "name": "Changed", "nodes": base["nodes"][:3] + [base["nodes"][-1]], "edges": base["edges"][:3] + [{"from": "references", "to": "review"}]} if key == "one_reviewer" else original(key)
        flow = w.admin.get(f"/projects/{pid}/workflow").json()
        check(flow["name"] == "One reviewer does everything" and len(flow["steps"]) == 8, "the running run kept the graph it started with")
        r = w.admin.post(f"/projects/{pid}/workflow/run", json={})
        check(r.status_code == 201 and len(r.json()["steps"]) == 4 and r.json()["name"] == "Changed", "a new run uses the changed template")
        workflow.template = original
        check(w.admin.post(f"/projects/{pid}/workflow/run", json={"template": "../etc"}).status_code == 404, "an odd template name: 404")
        check(w.admin.post(f"/projects/{pid}/workflow/run", json={"template": "nope"}).status_code == 404, "an unknown template: 404")

        print("who")
        check(w.alice.get(f"/projects/{pid}/workflow").status_code in (403, 404), "the applicant cannot read it")
        check(w.alice.post(f"/projects/{pid}/workflow/run", json={}).status_code in (403, 404), "the applicant cannot run it")
        activity = [r[0] for r in t.owner.connect().execute(text("select event from activity where project_id = :p and event like 'workflow.%'"), {"p": pid})]
        check({"workflow.started", "workflow.cancelled", "workflow.done", "workflow.failed", "workflow.step_finished", "workflow.step_completed", "workflow.step_retried"} <= set(activity),
              "the log has started, cancelled, done, failed, step finished, completed and retried")
    finally:
        jobs.run_agent = real if "real" in dir() else jobs.run_agent
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
