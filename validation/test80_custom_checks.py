"""T11.3 through versioned permit configuration, Context collection, worker guards, and staff review. No live model calls."""
import os
import sys
import uuid
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from sqlalchemy import select, text

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import budget, custom_checks, jobs, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Correction, Fact, Finding, Job, Link, Page, Project, Sheet, SubmittedFile, Version  # noqa: E402

NODE = {"id": "custom_" + "a" * 32, "type": "custom", "title": "Verify bearing",
        "instruction": "Check the structural bearing facts and cite evidence.", "reads": ["facts"]}
KEY = "custom_review"


def seed_file(session, project, version, name="drawings.pdf"):
    file = SubmittedFile(project_id=project, version_id=version.id, slot="drawings",
                         name=name, object_key=f"{version.id}-{name}", sha256="0" * 64,
                         size=0, uploaded_at=version.created_at)
    session.add(file)
    session.flush()
    return file


def add_page(session, project, version, file_id, number=1):
    page = Page(project_id=project, version_id=version.id, file_id=file_id, number=number, width=800, height=600)
    session.add(page)
    session.flush()
    return page


def add_fact(session, project, version, quote, *, page_id=None, topic="bearing"):
    if page_id is None:
        file = seed_file(session, project, version)
        page_id = add_page(session, project, version, file.id, 1).id
    fact = Fact(project_id=project, version_id=version.id, page_id=page_id,
                topic=topic, value_text=quote, quote=quote, box=[10.0, 20.0, 120.0, 40.0],
                source="page", step="facts")
    session.add(fact)
    session.flush()
    return page_id, fact.id


def steps_of(body):
    return {step["node_id"]: step for step in body["steps"]}


