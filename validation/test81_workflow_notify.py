"""T11.4: Notify workflow blocks. Editor validation, recipients per target, safe placeholders, condition gating, ordering before a
review, non-blocking empty recipients, "Run again" re-sending, and pinned configuration versions. No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test81_workflow_notify.py
"""
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "backend")]

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import jobs, mailer, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Job, Project, Version  # noqa: E402

check = t.check
KEY = "notify_review"
LEADS = "notify_" + "a" * 32          # root, before the structural review, to review leads
APPLICANT = "notify_" + "b" * 32      # gated by a form answer, terminal, to the applicant
QUEUE = "notify_" + "c" * 32          # after the references check, to the structural queue (it has members)
OPEN = "notify_" + "d" * 32           # root, terminal, to the geotech queue (no members: leads get it)
SUBJECT = "Review started for {record_number} in {county}"
MESSAGE = "Hello {name},\n<b>{project}</b> ({permit_type}) reached {step}. {unknown} stays as typed."


def notify(step_id, target, queue="", subject=SUBJECT, message=MESSAGE, title="Notification"):
    return {"id": step_id, "type": "notify", "title": title, "target": target, "queue": queue, "subject": subject, "message": message}


def build_graph():
    graph = workflow.template("structural_geotech")
    graph["nodes"] += [
        {"id": "tell_applicant", "type": "condition", "title": "Applicant wants updates", "rule": {"==": [{"var": "notify_applicant"}, True]}},
        notify(LEADS, "leads", title="Tell the leads"),
        notify(APPLICANT, "applicant", title="Tell the applicant"),
        notify(QUEUE, "queue", "structural", title="Tell structural"),
        notify(OPEN, "queue", "geotech", title="Tell geotech"),
    ]
    graph["edges"] += [{"from": LEADS, "to": "structural_review"}, {"from": "tell_applicant", "to": APPLICANT}, {"from": "references", "to": QUEUE}]
    return graph


def mails(project_id):
    with t.owner.connect() as c:
        rows = c.execute(t.text("select payload from outbox where payload->>'template' = 'workflow_notify' "
                                "and payload->'context'->>'link' like :p order by created_at, payload->>'to'"), {"p": f"%/{project_id}"}).all()
    return [r[0] for r in rows]


def steps_of(body):
    return {step["node_id"]: step for step in body["steps"]}


def create_project(w, answers, applicant_email=None):
    reply = w.admin.post("/projects", json={"name": "Notify QA", "jurisdiction": "x", "permit_type": KEY, "answers": answers})
    assert reply.status_code == 201, reply.text
    pid = reply.json()["id"]
    if applicant_email:
        with t.owner.begin() as c:
            c.execute(t.text("update projects set applicant_name = 'Pat Applicant', applicant_email = :e where id = :p"), {"e": applicant_email, "p": pid})
    return pid


def run(w, pid):
    with patch.object(workflow, "dispatch"):
        reply = w.admin.post(f"/projects/{pid}/workflow/run", json={})
    assert reply.status_code == 201, reply.text
    return steps_of(reply.json())


