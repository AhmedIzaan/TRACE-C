"""T11.5: test runs of a workflow's working copy on an application. Path taken (conditions, would-wait reviews, would-send emails),
findings compared with the live ones, a failed step blocking only its followers, limits and permissions, and above all that the
application is left exactly as it was. No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test82_workflow_test.py
"""
import sys
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "backend")]

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import workflow, workflow_test  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Finding  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents.base import Finding as AgentFinding  # noqa: E402

check = t.check
KEY = "tested_review"
GATED = "custom_" + "1" * 32       # behind a condition that does not match
CHECK = "custom_" + "2" * 32       # after the references check
TELL = "notify_" + "3" * 32        # after the custom check, to the leads


def graph():
    g = workflow.template("structural_geotech")
    g["nodes"] += [
        {"id": "wants_check", "type": "condition", "title": "Run the extra check", "rule": {"==": [{"var": "run_custom"}, True]}},
        {"id": GATED, "type": "custom", "title": "Gated check", "instruction": "Find anything odd.", "reads": ["facts"]},
        {"id": CHECK, "type": "custom", "title": "Bearing check", "instruction": "Check bearing values.", "reads": ["facts"]},
        {"id": TELL, "type": "notify", "title": "Tell the leads", "target": "leads", "queue": "", "subject": "Checked {record_number}",
         "message": "The bearing check ran on {project}."},
    ]
    g["edges"] += [{"from": "wants_check", "to": GATED}, {"from": GATED, "to": "structural_review"},
                   {"from": "references", "to": CHECK}, {"from": CHECK, "to": TELL}, {"from": CHECK, "to": "structural_review"}]
    return {"template": g["key"], "graph": g}


def footprint(project_id):
    """Everything a real run would write for the application."""
    q = {"findings": "select count(*) || ':' || coalesce(string_agg(fingerprint, ',' order by fingerprint), '') from findings where project_id = :p",
         "runs": "select count(*) from workflow_runs where project_id = :p",
         "steps": "select count(*) from step_runs s join workflow_runs r on r.id = s.run_id where r.project_id = :p",
         "outbox": "select count(*) from outbox where payload->'context'->>'link' like '%' || :p",
         "activity": "select count(*) from activity where project_id = :p",
         "decisions": "select count(*) from finding_decisions where project_id = :p"}
    return {k: t.scalar(sql, p=project_id) for k, sql in q.items()}


def steps_of(body):
    return {s["node_id"]: s for s in body["steps"]}


def model_errors():
    """Custom checks ask the model up to three times and say why there was no answer."""
    from app import custom_checks

    class Busy:
        last_error = "503 UNAVAILABLE. This model is currently experiencing high demand."

        def ask(self, prompt, **kwargs):
            self.attempts = kwargs["attempts"]
            return None

    node = {"id": CHECK, "instruction": "Check bearing values.", "reads": ["facts"]}
    model = Busy()
    try:
        custom_checks.evaluate(model, node, "v", [{"evidence": 1}], {1: {}})
    except ValueError as e:
        message = str(e)
    check(model.attempts == 3 and "busy" in message and "3 tries" in message, "a busy model is asked three times and the error says it was busy")
    check("did not answer in time" in custom_checks.no_answer("504 DEADLINE_EXCEEDED.") and "off here" in custom_checks.no_answer("offline: not in the cache")
          and "out of credit" in custom_checks.no_answer("402 credits are depleted"), "timeouts, offline and no credit get their own explanation")