def main():
    check = t.check
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    w2 = t.build()
    saved_budget = budget.settings
    saved_env = {k: os.environ.get(k) for k in ("GEMINI_VISION", "GEMINI_OFFLINE")}
    try:
        path = f"/permit-types/{KEY}"
        created = w.admin.post("/permit-types", json={"key": KEY, "name": "Custom check QA"})
        assert created.status_code == 201, created.text
        base_content = created.json()["draft"]["content"]
        base_content["form"]["schema"]["properties"] = {"run_custom": {"type": "boolean"}}
        base_content["form"]["ui"] = {"order": ["run_custom"], "fields": {}}

        rev_u = authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        reviewer = rev_u.client(w.slug)

        # 1. Validation & permissions
        one_graph = workflow.template("one_reviewer")
        review_id = next(node["id"] for node in one_graph["nodes"] if node["type"] == "human")

        def save_graph(graph, client=w.admin):
            payload = deepcopy(base_content)
            payload["settings"]["workflow"] = {"template": graph["key"], "graph": graph}
            return client.put(path + "/draft", json={"content": payload})

        for label, mutate in {
            "unapproved data read": lambda g: g["nodes"].append({**NODE, "reads": ["raw_pdf"]}) or g["edges"].append({"from": NODE["id"], "to": review_id}),
            "empty reads": lambda g: g["nodes"].append({**NODE, "reads": []}) or g["edges"].append({"from": NODE["id"], "to": review_id}),
            "duplicate reads": lambda g: g["nodes"].append({**NODE, "reads": ["facts", "facts"]}) or g["edges"].append({"from": NODE["id"], "to": review_id}),
            "blank instruction": lambda g: g["nodes"].append({**NODE, "instruction": "   "}) or g["edges"].append({"from": NODE["id"], "to": review_id}),
            "invalid custom id": lambda g: g["nodes"].append({**NODE, "id": "custom_bad"}) or g["edges"].append({"from": "custom_bad", "to": review_id}),
            "dangling custom node": lambda g: g["nodes"].append(dict(NODE)),
        }.items():
            g = deepcopy(one_graph)
            mutate(g)
            r = save_graph(g)
            check(r.status_code == 422 and "settings/workflow/graph" in r.text, f"rejects {label} ({r.status_code})")

        v1_graph = deepcopy(one_graph)
        v1_graph["nodes"].append(dict(NODE))
        v1_graph["edges"].append({"from": NODE["id"], "to": review_id})
        check(w.alice.put(path + "/draft", json={"content": {**base_content, "settings": {"workflow": {"template": v1_graph["key"], "graph": v1_graph}}}}).status_code in (403, 404),
              "applicant cannot edit custom checks")
        check(save_graph(v1_graph, client=reviewer).status_code == 403, "read-only reviewer cannot save custom checks")
        assert save_graph(v1_graph).status_code == 200
        assert w.admin.post(path + "/publish").status_code == 200

        # 2. Version pinning (v1 project keeps v1 graph when v2 publishes structural_geotech + condition)
        old_project = w.admin.post("/projects", json={"name": "Pinned v1", "jurisdiction": "x", "permit_type": KEY, "answers": {"run_custom": True}}).json()["id"]

        sg_graph = workflow.template("structural_geotech")
        sg_graph["nodes"].append({**NODE, "title": "Verify bearing v2"})
        sg_graph["nodes"].append({"id": "gate_custom", "type": "condition", "title": "Run custom", "rule": {"==": [{"var": "run_custom"}, True]}})
        sg_graph["edges"] += [
            {"from": "gate_custom", "to": NODE["id"]},
            {"from": NODE["id"], "to": "structural_review"},
            {"from": NODE["id"], "to": "geotech_review"},
        ]
        assert save_graph(sg_graph).status_code == 200
        assert w.admin.post(path + "/publish").status_code == 200

        with patch.object(workflow, "dispatch"):
            with use_jurisdiction(w.id), Session() as session:
                p_old = session.get(Project, old_project)
                p_old.state = "intake"
                session.commit()
            check(w.admin.post(f"/projects/{old_project}/workflow/run", json={}).status_code == 409,
                  "workflow/run requires in_review")
            with use_jurisdiction(w.id), Session() as session:
                p_old = session.get(Project, old_project)
                p_old.state = "in_review"
                session.commit()
            old_run = w.admin.post(f"/projects/{old_project}/workflow/run", json={})
            check(old_run.status_code == 201 and "gate_custom" not in steps_of(old_run.json()) and steps_of(old_run.json())[NODE["id"]]["title"] == "Verify bearing",
                  "old application stays pinned to v1 custom check graph")

        # 3. Condition gating + extraction separation (custom node gated by condition doesn't crash step_agents)
        gated_project = w.admin.post("/projects", json={"name": "Gated custom", "jurisdiction": "x", "permit_type": KEY, "answers": {"run_custom": False}}).json()["id"]
        with use_jurisdiction(w.id), Session() as session:
            pg = session.get(Project, gated_project)
            v_gated = session.scalar(select(Version).where(Version.project_id == gated_project))
            job = Job(project_id=gated_project, version_id=v_gated.id, kind="extraction", steps=["agents"])
            session.add(job)
            session.flush()
            with patch.object(jobs, "run_agent", return_value={"findings": 0, "dropped_no_evidence": 0}):
                ext_summary = jobs.step_agents(session, job, pg, (0, 1))
            check(NODE["id"] not in ext_summary.get("skipped_checks", {}) and "conditions" in ext_summary,
                  "extraction ignores review-only custom nodes even when gated by a condition")
            session.commit()
        with patch.object(workflow, "dispatch"):
            gated_run = w.admin.post(f"/projects/{gated_project}/workflow/run", json={})
            assert gated_run.status_code == 201, gated_run.text
            gsteps = steps_of(gated_run.json())
            for sid, step in gsteps.items():
                if step["status"] == "queued":
                    with patch.object(jobs, "run_agent", return_value={"findings": 0, "dropped_no_evidence": 0}):
                        workflow.run_step(step["id"], w.id)
            after_gate = steps_of(w.admin.get(f"/projects/{gated_project}/workflow").json())
            check(after_gate[NODE["id"]]["status"] == "skipped" and after_gate[NODE["id"]]["result"]["condition_id"] == "gate_custom",
                  "false condition skips the custom AI check")
            check(after_gate["structural_review"]["status"] == "waiting" and after_gate["geotech_review"]["status"] == "waiting",
                  "parallel human reviews still open when custom AI check is skipped")

        # 4. Tenant isolation, revision isolation, reviewer corrections, fair quota split, sheet fallback
        create = w.admin.post("/projects", json={"name": "Custom check QA", "jurisdiction": "x", "permit_type": KEY, "answers": {"run_custom": True}})
        assert create.status_code == 201, create.text
        project = create.json()["id"]
        other_project = w2.admin.post("/projects", json={"name": "Other county", "jurisdiction": "x"}).json()["id"]

        with use_jurisdiction(w.id), Session() as session:
            version = session.scalar(select(Version).where(Version.project_id == project))
            version_id = version.id
            page_id, fact_id = add_fact(session, project, version, "Bearing 2,000 psf")
            # Reviewer correction on the fact should be visible through Context
            session.add(Correction(project_id=project, version_id=version_id, target="facts", row_id=fact_id,
                                   match_key={"table": "facts", "topic": "bearing"}, field="value_text",
                                   old_value="Bearing 2,000 psf", new_value="Bearing 3,500 psf",
                                   who="QA Reviewer", reason="Confirmed on plan"))
            # Add sheet without title/title_box to verify number/number_box fallback
            f_sheets = seed_file(session, project, version, "sheets.pdf")
            spage = add_page(session, project, version, f_sheets.id, 1)
            session.add(Sheet(project_id=project, version_id=version_id, page_id=spage.id,
                              number="S-101", title=None, number_box=[5.0, 5.0, 45.0, 25.0], title_box=None))
            # Add later revision v2 with data that must never leak into v1
            later = Version(project_id=project, number=2)
            session.add(later)
            session.flush()
            add_fact(session, project, later, "OTHER REVISION")
            session.commit()

            data, ev = custom_checks.collect(session, project, version_id, ["facts"])
            check([row["value_text"] for row in data] == ["Bearing 3,500 psf"] and "OTHER REVISION" not in str(data),
                  "collect reads only the requested revision and honors reviewer corrections via Context")

            sheet_data, sheet_ev = custom_checks.collect(session, project, version_id, ["sheets"])
            check(sheet_ev[1]["quote"] == "S-101" and sheet_ev[1]["box"] == [5.0, 5.0, 45.0, 25.0],
                  "sheet evidence falls back to number and number_box when title is absent")

            # Fair quota check: 70 extra sheets must not starve facts/references
            for idx in range(2, 72):
                p_extra = add_page(session, project, version, f_sheets.id, idx)
                session.add(Sheet(project_id=project, version_id=version_id, page_id=p_extra.id, number=f"S-{100 + idx}"))
            session.add(Link(project_id=project, version_id=version_id, kind="reference", page_id=page_id,
                             box=[1.0, 1.0, 20.0, 20.0], text="See 1/S-101", resolved=True, step="sheets"))
            session.commit()
            mixed, _ = custom_checks.collect(session, project, version_id, ["sheets", "facts", "references"])
            sources = {row["source"] for row in mixed}
            check(len(mixed) == custom_checks.MAX_ROWS and sources == {"sheets", "facts", "references"},
                  f"fair quota prevents sheets from starving facts and references ({len(mixed)}, {sources})")

        with use_jurisdiction(w2.id), Session() as session:
            raised = False
            try:
                custom_checks.collect(session, project, version_id, ["facts"])
            except ValueError:
                raised = True
            check(raised, "tenant isolation prevents reading another county's revision")
            other_v = session.scalar(select(Version).where(Version.project_id == other_project))
            check(custom_checks.collect(session, other_project, other_v.id, ["facts"]) == ([], {}),
                  "empty revision returns empty data")

        # 5. Empty data, budget limit, offline miss, GEMINI_VISION=0, invalid evidence, retry, parallel join
        with use_jurisdiction(w.id), Session() as session:
            # Empty data returns [] with 0 model calls
            zero_model = Mock()
            check(custom_checks.evaluate(zero_model, NODE, version_id, [], {}) == [] and zero_model.ask.call_count == 0,
                  "empty collected data skips model request")

        url = f"/projects/{project}/workflow"
        # 5a. Offline miss fails cleanly without silent pass
        os.environ["GEMINI_OFFLINE"] = "1"
        os.environ["GEMINI_VISION"] = "1"
        with patch.object(workflow, "dispatch"), patch.object(jobs, "run_agent", return_value={"findings": 0}):
            with use_jurisdiction(w.id), Session() as session:
                run, _ = workflow.start(session, None, session.get(Project, project), version_id)
                session.commit()
                steps = {step.node_id: step.id for step in run.steps if step.kind == "agent"}
            custom_step = steps.pop(NODE["id"])
            for step in steps.values():
                workflow.run_step(step, w.id)
            workflow.run_step(custom_step, w.id)
            by_id = steps_of(w.admin.get(url).json())
            check(by_id[NODE["id"]]["status"] == "failed" and "no earlier answer in the cache" in (by_id[NODE["id"]]["error"] or "").lower()
                  and by_id[NODE["id"]]["attempts"] == 1,
                  "GEMINI_OFFLINE=1 cache miss fails the step cleanly with no auto-retry")

        # 5b. Budget limit blocks model call before connecting
        assert w.admin.post(f"{url}/steps/{custom_step}/retry").status_code == 200
        os.environ["GEMINI_OFFLINE"] = "0"
        os.environ["GEMINI_VISION"] = "1"
        budget.settings = lambda: {"default_calls_per_month": 1, "default_calls_per_day": 0, "warn_at": 0.8, "calls_per_page": 1.0, "counties": {}}
        with t.owner.begin() as c:
            c.execute(text("insert into llm_calls (id, jurisdiction_id, project_id, version_id, step, label, model, cache_hit, tokens_in, tokens_out, seconds, created_at) "
                           "values (:i, :j, :p, :v, 'custom_check', 'x', 'm', false, 1, 1, 1, now())"),
                      {"i": str(uuid.uuid4()), "j": w.id, "p": project, "v": version_id})
        with patch("google.genai.Client") as client_cls:
            workflow.run_step(custom_step, w.id)
            by_id = steps_of(w.admin.get(url).json())
            check(by_id[NODE["id"]]["status"] == "failed" and "budget" in (by_id[NODE["id"]]["error"] or "").lower()
                  and client_cls.call_count == 0,
                  "reached budget fails the custom step before connecting to the model")

        # 5c. GEMINI_VISION != 1 fails cleanly before connecting
        assert w.admin.post(f"{url}/steps/{custom_step}/retry").status_code == 200
        budget.settings = lambda: {"default_calls_per_month": 5000, "default_calls_per_day": 0, "warn_at": 0.8, "calls_per_page": 1.0, "counties": {}}
        os.environ["GEMINI_VISION"] = "0"
        with patch("google.genai.Client") as client_cls:
            workflow.run_step(custom_step, w.id)
            by_id = steps_of(w.admin.get(url).json())
            check(by_id[NODE["id"]]["status"] == "failed" and "GEMINI_VISION=1" in (by_id[NODE["id"]]["error"] or "")
                  and client_cls.call_count == 0,
                  "GEMINI_VISION=0 fails cleanly without attempting connection")

        # 5d. Stubbed model: invalid evidence fails -> manual retry -> valid evidence opens parallel join
        assert w.admin.post(f"{url}/steps/{custom_step}/retry").status_code == 200
        os.environ["GEMINI_VISION"] = "1"
        model = Mock()
        model.ask.side_effect = [
            {"findings": [{"sentence": "Unverifiable", "evidence": [999], "severity": "possible"}]},
            {"findings": [{"sentence": "Verify soil bearing.", "evidence": [1], "severity": "possible"}]},
        ]
        with patch.object(jobs, "_model_for", return_value=model):
            workflow.run_step(custom_step, w.id)
            by_id = steps_of(w.admin.get(url).json())
            check(by_id[NODE["id"]]["status"] == "failed"
                  and by_id["structural_review"]["status"] == "pending"
                  and by_id["geotech_review"]["status"] == "pending"
                  and model.ask.call_count == 1,
                  "invalid evidence fails the check once and keeps both parallel human reviews pending")
            assert w.admin.post(f"{url}/steps/{custom_step}/retry").status_code == 200
            workflow.run_step(custom_step, w.id)
            by_id = steps_of(w.admin.get(url).json())
            check(by_id["structural_review"]["status"] == "waiting" and by_id["geotech_review"]["status"] == "waiting",
                  "successful retry opens both structural and geotech reviews in parallel")
            check(model.ask.call_args.kwargs["attempts"] == custom_checks.ATTEMPTS == 3 and "OTHER REVISION" not in model.ask.call_args.args[0],
                  "makes one bounded request (up to 3 tries when the service is busy) without other revision data")

        for review_node, lead_status in (("structural_review", "pending"), ("geotech_review", "waiting")):
            done = w.admin.post(f"{url}/steps/{by_id[review_node]['id']}/complete")
            check(done.status_code == 200 and steps_of(done.json())["release"]["status"] == lead_status,
                  f"lead release step is {lead_status} after {review_node}")

        # 6. Findings review path, custom check title labels, and supervisor reports
        listed = w.admin.get(f"/projects/{project}/findings?version=1").json()
        custom_finding = next(f for f in listed if f["agent"] == NODE["id"])
        check(custom_finding["status"] == "suggested"
              and custom_finding["agent_label"] == "Verify bearing v2"
              and custom_finding["evidence"][0]["page_id"] == page_id,
              "GET /findings returns suggested finding with custom check title and verified evidence")
        check(w.admin.post(f"/findings/{custom_finding['id']}/decision", json={"decision": "confirmed"}).status_code == 200,
              "staff can confirm a custom check finding")
        check(w.admin.post(f"/projects/{project}/comments", json={"kind": "comment", "finding_id": custom_finding["id"]}).status_code == 201,
              "staff can draft a comment from a custom check finding")
        report = w.admin.get("/reports/summary").json()
        check(report["findings"]["by_agent"][NODE["id"]]["confirmed"] == 1
              and report["findings"]["agent_labels"][NODE["id"]] == "Verify bearing v2",
              "supervisor reports attribute decisions under the custom check's human title")
    finally:
        budget.settings = saved_budget
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        t.cleanup([w.id, w2.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: test counties removed")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