def editor(w):
    path = f"/permit-types/{KEY}"
    reply = w.admin.post("/permit-types", json={"key": KEY, "name": "Notify QA"})
    assert reply.status_code == 201, reply.text
    draft = reply.json()["draft"]["content"]
    draft["form"]["schema"]["properties"] = {"notify_applicant": {"type": "boolean"}}
    draft["form"]["ui"] = {"order": ["notify_applicant"], "fields": {}}
    graph = build_graph()
    draft["settings"]["workflow"] = {"template": graph["key"], "graph": graph}

    def node(g, step_id):
        return next(n for n in g["nodes"] if n["id"] == step_id)

    for label, mutate in {
        "an unknown target": lambda g: node(g, LEADS).update(target="everyone"),
        "an unknown queue": lambda g: node(g, QUEUE).update(queue="no_such_queue"),
        "a queue on a non-queue target": lambda g: node(g, LEADS).update(queue="structural"),
        "a blank subject": lambda g: node(g, LEADS).update(subject="   "),
        "a subject over 200 characters": lambda g: node(g, LEADS).update(subject="x" * 201),
        "a blank message": lambda g: node(g, LEADS).update(message=""),
        "a message over 2000 characters": lambda g: node(g, LEADS).update(message="x" * 2001),
        "a malformed notify id": lambda g: (node(g, OPEN).update(id="notify_x")),
        "an extra key": lambda g: node(g, LEADS).update(to="someone@example.com"),
        "two conditions on one notification": lambda g: (g["nodes"].append({**node(g, "tell_applicant"), "id": "second_gate"}),
                                                         g["edges"].append({"from": "second_gate", "to": APPLICANT})),
        "a notification feeding the lead's review": lambda g: g["edges"].append({"from": OPEN, "to": "release"}),
    }.items():
        bad = deepcopy(draft)
        mutate(bad["settings"]["workflow"]["graph"])
        reply = w.admin.put(path + "/draft", json={"content": bad})
        check(reply.status_code == 422 and "settings/workflow/graph" in reply.text, f"editor rejects {label} with a graph path")

    check(w.admin.put(path + "/draft", json={"content": draft}).status_code == 200,
          "editor saves root, gated, chained and terminal notifications")
    preview = w.admin.post(path + "/workflow-preview", json={"workflow": draft["settings"]["workflow"]})
    check(preview.status_code == 200 and preview.json()["graph"] == graph, "preview round-trips the notification graph")
    check(w.admin.post(path + "/publish").status_code == 200, "publishes the notification graph")
    return path, draft


def extraction_is_safe(w, pid):
    """The extraction pass reads conditions too: a condition that controls a notification must not trip it."""
    with use_jurisdiction(w.id), Session() as session, patch.object(jobs, "run_agent", return_value={"findings": 0, "dropped_no_evidence": 0}):
        project = session.get(Project, pid)
        version = session.scalar(select(Version).where(Version.project_id == project.id))
        job = Job(project_id=project.id, version_id=version.id, kind="extraction", steps=["agents"])
        session.add(job)
        session.flush()
        summary = jobs.step_agents(session, job, project, (0, 1))
    check("skipped_checks" not in summary and summary["conditions"]["tell_applicant"]["outcome"] == "not_matched",
          "extraction records the condition and skips no check for a gated notification")


