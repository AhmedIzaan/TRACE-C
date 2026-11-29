"""T11.2: condition configuration, pinned form answers, and check applicability in both execution paths."""
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select, text

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "backend")]

import test43_submit as t  # noqa: E402
from app import jobs, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Job, Project, Version  # noqa: E402

check = t.check
KEY = "conditional_review"
GATED = ("drawings_vs_reports", "sheet_index")


def create_project(w, answers):
    response = w.admin.post("/projects", json={"name": "Workflow conditions QA", "jurisdiction": "x", "permit_type": KEY, "answers": answers})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def graph_content(w):
    path = f"/permit-types/{KEY}"
    reply = w.admin.post("/permit-types", json={"key": KEY, "name": "Conditions QA"})
    assert reply.status_code == 201, reply.text
    draft = reply.json()["draft"]["content"]
    draft["form"]["schema"]["properties"] = {"new_foundations": {"type": "boolean"}, "run_check": {"type": "boolean"}}
    draft["form"]["ui"] = {"order": ["new_foundations", "run_check"], "fields": {"run_check": {"show_if": {"var": "new_foundations"}}}}
    assert w.admin.put(path + "/draft", json={"content": draft}).status_code == 200
    assert w.admin.post(path + "/publish").status_code == 200
    old = create_project(w, {"new_foundations": True, "run_check": False})
    graph = workflow.template("structural_geotech")
    graph["nodes"].append({"id": "applicability", "type": "condition", "title": "Check applicability", "rule": {"==": [{"var": "run_check"}, True]}})
    graph["edges"] += [{"from": "applicability", "to": step} for step in GATED]
    graph["edges"] += [{"from": "references", "to": GATED[0]}, {"from": GATED[0], "to": GATED[1]}]
    draft["settings"]["workflow"] = {"template": graph["key"], "graph": graph}

    def add_edge(graph, source, target):
        graph["edges"].append({"from": source, "to": target})

    for label, mutate in {
        "invalid rule": lambda g: g["nodes"][-1].update(rule={"run": "something"}),
        "unknown field": lambda g: g["nodes"][-1].update(rule={"var": "no_field"}),
        "incoming edge": lambda g: add_edge(g, "references", "applicability"),
        "human target": lambda g: add_edge(g, "applicability", "geotech_review"),
        "unconnected condition": lambda g: g.update(edges=[e for e in g["edges"] if e["from"] != "applicability"]),
    }.items():
        bad = deepcopy(draft)
        mutate(bad["settings"]["workflow"]["graph"])
        reply = w.admin.put(path + "/draft", json={"content": bad})
        check(reply.status_code == 422 and "settings/workflow/graph" in reply.text, f"rejects {label} with a graph path")
    duplicate = deepcopy(draft)
    g = duplicate["settings"]["workflow"]["graph"]
    g["nodes"].append({**g["nodes"][-1], "id": "another_gate"})
    add_edge(g, "another_gate", GATED[0])
    check(w.admin.put(path + "/draft", json={"content": duplicate}).status_code == 422, "rejects two gates targeting the same check")

    check(w.admin.put(path + "/draft", json={"content": draft}).status_code == 200, "saves an explicit condition with a form rule")
    preview = w.admin.post(path + "/workflow-preview", json={"workflow": draft["settings"]["workflow"]})
    check(preview.status_code == 200 and preview.json()["graph"] == graph, "preview round-trips the stored condition graph")
    check(w.admin.post(path + "/publish").status_code == 200, "publishes a valid condition")
    return old


def extraction_checks(w, project_id):
    with use_jurisdiction(w.id), Session() as session:
        project = session.get(Project, project_id)
        version = session.scalar(select(Version).where(Version.project_id == project.id))
        job = Job(project_id=project.id, version_id=version.id, kind="extraction", steps=["agents"])
        session.add(job)
        session.flush()
        summary = jobs.step_agents(session, job, project, (0, 1))
    return summary


def steps_of(body):
    return {step["node_id"]: step for step in body["steps"]}


def verify_review_join(w, url, initial):
    check(all(initial[step]["status"] == "pending" for step in GATED) and initial["references"]["status"] == "queued",
          "checks with a false gate still wait for their prerequisites")
    for step in initial.values():
        if step["status"] == "queued" and step["node_id"] != "references":
            workflow.run_step(step["id"], w.id)
    before = steps_of(w.admin.get(url).json())
    check(before["structural_review"]["status"] == before["geotech_review"]["status"] == "pending",
          "review tasks wait until the shared prerequisite is complete")
    workflow.run_step(initial["references"]["id"], w.id)
    after = steps_of(w.admin.get(url).json())
    check(all(after[step]["status"] == "skipped" and after[step]["result"]["condition_id"] == "applicability" for step in GATED),
          "both checks skip in dependency order with a recorded reason")
    check(after["structural_review"]["status"] == after["geotech_review"]["status"] == "waiting", "both required reviews still open")
    for key, expected in (("structural_review", "pending"), ("geotech_review", "waiting")):
        done = w.admin.post(f"{url}/steps/{after[key]['id']}/complete")
        check(done.status_code == 200 and steps_of(done.json())["release"]["status"] == expected, f"lead task is {expected} after {key}")


def main():
    w = t.build()
    try:
        old = graph_content(w)
        with patch.object(workflow, "dispatch"):
            prior = w.admin.post(f"/projects/{old}/workflow/run", json={})
        check(prior.status_code == 201 and "applicability" not in steps_of(prior.json()), "old applications retain their original graph")
        for outcome, answers in (
            ("matched", {"new_foundations": True, "run_check": True}),
            ("not_matched", {"new_foundations": True, "run_check": False}),
            ("unavailable", {"new_foundations": False, "run_check": False}),
            ("unavailable", {"new_foundations": True}),
        ):
            project = create_project(w, answers)
            url = f"/projects/{project}/workflow"
            with patch.object(workflow, "dispatch"), patch.object(jobs, "run_agent", return_value={"findings": 0, "dropped_no_evidence": 0}) as agent:
                extracted = extraction_checks(w, project)
                executed = {call.args[3] for call in agent.call_args_list}
                expected_skipped = set(GATED) if outcome == "not_matched" else set()
                check(set(extracted.get("skipped_checks", {})) == expected_skipped and not (expected_skipped & executed)
                      and (set(GATED) - expected_skipped) <= executed, f"{outcome}: the extraction pass honors the gate")
                reply = w.admin.post(url + "/run", json={})
                assert reply.status_code == 201, reply.text
                steps = steps_of(reply.json())
                result = steps["applicability"]["result"]
                check(steps["applicability"]["status"] == "done" and result["outcome"] == outcome, f"{outcome}: records the decision at run start")
                check(extracted["conditions"]["applicability"] == result, f"{outcome}: both execution paths record the same result")
                if outcome == "unavailable":
                    check(result["missing_fields"] == ["run_check"], "a missing or hidden answer cannot disable a check")
                if expected_skipped:
                    agent.reset_mock()
                    verify_review_join(w, url, steps)
                    check(not ({call.args[3] for call in agent.call_args_list} & set(GATED)), "no worker ran either skipped check")
                else:
                    workflow.run_step(steps["references"]["id"], w.id)
                    check(steps_of(w.admin.get(url).json())[GATED[0]]["status"] == "queued", f"{outcome}: enables the automatic check")
    finally:
        t.cleanup([w.id])
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