def main():
    model_errors()
    w = t.build()
    try:
        lead = authkit.new_user(t.owner, "lead", name="Lee Lead")
        authkit.add_membership(t.owner, lead, w.id, "review_lead")
        reviewer = authkit.new_user(t.owner, "rev", name="Rae Reviewer")
        authkit.add_membership(t.owner, reviewer, w.id, "reviewer")
        path = f"/permit-types/{KEY}"
        draft = w.admin.post("/permit-types", json={"key": KEY, "name": "Tested review"}).json()["draft"]["content"]
        draft["form"]["schema"]["properties"] = {"run_custom": {"type": "boolean"}}
        draft["form"]["ui"] = {"order": ["run_custom"], "fields": {}}
        assert w.admin.put(path + "/draft", json={"content": draft}).status_code == 200
        assert w.admin.post(path + "/publish").status_code == 200

        reply = w.admin.post("/projects", json={"name": "Tested tower", "jurisdiction": "x", "permit_type": KEY, "answers": {"run_custom": False}})
        assert reply.status_code == 201, reply.text
        pid = reply.json()["id"]
        unread = w.admin.post("/projects", json={"name": "Unread", "jurisdiction": "x", "permit_type": KEY, "answers": {}}).json()["id"]
        with t.owner.begin() as c:
            c.execute(t.text("update versions set status = 'frozen' where project_id = :p"), {"p": pid})
        version_id = t.scalar("select id from versions where project_id = :p", p=pid)
        with use_jurisdiction(w.id), Session() as session:     # a live finding the test's references run will not make again
            session.add(Finding(project_id=pid, version_id=version_id, agent="references", agent_version="1", kind="ref.old", severity="possible",
                                discipline="structural", sentence="An old finding.", evidence=[{"quote": "old"}], fingerprint="old_fp"))
            session.commit()
        tests = f"{path}/workflow-tests"

        # Who and what may be tested.
        rev = reviewer.client(w.slug)
        check(rev.get(tests + "/samples").status_code == 403 and rev.post(tests, json={"workflow": graph(), "project_id": pid}).status_code == 403,
              "reviewers cannot test workflows (county admins only)")
        sample_ids = [s["id"] for s in w.admin.get(tests + "/samples").json()]
        check(pid in sample_ids and unread not in sample_ids, "samples list applications whose plans were read, not the others")
        check(w.admin.post(tests, json={"workflow": graph(), "project_id": unread}).status_code == 422, "an application not yet read cannot be a sample")
        bad = graph()
        bad["graph"]["edges"].append({"from": "wants_check", "to": "release"})
        reply = w.admin.post(tests, json={"workflow": bad, "project_id": pid})
        check(reply.status_code == 422 and "settings/workflow/graph" in reply.text, "an invalid working copy is refused with its problems")
        est = w.admin.post(tests + "/estimate", json={"workflow": graph(), "project_id": pid}).json()
        check(est["custom_checks"] == 1 and est["model_calls_max"] == 1 and "blocked" in est["budget"],
              "the estimate counts custom checks that would run (not the one behind an unmatched condition) and shows the budget")

        before = footprint(pid)

        # A successful test.
        fake = AgentFinding("ref.new", "possible", "A new reference problem.", [{"quote": "S-101", "page_id": None}], ["S-101"])
        with patch.object(workflow_test, "dispatch") as sent:
            started = w.admin.post(tests, json={"workflow": graph(), "project_id": pid})
            check(started.status_code == 202 and started.json()["status"] == "running" and sent.called, "a test starts as a job on the workflow queue")
            check(w.admin.post(tests, json={"workflow": graph(), "project_id": pid}).status_code == 409, "only one test of a permit type runs at a time")
        test_id = started.json()["id"]
        with patch.object(agents.REGISTRY["references"], "run", return_value=[fake]):
            workflow_test.execute(test_id, w.id)
        body = w.admin.get(f"{tests}/{test_id}").json()
        steps = steps_of(body)
        check(body["status"] == "done" and body["project_name"] == "Tested tower", "the test finishes and names its application")
        check(steps["wants_check"]["status"] == "done" and steps["wants_check"]["result"]["outcome"] == "not_matched", "the condition uses the application's answers")
        check(steps[GATED]["status"] == "skipped" and steps[GATED]["result"]["condition_id"] == "wants_check", "a check behind an unmatched condition is skipped")
        ref = steps["references"]["result"]
        check(steps["references"]["status"] == "done" and ref["findings"] == 1 and ref["new"] == 1 and ref["gone"] == 1 and ref["live"] == 1
              and ref["items"][0]["sentence"] == "A new reference problem.", "findings are compared with the live ones by fingerprint")
        check(steps[CHECK]["status"] == "done" and steps[CHECK]["result"]["findings"] == 0, "a custom check with nothing to read finds nothing (no model request)")
        tell = steps[TELL]["result"]
        check(steps[TELL]["status"] == "would_send" and tell["count"] == 2 and {e["to"] for e in tell["emails"]} == {w.u["admin"].email, lead.email}
              and tell["emails"][0]["subject"].startswith("Checked "), "a notification lists who it would email and the subject, and sends nothing")
        check(steps["structural_review"]["status"] == steps["geotech_review"]["status"] == steps["release"]["status"] == "would_wait"
              and steps["structural_review"]["result"]["queue"] == "structural", "reviews would wait in their queues and the path goes on to the release")
        check(body["summary"]["new"] == 1 and body["summary"]["emails"] == 2, "the summary counts new findings and would-be emails")
        check(footprint(pid) == before, "the application is unchanged: findings, runs, steps, emails, activity and decisions")
        check(t.scalar("select count(*) from activity where event = 'workflow.tested' and payload->>'test' = :i", i=test_id) == 1,
              "the test is recorded once in the county's activity, not on the application")

        # A failed step blocks only what follows it.
        with patch.object(workflow_test, "dispatch"):
            second = w.admin.post(tests, json={"workflow": graph(), "project_id": pid}).json()["id"]
        with patch.object(workflow_test, "_custom", side_effect=ValueError("The model is offline.")):
            workflow_test.execute(second, w.id)
        steps = steps_of(w.admin.get(f"{tests}/{second}").json())
        check(steps[CHECK]["status"] == "failed" and "offline" in steps[CHECK]["error"], "a failing custom check shows its error")
        check(steps[TELL]["status"] == "blocked" and steps["structural_review"]["status"] == "blocked" and steps["release"]["status"] == "blocked"
              and steps[TELL]["result"]["blocked_by"] == CHECK, "the steps after it are blocked")
        check(steps["geotech_review"]["status"] == "would_wait" and steps["seals"]["status"] == "done", "independent branches still run")
        check(footprint(pid) == before, "a failed test leaves the application unchanged too")

        # Timeout and history.
        with patch.object(workflow_test, "dispatch"):
            third = w.admin.post(tests, json={"workflow": graph(), "project_id": pid}).json()["id"]
        with t.owner.begin() as c:
            c.execute(t.text("update workflow_tests set created_at = now() - interval '16 minutes' where id = :i"), {"i": third})
        listing = w.admin.get(tests).json()
        stale = next(item for item in listing if item["id"] == third)
        check(stale["status"] == "failed" and "15 minutes" in stale["error"], "a test running for more than 15 minutes is marked failed")
        check([item["created_at"] for item in listing] == sorted((item["created_at"] for item in listing), reverse=True)
              and "steps" not in stale and stale["graph"]["key"] == "structural_geotech", "the history lists tests newest first with their graph, without step details")
        for _ in range(9):
            with patch.object(workflow_test, "dispatch"):
                new = w.admin.post(tests, json={"workflow": graph(), "project_id": pid}).json()["id"]
            workflow_test.execute(new, w.id)
        check(t.scalar("select count(*) from workflow_tests where permit_type_id = (select id from permit_types where key = :k and jurisdiction_id = :j)",
                       k=KEY, j=w.id) == 10, "only the last 10 tests of a permit type are kept")
    finally:
        t.cleanup([w.id])
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
