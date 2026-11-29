"""T5.3 checks: the three starter workflows and what a county chooses per permit type (`settings.workflow`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test49_workflow_config.py

1. The shipped templates (one reviewer; structural + geotech queues; house quick review) are valid and use only known agents and queues.
2. `workflow.effective`: an agent switched off leaves the graph without its step and edges; a person's step can move to another queue; an agent's
   cannot; unknown agents, steps and bad queue names are refused; with every agent off the person's step starts at once.
3. A permit type's configuration is checked on save: a wrong workflow setting is a 422 with its path; a good one is saved and published.
4. Starting uses the pinned configuration (F8): an application of the published version runs that workflow with that county's choices; a new version
   with another choice applies to new applications only; a template named by hand ignores the choices.
5. `GET /workflow-templates` lists the templates with their steps (staff only).
"""
import sys
from copy import deepcopy
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import jobs, tasks, workflow  # noqa: E402
from pipeline import agents  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def edited_workflow(w, old_project):
    path = "/permit-types/house"
    preview = path + "/workflow-preview"
    starter = "structural_geotech"
    prior = w.admin.get(path).json()["current"]
    expected = f"published:{prior['id']}:{prior['content_sha256']}"
    choice = {"template": starter, "agents": {"seals": False}}
    response = w.admin.post(preview, json={"workflow": choice})
    shown = response.json()
    graph = shown["graph"]
    check(response.status_code == 200 and shown["editable"] and {a["id"] for a in shown["catalog"]} == set(agents.REGISTRY),
          "the builder sees the county's effective graph, production catalog and queues")
    check(all("seals" not in e.values() for e in graph["edges"]) and w.admin.get(path).json()["draft"] is None,
          "preview resolves disabled checks and writes no draft")
    check(w.alice.post(preview, json={"workflow": choice}).status_code in (403, 404), "applicants cannot preview the workflow")
    t.authkit.add_membership(t.owner, w.u["bob"], w.id, "reviewer")
    reviewer = w.u["bob"].client(w.slug)
    check(reviewer.post(preview, json={"workflow": choice}).status_code == 200, "a county reviewer can inspect the canvas")

    graph["edges"].remove({"from": "references", "to": "structural_review"})
    graph["edges"].append({"from": "references", "to": "completeness"})
    edited = {"template": starter, "graph": graph}

    def payload(setting, token=expected):
        content = prior["content"]
        return {"content": {**content, "settings": {**content["settings"], "workflow": setting}}, "expected": token}

    for issue, mutate in {
        "malformed node": lambda g: g["nodes"].append(None),
        "malformed edges": lambda g: g.update(edges={}),
        "duplicate agent": lambda g: g["nodes"].append({**g["nodes"][0], "id": "repeated"}),
        "unregistered check": lambda g: g["nodes"][0].update(agent="missing"),
        "unknown queue": lambda g: g["nodes"][-1].update(queue="missing"),
        "dangling edge": lambda g: g["edges"].append({"from": "references", "to": "missing"}),
        "duplicate edge": lambda g: g["edges"].append(g["edges"][0]),
        "cycle": lambda g: g["edges"].append({"from": "completeness", "to": "references"}),
        "unrouted check": lambda g: g["edges"].pop(),
        "bypassed reviewer": lambda g: g["edges"].remove({"from": "geotech_review", "to": "release"}),
        "removed human step": lambda g: g["nodes"].pop(),
    }.items():
        invalid = deepcopy(edited)
        mutate(invalid["graph"])
        reply = w.admin.put(path + "/draft", json=payload(invalid))
        check(reply.status_code == 422 and "settings/workflow/graph" in reply.text, f"graph draft rejects {issue} with a graph path")

    check(w.alice.put(path + "/draft", json=payload(edited)).status_code in (403, 404), "applicants cannot write a graph draft")
    check(reviewer.put(path + "/draft", json=payload(edited)).status_code == 403, "a read-only reviewer cannot save the graph")
    response = w.admin.put(path + "/draft", json=payload(edited))
    check(response.status_code == 200 and response.json()["draft"]["content"]["settings"]["workflow"] == edited, "a guarded graph saves verbatim")
    draft = response.json()["draft"]
    draft_token = f"draft:{draft['id']}:{draft['content_sha256']}"
    check(w.admin.put(path + "/draft", json=payload(edited)).status_code == 409, "a stale save cannot overwrite the new draft")
    check(w.admin.post(path + "/publish", params={"expected": expected}).status_code == 409, "a stale publish cannot publish someone else's draft")
    check(w.admin.post(path + "/publish", params={"expected": draft_token}).status_code == 200, "the guarded graph publishes as a permit version")

    new_project = w.admin.post("/projects", json={"name": "Edited graph", "jurisdiction": "x", "permit_type": "house"}).json()["id"]
    reply = w.admin.post(f"/projects/{new_project}/workflow/run", json={})
    steps = {node["node_id"]: node for node in reply.json()["steps"]}
    check(reply.status_code == 201 and steps["completeness"]["after"] == ["references"] and "seals" not in steps,
          "an application pinned to the new version runs the edited dependencies")
    check(set(steps["release"]["after"]) == {"structural_review", "geotech_review"}, "both parallel reviews still gate the lead's task")
    check(steps["completeness"]["status"] == "pending" and steps["references"]["status"] == "queued", "the edited dependency controls dispatch")
    run_url = f"/projects/{new_project}/workflow"
    run_agent = jobs.run_agent
    try:
        jobs.run_agent = lambda *args: {"findings": 0}
        for step in steps.values():
            if step["status"] == "queued":
                workflow.run_step(step["id"], w.id)
        workflow.run_step(steps["completeness"]["id"], w.id)
    finally:
        jobs.run_agent = run_agent
    steps = {node["node_id"]: node for node in w.admin.get(run_url).json()["steps"]}
    check(all(steps[step]["status"] == "waiting" for step in ("structural_review", "geotech_review")), "both review tasks can wait in parallel")
    for review, lead_status in (("structural_review", "pending"), ("geotech_review", "waiting")):
        reply = w.admin.post(f"{run_url}/steps/{steps[review]['id']}/complete")
        check(reply.status_code == 200 and next(step for step in reply.json()["steps"] if step["node_id"] == "release")["status"] == lead_status,
              f"the lead's step is {lead_status} after {review}")
    old = w.admin.post(f"/projects/{old_project}/workflow/run", json={}).json()
    check(old["template"] == starter and "seals" in {step["node_id"] for step in old["steps"]}, "an older application still resolves its original overrides")


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        print("templates")
        keys = workflow.template_keys()
        check(keys == ["house_quick", "one_reviewer", "structural_geotech"], f"three starter workflows: {keys}")
        check(all(workflow.validate(workflow.template(k)) == [] for k in keys), "each is valid")
        queues = {n["queue"] for k in keys for n in workflow.template(k)["nodes"] if n["type"] == "human"}
        check(queues == {"reviewer", "structural", "geotech", "lead"} and queues <= tasks.known_queues(), f"the queues they use are known: {sorted(queues)}")
        g = workflow.template("structural_geotech")
        check({n["id"] for n in g["nodes"] if n["type"] == "human"} == {"structural_review", "geotech_review", "release"}
              and {e["from"] for e in g["edges"] if e["to"] == "release"} == {"structural_review", "geotech_review"}, "structural + geotech: two reviews in parallel, then the lead's release")

        print("choices")
        graph, problems = workflow.effective("one_reviewer", {"agents": {"seals": False}})
        check(problems == [] and "seals" not in {n["id"] for n in graph["nodes"]} and all("seals" not in (e["from"], e["to"]) for e in graph["edges"]) and len(graph["nodes"]) == 7,
              "an agent switched off is gone with its edges")
        graph, problems = workflow.effective("one_reviewer", {"agents": {"seals": True}})
        check(problems == [] and len(graph["nodes"]) == 8, "true leaves it on")
        graph, problems = workflow.effective("structural_geotech", {"queues": {"geotech_review": "structural", "release": "lead"}})
        check(problems == [] and {n["id"]: n["queue"] for n in graph["nodes"] if n["type"] == "human"}["geotech_review"] == "structural", "a person's step moves to another queue")
        check(workflow.template("structural_geotech")["nodes"][-2]["queue"] == "geotech", "the template itself is not changed")
        every_agent = {a: False for a in agents.REGISTRY}
        graph, problems = workflow.effective("one_reviewer", {"agents": every_agent})
        check(problems == [] and [n["id"] for n in graph["nodes"]] == ["review"], "every agent off: only the person's step is left")
        for what, choice in {"an unknown agent": {"agents": {"nope": False}}, "an agent's step given a queue": {"queues": {"seals": "x"}},
                             "an unknown step": {"queues": {"nothing": "x"}}, "a bad queue name": {"queues": {"review": "Bad Name"}},
                             "a queue that is not text": {"queues": {"review": 5}}}.items():
            check(workflow.effective("one_reviewer", choice)[1], f"refused: {what}")
        check(workflow.effective("nope", {})[1], "refused: an unknown workflow")

        print("configuration")
        detail = w.admin.get("/permit-types/house").json()           # build() made and published the house type
        content = (detail["draft"] or detail["current"])["content"]
        bad = lambda wf: w.admin.put("/permit-types/house/draft", json={"content": {**content, "settings": {**content["settings"], "workflow": wf}}})
        for what, wf in {"an unknown workflow": {"template": "nope"}, "an unknown agent": {"agents": {"nope": False}}, "an extra key": {"extra": 1},
                         "a non-boolean agent": {"agents": {"seals": "no"}}, "a queue on an agent": {"queues": {"seals": "x"}}}.items():
            reply = bad(wf)
            check(reply.status_code == 422 and "workflow" in reply.text, f"saving {what}: 422 with the setting's path")
        good = {"template": "structural_geotech", "agents": {"report_citations": False}, "queues": {"release": "lead"}}
        check(bad(good).status_code == 200 and w.admin.post("/permit-types/house/publish").status_code == 200, "a good setting saves and publishes")

        print("starting")
        first = w.admin.post("/projects", json={"name": "House one", "jurisdiction": "x", "permit_type": "house"}).json()["id"]
        r = w.admin.post(f"/projects/{first}/workflow/run", json={})
        steps = {s["node_id"]: s for s in r.json()["steps"]}
        check(r.status_code == 201 and r.json()["template"] == "structural_geotech" and "report_citations" not in steps and len(steps) == 9,
              "an application of the published version runs that workflow with the county's choices (report citations off)")
        check(steps["structural_review"]["queue"] == "structural" and steps["release"]["queue"] == "lead", "and the person's steps carry their queues")
        r = w.admin.post(f"/projects/{first}/workflow/run", json={"template": "one_reviewer"})
        check(r.status_code == 201 and r.json()["template"] == "one_reviewer" and len(r.json()["steps"]) == 8, "a template named by hand ignores the choices")

        content2 = w.admin.get("/permit-types/house").json()
        draft = content2["draft"] or content2["current"]
        w.admin.put("/permit-types/house/draft", json={"content": {**draft["content"], "settings": {**draft["content"]["settings"], "workflow": {"template": "house_quick"}}}})
        check(w.admin.post("/permit-types/house/publish").status_code == 200, "a second version names house quick review")
        second = w.admin.post("/projects", json={"name": "House two", "jurisdiction": "x", "permit_type": "house"}).json()["id"]
        r2 = w.admin.post(f"/projects/{second}/workflow/run", json={})
        check(r2.json()["template"] == "house_quick" and len(r2.json()["steps"]) == 5, "a new application uses the new version")
        r1 = w.admin.post(f"/projects/{first}/workflow/run", json={})
        check(r1.json()["template"] == "structural_geotech" and len(r1.json()["steps"]) == 9, "the first application keeps the version it was pinned to (F8)")
        plain = w.admin.post("/projects", json={"name": "No type", "jurisdiction": "x"}).json()["id"]
        check(w.admin.post(f"/projects/{plain}/workflow/run", json={}).json()["template"] == "one_reviewer", "an application with no permit type gets the default")

        print("templates list")
        lst = w.admin.get("/workflow-templates").json()
        check([x["key"] for x in lst] == keys and all(x["steps"] and x["name"] for x in lst), "the list has each template with its steps")
        check(w.alice.get("/workflow-templates").status_code in (403, 404), "the applicant cannot read it")
        edited_workflow(w, first)
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