def main():
    w = t.build()
    try:
        lead = authkit.new_user(t.owner, "lead", name="Lee Lead")
        authkit.add_membership(t.owner, lead, w.id, "review_lead")
        reviewers = [authkit.new_user(t.owner, f"rev{i}", name=f"Reviewer {i}") for i in (1, 2)]
        for user in reviewers:
            authkit.add_membership(t.owner, user, w.id, "reviewer")
        assert w.admin.put("/queues/structural/members", json={"user_ids": [u.id for u in reviewers]}).status_code == 200
        leads = sorted([w.u["admin"].email, lead.email])
        path, draft = editor(w)

        # Not matched: the applicant notification is skipped; the leads and the open geotech queue are emailed at once.
        quiet = create_project(w, {"notify_applicant": False}, applicant_email="pat@example.com")
        extraction_is_safe(w, quiet)
        steps = run(w, quiet)
        check(steps[LEADS]["status"] == "done" and steps[LEADS]["result"] == {"target": "leads", "queued": 2},
              "a root notification completes at run start and reports the emails queued")
        check(steps[OPEN]["status"] == "done" and steps[OPEN]["queue"] == "geotech" and steps[OPEN]["result"]["queued"] == 2,
              "a queue with no members falls back to the review leads and admins")
        check(steps[APPLICANT]["status"] == "skipped" and steps[APPLICANT]["result"]["condition_id"] == "tell_applicant"
              and steps[APPLICANT]["result"]["target"] == "applicant", "a condition that does not match skips its notification")
        check(steps[QUEUE]["status"] == "pending", "a notification after a check waits for it")
        check(LEADS in steps["structural_review"]["after"] and steps["structural_review"]["status"] == "pending",
              "the review that follows a notification still waits for its checks")
        sent = mails(quiet)
        check(sorted(m["to"] for m in sent) == sorted(leads * 2) and "pat@example.com" not in {m["to"] for m in sent},
              "only the leads are emailed (twice: two notifications); the skipped applicant is not")

        mail = next(m for m in sent if m["to"] == lead.email)
        subject, body, html = mailer.render("workflow_notify", mail["context"])
        record = t.scalar("select coalesce(record_number, name) from projects where id = :p", p=quiet)
        check(subject == f"Review started for {record} in Submit County", "the subject fills the record number and county")
        check("Hello Lee Lead," in body and "<b>Notify QA</b> (Notify QA) reached Tell the leads." in body and "{unknown} stays as typed" in body,
              "the message fills offered placeholders and leaves unknown ones as typed")
        check("&lt;b&gt;Notify QA&lt;/b&gt;" in html and "<b>Notify QA</b>" not in html, "the HTML email escapes the admin's text")
        check(mail["context"]["link"].endswith(f"/projects/{quiet}"), "staff emails link to the staff application page")
        check(t.scalar("select count(*) from activity where event = 'workflow.notify_sent' and project_id = :p", p=quiet) == 2,
              "each sent notification is recorded in the activity log")

        with patch.object(jobs, "run_agent", return_value={"findings": 0, "dropped_no_evidence": 0}), patch.object(workflow, "dispatch"):
            workflow.run_step(steps["references"]["id"], w.id)
        after = steps_of(w.admin.get(f"/projects/{quiet}/workflow").json())
        check(after[QUEUE]["status"] == "done" and after[QUEUE]["result"] == {"target": "queue", "queue": "structural", "queued": 2},
              "after its check, the queue notification emails the queue's members")
        check({u.email for u in reviewers} <= {m["to"] for m in mails(quiet)}, "both structural reviewers are emailed")

        # Matched: the applicant (typed on a staff-entered application) is emailed with the portal link.
        loud = create_project(w, {"notify_applicant": True}, applicant_email="pat@example.com")
        steps = run(w, loud)
        to_applicant = [m for m in mails(loud) if m["to"] == "pat@example.com"]
        check(steps[APPLICANT]["status"] == "done" and steps[APPLICANT]["result"]["queued"] == 1 and len(to_applicant) == 1,
              "a matched condition emails the applicant once")
        check(to_applicant[0]["context"]["link"].endswith(f"/{w.slug}/applications/{loud}") and to_applicant[0]["context"]["name"] == "Pat Applicant",
              "the applicant's email names them and links to the portal")

        # No applicant email: the step still completes, so the workflow is never blocked.
        nobody = create_project(w, {"notify_applicant": True})
        steps = run(w, nobody)
        check(steps[APPLICANT]["status"] == "done" and steps[APPLICANT]["result"] == {"target": "applicant", "queued": 0, "reason": "no_recipients"},
              "a notification with no one to email is done with nothing queued")

        # Run again re-sends (decision 2026-12-01).
        before = len(mails(loud))
        run(w, loud)
        check(len(mails(loud)) == before + 5, "Run again sends the ready notifications again (2 leads, 2 for the open geotech queue, the applicant)")

        # A newer published wording does not change an application pinned to the older configuration.
        changed = deepcopy(draft)
        next(n for n in changed["settings"]["workflow"]["graph"]["nodes"] if n["id"] == LEADS)["subject"] = "New wording {record_number}"
        assert w.admin.put(path + "/draft", json={"content": changed}).status_code == 200
        assert w.admin.post(path + "/publish").status_code == 200
        run(w, quiet)
        check(all(not m["context"]["subject"].startswith("New wording") for m in mails(quiet)), "a pinned application keeps the old wording")
        fresh = create_project(w, {"notify_applicant": False})
        run(w, fresh)
        check(any(m["context"]["subject"].startswith("New wording") for m in mails(fresh)), "a new application uses the newly published wording")
    finally:
        t.cleanup([w.id])
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
