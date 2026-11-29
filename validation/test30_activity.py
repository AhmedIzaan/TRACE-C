"""T1.7 checks: the activity log (backend/app/activity.py, table `activity`). No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test30_activity.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates two
throwaway counties (A and B) with users `*@authkit.invalid` and a few projects, and removes everything at the end (also
when a check fails; the owner deletes activity rows inside a transaction that sets `app.purge_activity`, the only way).
1. Every route: the app's routes with an unsafe method (POST, PUT, PATCH, DELETE) are listed. Each one is called as a county
   admin and must write the activity row named for it (a new request in `STEPS`) unless it is in `NO_ACTIVITY` with a reason.
   A route in neither, or an entry for a route that no longer exists, fails the test: a new endpoint cannot be forgotten.
   A request that fails (409) writes nothing.
2. Append-only: as `fyp_app`, UPDATE, DELETE and TRUNCATE are refused (no privilege); as the owner, UPDATE, DELETE and
   TRUNCATE are refused by the trigger (DELETE only inside a purge transaction); constraints on `actor_kind`.
3. Isolation: row-level security on `activity` (no variable: nothing; A sees A only; inserting a row for B while set to A is
   refused); the API gives B's admin a 404 for A's activity.
4. Read API: `activity.read` for admin, lead and reviewer; 403 for an outside reviewer and an applicant (who can read the
   project); newest first, paging with `limit`/`offset`/`total`; actor name, version number; no secrets in payloads.
5. `Correction.who` is the logged-in user (a `who` in the body is ignored).
6. Worker events: `jobs._run` and `step_agents` write system events (extraction started/finished/failed, intake finished,
   agents run) in the job's county; a payload over the limit is refused.
"""
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

import authkit  # noqa: E402
import formfill  # noqa: E402
from app import applications, activity, auth, config, jobs, outbox, platform_root  # noqa: E402
from app import main as app_main  # noqa: E402
from app import workflow  # noqa: E402
workflow.dispatch = lambda jid, ids: None      # the runner's steps are not sent to the real queue here (T5.1)
from app.db import Session, use_jurisdiction  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Correction, Document, Fact, Job, Page, Project, SubmittedFile, Version  # noqa: E402
from app.schemas import IntakeReport  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
captured = []        # (outbox id, payload) of every mail queued during this test: the invitation links, which the worker scrubs once sent


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def refused(run, words):
    """True when `run()` fails with a database error whose text has one of `words`."""
    try:
        run()
    except DBAPIError as e:
        return any(w in str(e) for w in words)
    return False


def owner_sql(sql, purge=False, **params):
    """Run one statement as the owner in its own transaction (`purge`: with the purge setting on)."""
    with owner.begin() as c:
        if purge:
            c.execute(text("select set_config('app.purge_activity', 'on', true)"))
            c.execute(text("select set_config('app.purge_decisions', 'on', true)"))
        c.execute(text(sql), params)


IMPORT_DOC = "key: act_imported\nname: Imported\ncontent:\n  form: {schema: {type: object, properties: {}}, ui: {}}\n  slots: []\n  settings: {}\n"

# Routes with an unsafe method that write no activity, and why. Everything else must have a step below.
NO_ACTIVITY = {
    ("PUT", "/auth/me"): "profile changes are global and write profile.updated to the platform audit log (test78)",
    **{("POST", f"/auth/{name}"): "accounts are global (no county): an activity row needs a jurisdiction; the events go to the platform "
                                  "audit log `platform_events` (T1.4; test32 checks each one)"
       for name in ("signup", "login", "logout", "password/forgot", "password/reset", "password/change", "verify")},
    ("PATCH", "/portal/{county}/applications/{project_id}"): "a draft's autosave: one row per pause in typing would bury the log; the answers are logged at submit (T3.6)",
    **{("POST", "/platform/counties"): "the platform root's own writes go to the platform audit log (jurisdiction.created; test32); "
                                       "the county has no activity yet",
       ("PATCH", "/platform/counties/{county_id}"): "platform audit log: jurisdiction.updated (test32)",
       ("PUT", "/platform/counties/{county_id}/budget"): "platform audit log budget.updated and the county's activity budget.changed (actor_kind platform); test73",
       ("POST", "/platform/counties/{county_id}/admins"): "writes member.invited in the county (actor_kind platform) and admin.invited in the "
                                                          "platform audit log; checked in test32"},
    **{(m, f"/platform/counties/{{county_id}}/permit-types{tail}"): "the platform root's configuration writes go to the platform audit log and to the county's activity "
                                                                 "(actor_kind platform); checked in test34"
       for m, tail in (("POST", ""), ("POST", "/import"), ("PATCH", "/{key}"), ("PUT", "/{key}/draft"), ("DELETE", "/{key}/draft"), ("POST", "/{key}/publish"))},
    **{(m, f"/platform/counties/{{county_id}}/settings{tail}"): "the platform root's settings writes go to the platform audit log and to the county's activity "
                                                             "(settings.saved, actor_kind platform); checked in test39"
       for m, tail in (("PUT", ""), ("POST", "/logo"))},
    **{("POST", prefix + tail): "only reads: checks answers against a form and changes nothing (T2.2; test35)"
       for prefix in ("/permit-types", "/platform/counties/{county_id}/permit-types")
       for tail in ("/{key}/validate-answers", "/{key}/versions/{number}/validate-answers")},
    ("POST", "/auth/invite/preview"): "changes nothing: says what an invitation token is for",
    **{("POST", f"/auth/mfa/{name}"): "the platform root's second factor is global (no county): events go to the platform audit log "
                                      "(mfa.enrolled, mfa.verified, mfa.failed, mfa.recovery_used; test33 checks each one)"
       for name in ("setup", "confirm", "verify")},
}


class World:
    """Counties A and B, one user per role, and projects to point requests at."""


def build(suffix):
    w = World()
    w.slug = {"a": f"act-a-{suffix}", "b": f"act-b-{suffix}"}
    w.id = {}
    with owner.begin() as c:
        for k, slug in w.slug.items():
            w.id[k] = str(uuid.uuid4())
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                      {"i": w.id[k], "n": f"Activity {slug}", "s": slug})
    mk = authkit.new_user
    w.u = {r: mk(owner, r.replace("_", ""), name=f"Name {r}") for r in ("county_admin", "review_lead", "reviewer", "outside_reviewer", "applicant")}
    w.u["b_admin"] = mk(owner, "badmin", name="Name b_admin")
    w.u["root"] = mk(owner, "root", name="Name root", root=True)
    for role in ("county_admin", "review_lead", "reviewer"):
        authkit.add_membership(owner, w.u[role], w.id["a"], role)
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    w.admin = w.u["county_admin"].client(w.slug["a"])
    make = lambda client, name: client.post("/projects", json={"name": name, "jurisdiction": "x"}).json()["id"]
    w.p = {k: make(w.admin, f"act-{k}") for k in ("versions", "files", "extract", "retry", "corr", "read", "intake_a", "intake_b", "wf", "rel", "appr")}
    w.pb = make(w.u["b_admin"].client(w.slug["b"]), "act-B")
    authkit.add_membership(owner, w.u["outside_reviewer"], w.id["a"], "outside_reviewer",
                           {"applications": [w.p["read"]], "disciplines": ["structural"]})
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u["applicant"].id, "p": w.p["read"]})
        c.execute(text("update versions set status = 'frozen', frozen_at = now() where project_id in (:a, :b)"), {"a": w.p["versions"], "b": w.p["corr"]})
        c.execute(text("update projects set state = 'intake' where id in (:a, :b)"), {"a": w.p["intake_a"], "b": w.p["intake_b"]})
        w.finding = str(uuid.uuid4())
        c.execute(text("insert into findings (id, jurisdiction_id, project_id, version_id, agent, agent_version, kind, severity, discipline, sentence, evidence, fingerprint, status, info, created_at) "
                       "select :f, jurisdiction_id, project_id, id, 'ag', '1', 't.k', 'info', 'structural', 'a finding', '[]', 'fp', 'suggested', '{}', now() from versions where project_id = :p limit 1"),
                  {"f": w.finding, "p": w.p["wf"]})
    with use_jurisdiction(w.id["a"]), Session() as s:
        # A frozen version with one file, page, document and fact: something to correct.
        v = s.query(Version).filter_by(project_id=w.p["corr"]).one()
        f = SubmittedFile(project_id=w.p["corr"], version_id=v.id, slot="reports", name="r.pdf", sha256="e" * 64, size=1, status="blocked")
        s.add(f)
        s.flush()
        d = Document(project_id=w.p["corr"], version_id=v.id, file_id=f.id, kind="report", first_page=1, last_page=1)
        s.add(d)
        s.flush()
        pg = Page(project_id=w.p["corr"], version_id=v.id, file_id=f.id, document_id=d.id, number=1, width=100.0, height=100.0)
        s.add(pg)
        s.flush()
        fact = Fact(project_id=w.p["corr"], version_id=v.id, document_id=d.id, page_id=pg.id, topic="t", value_text="a", quote="a is 1",
                    source="page", step="facts")
        s.add(fact)
        # A file in the open version of the files project, for the delete request.
        v2 = s.query(Version).filter_by(project_id=w.p["files"]).one()
        g = SubmittedFile(project_id=w.p["files"], version_id=v2.id, slot="drawings", name="gone.pdf", sha256="f" * 64, size=1, status="blocked")
        s.add(g)
        s.commit()
        w.fact, w.file_to_delete, w.corr_file, w.corr_version = fact.id, g.id, f.id, v.id
    return w


def rows_for(county, **where):
    clause = " and ".join(f"{k} = :{k}" for k in where)
    with owner.connect() as c:
        return c.execute(text(f"select event, actor_kind, actor_user_id, project_id, version_id, target_type, target_id, payload "
                              f"from activity where jurisdiction_id = :j {'and ' + clause if clause else ''} order by created_at, id"),
                         {"j": county, **where}).mappings().all()


class Fake:     # for the extract request: intake is 'ok' and nothing is queued (the real worker must not pick the job up)
    def __enter__(self):
        self.saved = app_main.report, jobs.enqueue
        app_main.report = lambda project, files, slots: IntakeReport(status="ok", can_extract=True, project_checks=[], files=[])
        jobs.enqueue = lambda job: None
        return self

    def __exit__(self, *exc):
        app_main.report, jobs.enqueue = self.saved


def steps(w):
    """(method, route path) -> (the request, the event it must write). Run in this order: later ones use earlier results."""
    state = {}
    p = w.p

    def call(method, path, expect_status, **kw):
        def go(client):
            reply = client.request(method, path.format(**state), **kw)
            assert reply.status_code == expect_status, f"{method} {path}: {reply.status_code} {reply.text[:200]}"
            if method == "POST" and path.endswith("/corrections"):
                state["correction"] = reply.json()["id"]
            return reply
        return go

    invitee = f"inv-{uuid.uuid4().hex[:8]}@authkit.invalid"
    w.invitee = invitee

    def token_for(address):
        return [p for _, p in captured if p["to"] == address and p["template"] == "invite"][-1]["context"]["link"].split("token=")[1]

    def member_id():
        return scalar("select m.id from memberships m join users u on u.id = m.user_id where u.email = :e and m.ended_at is null", e=invitee)

    def start_upload(client):
        reply = client.post(f"/projects/{p['files']}/uploads", json={"slot": "drawings", "name": "direct.pdf", "size": 9})
        assert reply.status_code == 201, reply.text[:200]
        state["upload"] = reply.json()["file"]["id"]
        return reply

    def complete_upload(client):
        from app import storage
        storage.put(storage.incoming_key(state["upload"]), b"not a pdf")
        reply = client.post(f"/files/{state['upload']}/complete")
        assert reply.status_code == 200, reply.text[:200]
        return reply

    def start_draft(client):
        reply = client.post(f"/portal/{w.slug['a']}/applications", json={"permit_type": "house"})
        assert reply.status_code == 201, reply.text[:200]
        state["draft"] = reply.json()["id"]
        return reply

    def submit_draft(client):
        """A complete draft (answers from its schema; a checked file in each required slot, written directly: no worker here), submitted."""
        body = client.post(f"/portal/{w.slug['a']}/applications", json={"permit_type": "house"}).json()
        body = client.patch(f"/portal/{w.slug['a']}/applications/{body['id']}", json={"answers": formfill.answers(body["form"])}).json()
        with owner.begin() as c:
            version = c.execute(text("select id from versions where project_id = :p"), {"p": body["id"]}).scalar()
            for s in body["slots"]:
                if s["required"]:
                    c.execute(text("insert into files (id, project_id, version_id, jurisdiction_id, slot, name, sha256, size, status, checks, info, uploaded_at) "
                                   "values (gen_random_uuid()::text, :p, :v, :j, :s, 'set.pdf', repeat('a', 64), 1, 'ok', '[]', '{}', now())"),
                              {"p": body["id"], "v": version, "j": w.id["a"], "s": s["key"]})
        with Fake():
            return call("POST", f"/portal/{w.slug['a']}/applications/{body['id']}/submit", 200, json={"certify": True, "name": "Test Applicant"})(client)

    def corrections_world(client):
        """An application of the client's whose county sent a comment (T7.2): complete files, a frozen version, a released comment, state corrections_sent."""
        if "corr_app" in state:
            return state["corr_app"], state["corr_comment"]
        body = client.post(f"/portal/{w.slug['a']}/applications", json={"permit_type": "house"}).json()
        body = client.patch(f"/portal/{w.slug['a']}/applications/{body['id']}", json={"answers": formfill.answers(body["form"])}).json()
        with owner.begin() as c:
            version = c.execute(text("select id from versions where project_id = :p"), {"p": body["id"]}).scalar()
            for s in body["slots"]:
                if s["required"]:
                    c.execute(text("insert into files (id, project_id, version_id, jurisdiction_id, slot, name, sha256, size, status, checks, info, uploaded_at) "
                                   "values (gen_random_uuid()::text, :p, :v, :j, :s, 'set.pdf', repeat('a', 64), 1, 'ok', '[]', '{}', now())"),
                              {"p": body["id"], "v": version, "j": w.id["a"], "s": s["key"]})
            comment = str(uuid.uuid4())
            c.execute(text("update versions set status = 'frozen', frozen_at = now() where id = :v"), {"v": version})
            c.execute(text("update projects set state = 'corrections_sent', record_number = 'ACT-1' where id = :p"), {"p": body["id"]})
            c.execute(text("insert into comments (id, jurisdiction_id, project_id, version_id, round, kind, body, author_id, released_at) "
                           "values (:c, :j, :p, :v, 1, 'comment', 'fix it', :a, now())"), {"c": comment, "j": w.id["a"], "p": body["id"], "v": version, "a": w.u["reviewer"].id})
        state["corr_app"], state["corr_comment"] = body["id"], comment
        return body["id"], comment

    def c_start(client):
        pid, _ = corrections_world(client)
        return call("POST", f"/portal/{w.slug['a']}/applications/{pid}/corrections/start", 200)(client)

    def c_answer(client):
        pid, comment = corrections_world(client)
        return call("PUT", f"/portal/{w.slug['a']}/applications/{pid}/comments/{comment}/answer", 200, json={"body": "done"})(client)

    def c_resubmit(client):
        pid, _ = corrections_world(client)
        with Fake():      # the extraction job it queues is not sent to the real worker (its own activity would land in the refused-requests window below)
            return call("POST", f"/portal/{w.slug['a']}/applications/{pid}/resubmit", 200, json={"certify": True, "name": "Test Applicant"})(client)

    def invite(client):
        reply = client.post("/members/invitations", json={"email": invitee, "role": "reviewer"})
        assert reply.status_code == 201, reply.text
        state["inv"] = reply.json()["id"]

    def resend(client):
        assert client.post(f"/members/invitations/{state['inv']}/resend").status_code == 200

    def revoke(client):
        reply = client.post("/members/invitations", json={"email": f"revoke-{invitee}", "role": "reviewer"})
        assert reply.status_code == 201, reply.text
        assert client.delete(f"/members/invitations/{reply.json()['id']}").status_code == 204

    def accept(client):          # a new person, not logged in: the joiner is the actor
        reply = TestClient(app).post("/auth/invite/accept", json={"token": token_for(invitee), "name": "Joiner", "password": authkit.PASSWORD})
        assert reply.status_code == 200, reply.text

    def grant(client):
        reply = client.post("/support/grants", json={"grantee_email": w.u["root"].email, "hours": 3, "reason": "activity test"})
        assert reply.status_code == 201, reply.text
        state["grant"] = reply.json()["id"]

    def config_flow(client):         # permit_type.created, then the rest in the next steps
        reply = client.post("/permit-types", json={"template": "house"})
        assert reply.status_code == 201, reply.text
        state["draft_content"] = reply.json()["draft"]["content"]

    def settings_save(client):
        reply = client.put("/settings", json={"content": {"branding": {"display_name": "Activity County"}}})
        assert reply.status_code == 200, reply.text

    def settings_logo(client):
        import pymupdf
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 32, 32), False)
        pix.clear_with(150)
        reply = client.post("/settings/logo", files={"file": ("logo.png", pix.tobytes("png"), "image/png")})
        assert reply.status_code == 200, reply.text

    def config_import(client):
        reply = client.post("/permit-types/import", content=IMPORT_DOC)
        assert reply.status_code == 201, reply.text

    def wf_ids(client):          # a run on the in_review project `wf`, its checks done and the person's step waiting (T5.1)
        client.post(f"/projects/{p['wf']}/workflow/run", json={})
        with owner.begin() as c:
            c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id in (select id from workflow_runs where project_id = :p and status = 'running')"), {"p": p["wf"]})
            c.execute(text("update step_runs set status = 'waiting' where kind = 'human' and run_id in (select id from workflow_runs where project_id = :p and status = 'running')"), {"p": p["wf"]})
            return c.execute(text("select s.id, s.run_id from step_runs s join workflow_runs r on r.id = s.run_id where r.project_id = :p and r.status = 'running' and s.kind = 'human'"), {"p": p["wf"]}).one()

    def wf_complete(client):
        step, _ = wf_ids(client)
        return call("POST", f"/projects/{p['wf']}/workflow/steps/{step}/complete", 200)(client)

    def wf_retry(client):
        step, run = wf_ids(client)
        with owner.begin() as c:
            c.execute(text("update step_runs set status = 'failed', error = 'x' where run_id = :r and kind = 'agent' and node_id = 'seals'"), {"r": run})
            c.execute(text("update step_runs set status = 'pending' where id = :s"), {"s": step})
            failed = c.execute(text("select id from step_runs where run_id = :r and node_id = 'seals'"), {"r": run}).scalar()
        return call("POST", f"/projects/{p['wf']}/workflow/steps/{failed}/retry", 200)(client)

    def task_ready(client):      # a waiting human step on `wf`; returns its id (the project's run is restarted)
        client.post(f"/projects/{p['wf']}/workflow/run", json={})
        with owner.begin() as c:
            c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id in (select id from workflow_runs where project_id = :p and status = 'running')"), {"p": p["wf"]})
            c.execute(text("update step_runs set status = 'waiting', assignee_user_id = null, started_at = now() where kind = 'human' and run_id in (select id from workflow_runs where project_id = :p and status = 'running')"), {"p": p["wf"]})
            return c.execute(text("select s.id from step_runs s join workflow_runs r on r.id = s.run_id where r.project_id = :p and r.status = 'running' and s.kind = 'human'"), {"p": p["wf"]}).scalar()

    def t_claim(client):
        return call("POST", f"/tasks/{task_ready(client)}/claim", 200)(client)

    def t_release(client):
        task = task_ready(client)
        client.post(f"/tasks/{task}/claim")
        return call("POST", f"/tasks/{task}/release", 200)(client)

    def t_assign(client):
        return call("POST", f"/tasks/{task_ready(client)}/assign", 200, json={"user_id": w.u["reviewer"].id})(client)

    def new_note(client):
        reply = client.post(f"/projects/{p['wf']}/comments", json={"kind": "note", "body": "an internal note"})
        assert reply.status_code == 201, reply.text
        return reply.json()

    def c_edit(client):
        note = new_note(client)
        return call("PATCH", f"/comments/{note['id']}", 200, json={"body": "a changed note", "base_version": 1})(client)

    def c_resolve(client):
        return call("POST", f"/comments/{new_note(client)['id']}/resolve", 200)(client)

    def c_reopen(client):
        note = new_note(client)
        client.post(f"/comments/{note['id']}/resolve")
        return call("POST", f"/comments/{note['id']}/reopen", 200)(client)

    def c_withdraw(client):
        return call("DELETE", f"/comments/{new_note(client)['id']}", 204)(client)

    def release(client):
        client.post(f"/projects/{p['rel']}/comments", json={"body": "for the round"})
        return call("POST", f"/projects/{p['rel']}/rounds/release", 201, json={})(client)

    def approve(client):
        """A project in review with a stored drawing set and nothing open: the lead approves it (T7.5)."""
        import pymupdf
        from app import storage
        doc = pymupdf.open()
        doc.new_page(width=600, height=400).insert_text((40, 40), "S-1")
        data = doc.tobytes()
        import hashlib
        sha = hashlib.sha256(data).hexdigest()
        key = storage.file_key(sha)
        storage.put(key, data)
        with owner.begin() as c:
            version = c.execute(text("select id from versions where project_id = :p"), {"p": p["appr"]}).scalar()
            c.execute(text("insert into files (id, project_id, version_id, jurisdiction_id, slot, name, sha256, size, pages, status, checks, info, uploaded_at, object_key) "
                           "values (gen_random_uuid()::text, :p, :v, :j, 'drawings', 'set.pdf', :h, :z, 1, 'ok', '[]', '{}', now(), :k)"),
                      {"p": p["appr"], "v": version, "j": w.id["a"], "h": sha, "z": len(data), "k": key})
        state["stamped"] = p["appr"]
        return call("POST", f"/projects/{p['appr']}/approve", 201)(client)

    def edition_set(client):
        return call("PUT", f"/projects/{p['wf']}/code-editions/IBC", 200, json={"edition": "2018", "reason": "applied under the old code"})(client)

    def edition_reset(client):
        client.put(f"/projects/{p['wf']}/code-editions/IBC", json={"edition": "2021", "reason": "applied under another code"})
        return call("DELETE", f"/projects/{p['wf']}/code-editions/IBC", 200)(client)

    def tpl_new(client):
        return call("POST", "/comment-templates", 201, json={"title": "Scale", "body": "Show the scale."})(client)

    def tpl_make(client):
        reply = client.post("/comment-templates", json={"title": "Temp", "body": "Wording."})
        assert reply.status_code == 201, reply.text
        return reply.json()

    def tpl_patch(client):
        return call("PATCH", f"/comment-templates/{tpl_make(client)['id']}", 200, json={"body": "New wording."})(client)

    def tpl_archive(client):
        return call("DELETE", f"/comment-templates/{tpl_make(client)['id']}", 204)(client)

    def extract(client):
        with Fake():
            return call("POST", f"/projects/{p['extract']}/extract", 202)(client)

    def retry(client):         # a run that failed after its first step (T4.1): the retry carries on with the rest
        with owner.begin() as c:
            version = c.execute(text("select id from versions where project_id = :p order by number desc limit 1"), {"p": p["retry"]}).scalar()
            c.execute(text("insert into jobs (id, jurisdiction_id, project_id, version_id, kind, status, progress, gemini_calls, created_at, steps, summary, error) "
                           "values (gen_random_uuid()::text, :j, :p, :v, 'extraction', 'failed', 0.2, 0, now(), '[]'::jsonb, '{\"pages\": {}}'::jsonb, 'the reader fell over')"), {"j": w.id["a"], "p": p["retry"], "v": version})
        with Fake():
            return call("POST", f"/projects/{p['retry']}/retry", 202)(client)

    return {
        ("POST", "/projects"): (call("POST", "/projects", 201, json={"name": "act-new", "jurisdiction": "x"}), "project.created"),
        ("PATCH", "/projects/{project_id}"): (call("PATCH", f"/projects/{p['files']}", 200, json={"scope": "same", "warnings_accepted": True}), "project.updated"),
        ("POST", "/projects/{project_id}/versions"): (call("POST", f"/projects/{p['versions']}/versions", 201), "version.created"),
        ("POST", "/projects/{project_id}/files"): (call("POST", f"/projects/{p['files']}/files", 201, data={"slot": "drawings"},
                                                        files={"file": ("x.txt", b"not a pdf", "text/plain")}), "file.uploaded"),
        ("POST", "/projects/{project_id}/uploads"): (start_upload, "file.upload_started"),
        ("POST", "/files/{file_id}/complete"): (complete_upload, "file.uploaded"),
        ("DELETE", "/files/{file_id}"): (call("DELETE", f"/files/{w.file_to_delete}", 204), "file.deleted"),
        ("POST", "/projects/{project_id}/extract"): (extract, "extraction.requested"),
        ("POST", "/projects/{project_id}/retry"): (retry, "extraction.retried"),
        ("PUT", "/projects/{project_id}/code-editions/{code}"): (edition_set, "application.code_edition_set"),
        ("DELETE", "/projects/{project_id}/code-editions/{code}"): (edition_reset, "application.code_edition_reset"),
        ("POST", "/comment-templates"): (tpl_new, "template.created"),
        ("PATCH", "/comment-templates/{template_id}"): (tpl_patch, "template.updated"),
        ("DELETE", "/comment-templates/{template_id}"): (tpl_archive, "template.archived"),
        ("POST", "/projects/{project_id}/approve"): (approve, "application.approved"),
        ("POST", "/projects/{project_id}/rounds/release"): (release, "round.released"),
        ("POST", "/projects/{project_id}/comments"): (lambda client: new_note(client), "comment.created"),
        ("PATCH", "/comments/{comment_id}"): (c_edit, "comment.edited"),
        ("DELETE", "/comments/{comment_id}"): (c_withdraw, "comment.withdrawn"),
        ("POST", "/comments/{comment_id}/resolve"): (c_resolve, "comment.resolved"),
        ("POST", "/comments/{comment_id}/reopen"): (c_reopen, "comment.reopened"),
        ("POST", "/tasks/{task_id}/claim"): (t_claim, "task.claimed"),
        ("POST", "/tasks/{task_id}/release"): (t_release, "task.released"),
        ("POST", "/tasks/{task_id}/assign"): (t_assign, "task.assigned"),
        ("POST", "/projects/{project_id}/priority"): (call("POST", f"/projects/{p['wf']}/priority", 200, json={"priority": "expedited"}), "project.priority_changed"),
        ("POST", "/findings/{finding_id}/decision"): (call("POST", f"/findings/{w.finding}/decision", 200, json={"decision": "confirmed"}), "finding.decided"),
        ("PUT", "/queues/{queue}/members"): (call("PUT", "/queues/reviewer/members", 200, json={"user_ids": [w.u["reviewer"].id]}), "queue.members_changed"),
        ("POST", "/projects/{project_id}/intake/accept"): (call("POST", f"/projects/{p['intake_a']}/intake/accept", 200), "application.state_changed"),
        ("POST", "/projects/{project_id}/intake/return"): (call("POST", f"/projects/{p['intake_b']}/intake/return", 200, json={"message": "fix the soils report"}), "application.state_changed"),
        ("POST", "/projects/{project_id}/workflow/run"): (call("POST", f"/projects/{p['wf']}/workflow/run", 201, json={}), "workflow.started"),
        ("POST", "/projects/{project_id}/workflow/steps/{step_id}/complete"): (wf_complete, "workflow.step_completed"),
        ("POST", "/projects/{project_id}/workflow/steps/{step_id}/retry"): (wf_retry, "workflow.step_retried"),
        ("POST", "/projects/{project_id}/corrections"): (call("POST", f"/projects/{p['corr']}/corrections", 201, json={
            "target": "facts", "row_id": w.fact, "field": "value_text", "new_value": "b", "reason": "misread", "who": "someone else"}), "correction.created"),
        ("POST", "/corrections/{correction_id}/withdraw"): (lambda client: call("POST", f"/corrections/{state['correction']}/withdraw", 200)(client), "correction.withdrawn"),
        ("POST", "/members/invitations"): (invite, "member.invited"),
        ("POST", "/members/invitations/{invitation_id}/resend"): (resend, "member.invited"),
        ("DELETE", "/members/invitations/{invitation_id}"): (revoke, "member.invite_revoked"),
        ("POST", "/auth/invite/accept"): (accept, "member.joined"),
        ("PATCH", "/members/{membership_id}"): (lambda client: call("PATCH", f"/members/{member_id()}", 200, json={"role": "review_lead"})(client), "member.role_changed"),
        ("POST", "/members/{membership_id}/end"): (lambda client: call("POST", f"/members/{member_id()}/end", 200)(client), "member.ended"),
        ("POST", "/permit-types"): (config_flow, "permit_type.created"),
        ("POST", "/permit-types/import"): (config_import, "permit_type.created"),
        ("PUT", "/permit-types/{key}/draft"): (lambda client: call("PUT", "/permit-types/house/draft", 200, json={"content": {**state["draft_content"], "settings": {"x": 1}}})(client), "config.draft_saved"),
        ("POST", "/permit-types/{key}/publish"): (call("POST", "/permit-types/house/publish", 200), "config.published"),
        ("PATCH", "/permit-types/{key}"): (call("PATCH", "/permit-types/house", 200, json={"name": "House renamed"}), "permit_type.updated"),
        ("DELETE", "/permit-types/{key}/draft"): (lambda client: (client.put("/permit-types/house/draft", json={"content": {**state["draft_content"], "settings": {"y": 2}}}), call("DELETE", "/permit-types/house/draft", 204)(client))[1], "config.draft_discarded"),
        ("PUT", "/settings"): (settings_save, "settings.saved"),
        ("POST", "/settings/logo"): (settings_logo, "settings.saved"),
        ("POST", "/support/grants"): (grant, "support.granted"),
        ("POST", "/support/grants/{grant_id}/revoke"): (lambda client: call("POST", f"/support/grants/{state['grant']}/revoke", 200)(client), "support.revoked"),
        ("POST", "/portal/{county}/applications"): (start_draft, "application.draft_created"),
        ("POST", "/portal/{county}/applications/{project_id}/submit"): (submit_draft, "application.submitted"),
        ("DELETE", "/portal/{county}/applications/{project_id}"): (lambda client: call("DELETE", f"/portal/{w.slug['a']}/applications/{state['draft']}", 204)(client), "application.draft_deleted"),
        ("POST", "/portal/{county}/applications/{project_id}/corrections/start"): (c_start, "version.created"),
        ("PUT", "/portal/{county}/applications/{project_id}/comments/{comment_id}/answer"): (c_answer, "comment.answered"),
        ("POST", "/portal/{county}/applications/{project_id}/resubmit"): (c_resubmit, "application.resubmitted"),
    }


def unsafe_routes():
    own = [r for r in app.routes if isinstance(r, APIRoute)]
    seen = {(m, r.path) for r in own + [r for r in auth.router.routes + platform_root.router.routes + applications.router.routes if isinstance(r, APIRoute)]
            for m in r.methods if m in ("POST", "PUT", "PATCH", "DELETE")}
    return sorted(seen)


def every_route(w):
    print("every route that changes data writes activity")
    routes, plan = unsafe_routes(), steps(w)
    check(len(routes) >= 15, f"the app has {len(routes)} routes with an unsafe method")
    missing = [r for r in routes if r not in plan and r not in NO_ACTIVITY]
    check(not missing, f"every unsafe route has a request here or a reason in NO_ACTIVITY ({missing})")
    stale = [r for r in list(plan) + list(NO_ACTIVITY) if r not in routes]
    check(not stale, f"no entry here is for a route that does not exist ({stale})")
    check(not (set(plan) & set(NO_ACTIVITY)), "no route is both tested and allow-listed")
    check(all(NO_ACTIVITY.values()) and all(k[1].startswith(("/auth/", "/platform/")) or k[1].endswith("validate-answers") or k == ("PATCH", "/portal/{county}/applications/{project_id}") for k in NO_ACTIVITY),
          "the allow-list holds only /auth/* and /platform/* routes (they write the platform audit log, test32) and the read-only validate-answers checks, each with a reason")
    admin = w.u["county_admin"]
    for route, (go, event) in plan.items():
        before = rows_for(w.id["a"])
        go(w.admin)
        new = rows_for(w.id["a"])[len(before):]
        mine = [r for r in new if r["event"] == event]
        check(len(mine) >= 1, f"{route[0]} {route[1]}: wrote {event} ({len(new)} new row(s))")
        row = mine[0]
        if event.startswith(("member.", "support.", "permit_type.", "config.", "settings.", "queue.", "template.")):     # about a person or a grant, not an application; a joiner is its own actor
            actor = scalar("select id from users where email = :e", e=w.invitee) if event == "member.joined" else admin.id
            check(row["actor_kind"] == "user" and row["actor_user_id"] == actor and row["project_id"] is None and row["target_type"] and row["target_id"],
                  f"  {event}: actor is {'the joiner' if event == 'member.joined' else 'the admin'}, names a {row['target_type']} ({row['payload']})")
            continue
        check(row["actor_kind"] == "user" and row["actor_user_id"] == admin.id and row["project_id"] is not None and row["target_type"] and row["target_id"],
              f"  {event}: actor is the admin, names the project and a target ({row['target_type']})")
    # a refused request leaves no row (first let the real worker finish the file checks the steps above queued: their activity lands whenever it is done)
    import time
    for _ in range(90):
        if not scalar("select count(*) from jobs where jurisdiction_id = :j and status in ('queued', 'running')", j=w.id["a"]):
            break
        time.sleep(1)
    time.sleep(1)
    before = len(rows_for(w.id["a"]))
    check(w.admin.post(f"/projects/{w.p['files']}/versions").status_code == 409, "creating a version while the last is open: 409")
    check(w.admin.patch(f"/projects/{w.p['files']}", json={"nonsense": 1}).status_code == 422, "an unknown field: 422")
    check(w.admin.delete(f"/files/{w.file_to_delete}").status_code == 404, "deleting a file twice: 404")
    mine = scalar("select id from memberships where user_id = :u and jurisdiction_id = :j and ended_at is null", u=admin.id, j=w.id["a"])
    check(w.admin.post(f"/members/{mine}/end").status_code == 409, "ending the last county admin: 409")
    check(w.admin.patch(f"/members/{mine}", json={"role": "reviewer"}).status_code == 409, "demoting the last county admin: 409")
    check(w.admin.post("/members/invitations", json={"email": "not-an-email", "role": "reviewer"}).status_code == 422, "an invalid invitation: 422")
    check(w.admin.delete("/members/invitations/nope").status_code == 404, "revoking an unknown invitation: 404")
    after_rows = rows_for(w.id["a"])
    check(len(after_rows) == before, "requests that fail write no activity (new: %s)" % [r["event"] for r in after_rows[before:]])
    # what the events say
    up = next(r for r in rows_for(w.id["a"], event="file.uploaded") if r["project_id"] == w.p["files"])
    check(up["payload"]["slot"] == "drawings" and up["payload"]["name"] == "x.txt" and up["payload"]["blocked"] is True and up["payload"]["version"] == 1,
          f"file.uploaded says slot, name, version, whether it was blocked ({up['payload']})")
    pu = next(r for r in rows_for(w.id["a"], event="project.updated") if r["project_id"] == w.p["files"])
    check(pu["payload"] == {"fields": ["scope", "warnings_accepted"], "warnings_accepted": True}, f"project.updated names the fields ({pu['payload']})")
    check(scalar("select count(*) from activity where jurisdiction_id = :j and event in ('correction.created', 'correction.withdrawn')", j=w.id["a"]) == 2, "one correction.created and one correction.withdrawn")


def append_only(w):
    print("append-only")
    a = w.id["a"]
    one = lambda: scalar("select id from activity where jurisdiction_id = :j limit 1", j=a)
    target = one()
    check(scalar("select has_table_privilege('fyp_app','activity','INSERT') and has_table_privilege('fyp_app','activity','SELECT')"), "fyp_app may INSERT and SELECT")
    none = scalar("select has_table_privilege('fyp_app','activity','UPDATE') or has_table_privilege('fyp_app','activity','DELETE') "
                  "or has_table_privilege('fyp_app','activity','TRUNCATE')")
    check(not none, "fyp_app has no UPDATE, DELETE or TRUNCATE privilege")
    for what, sql in (("UPDATE", "update activity set event = 'x' where id = :i"), ("DELETE", "delete from activity where id = :i"),
                      ("TRUNCATE", "truncate activity")):
        def run(sql=sql):
            with use_jurisdiction(a), Session() as s:
                s.execute(text(sql), {"i": target} if ":i" in sql else {})
                s.commit()
        check(refused(run, ["permission denied"]), f"as fyp_app: {what} is refused (permission denied)")
    for what, sql in (("UPDATE", "update activity set event = 'x' where id = :i"), ("DELETE", "delete from activity where id = :i"),
                      ("TRUNCATE", "truncate activity")):
        def run(sql=sql):
            owner_sql(sql, **({"i": target} if ":i" in sql else {}))
        check(refused(run, ["append-only"]), f"as the owner: {what} is refused by the trigger")
    before = scalar("select count(*) from activity")
    check(scalar("select event from activity where id = :i", i=target) != "x" and scalar("select count(*) from activity") == before, "nothing was changed")
    # the purge path (retention, clean-up) works only inside a transaction that asks for it
    with owner.begin() as c:
        c.execute(text("insert into activity (id, jurisdiction_id, actor_kind, event) values ('act-purge-test', :j, 'system', 'test.purge')"), {"j": a})
    check(refused(lambda: owner_sql("delete from activity where id = 'act-purge-test'"), ["append-only"]),
          "the owner cannot delete without the purge setting")
    with owner.begin() as c:
        authkit.purge_activity(c, "id = 'act-purge-test'")
    check(scalar("select count(*) from activity where id = 'act-purge-test'") == 0, "with the purge setting the owner can delete (clean-up, retention)")
    owner_sql("insert into activity (id, jurisdiction_id, actor_kind, event) values ('act-purge-test', :j, 'system', 'test.purge')", j=a)
    check(refused(lambda: owner_sql("update activity set event = 'x' where id = 'act-purge-test'", purge=True), ["append-only"]),
          "the purge setting does not allow UPDATE")
    with owner.begin() as c:
        authkit.purge_activity(c, "id = 'act-purge-test'")
    bad = lambda kind, user: refused(lambda: owner_sql(
        "insert into activity (id, jurisdiction_id, actor_kind, actor_user_id, event) values (:i, :j, :k, :u, 'x.y')",
        i=str(uuid.uuid4()), j=a, k=kind, u=user), ["violates check"])
    check(bad("robot", None) and bad("user", None), "actor_kind must be user, system or support; a user needs an id")


def isolation(w):
    print("isolation")
    a, b = w.id["a"], w.id["b"]
    n_a, n_b = scalar("select count(*) from activity where jurisdiction_id = :j", j=a), scalar("select count(*) from activity where jurisdiction_id = :j", j=b)
    check(n_a > 10 and n_b >= 1, f"set-up: A has {n_a} rows, B has {n_b}")
    with Session() as s:
        check(s.execute(text("select count(*) from activity")).scalar() == 0, "no jurisdiction set: activity returns no rows")
    with use_jurisdiction(a), Session() as s:
        check(s.execute(text("select count(*) from activity")).scalar() == n_a, "set to A: exactly A's rows")
        check(s.execute(text("select count(*) from activity where jurisdiction_id = :b"), {"b": b}).scalar() == 0, "set to A: B's rows are invisible")
    with use_jurisdiction(b), Session() as s:
        check(s.execute(text("select count(*) from activity")).scalar() == n_b, "set to B: exactly B's rows")
    def foreign():
        with use_jurisdiction(a), Session() as s:
            s.execute(text("insert into activity (id, jurisdiction_id, actor_kind, event) values (:i, :b, 'system', 'x.y')"), {"i": str(uuid.uuid4()), "b": b})
            s.commit()
    check(refused(foreign, ["row-level security"]), "set to A: inserting a row for B is refused (row-level security)")
    bclient = w.u["b_admin"].client(w.slug["b"])
    check(bclient.get(f"/projects/{w.p['read']}/activity").status_code == 404, "B's admin: A's project activity is 404")
    check(bclient.get(f"/projects/{w.pb}/activity").json()["total"] == n_b, "B's admin: sees B's own activity only")
    check(w.u["county_admin"].client(w.slug["b"]).get(f"/projects/{w.pb}/activity").status_code == 404, "A's admin, header B: 404 (no role there)")


def read_api(w):
    print("read API")
    p = w.p["read"]
    for role, status in (("county_admin", 200), ("review_lead", 200), ("reviewer", 200), ("outside_reviewer", 403), ("applicant", 403)):
        r = w.u[role].client(w.slug["a"]).get(f"/projects/{p}/activity")
        check(r.status_code == status, f"{role}: GET activity of a project it can read -> {r.status_code} (expected {status})")
    other = w.p["files"]
    check(w.u["outside_reviewer"].client(w.slug["a"]).get(f"/projects/{other}/activity").status_code == 404, "outside reviewer: another application: 404")
    check(w.u["applicant"].client(w.slug["a"]).get(f"/projects/{other}/activity").status_code == 404, "applicant: someone else's project: 404")
    check(TestClientless(w.slug["a"]).get(f"/projects/{p}/activity").status_code == 401, "no session: 401")
    lead = w.u["review_lead"].client(w.slug["a"])
    # make some history on the read project: a version and an update
    for i in range(3):
        check(w.u["reviewer"].client(w.slug["a"]).patch(f"/projects/{p}", json={"scope": f"s{i}"}).status_code == 200, f"update {i}")
    page = lead.get(f"/projects/{p}/activity").json()
    items = page["items"]
    events = [i["event"] for i in items]
    check(events == ["project.updated"] * 3 + ["project.created"] and page["total"] == 4 and page["limit"] == 50 and page["offset"] == 0,
          f"newest first: {events}, total {page['total']}")
    check([i["created_at"] for i in items] == sorted((i["created_at"] for i in items), reverse=True), "created_at descends")
    check(items[0]["actor_name"] == "Name reviewer" and items[0]["actor_kind"] == "user" and items[0]["actor_user_id"] == w.u["reviewer"].id
          and items[-1]["actor_name"] == "Name county_admin", "actor name and id are those of the user who acted")
    check(items[0]["target_type"] == "project" and items[0]["target_id"] == p and items[0]["payload"] == {"fields": ["scope"]}, "target and payload")
    first = lead.get(f"/projects/{p}/activity", params={"limit": 2}).json()
    second = lead.get(f"/projects/{p}/activity", params={"limit": 2, "offset": 2}).json()
    check(len(first["items"]) == 2 and len(second["items"]) == 2 and first["total"] == 4 and
          [i["id"] for i in first["items"] + second["items"]] == [i["id"] for i in items], "paging: limit and offset cut the same list")
    check(lead.get(f"/projects/{p}/activity", params={"limit": 0}).status_code == 422 and lead.get(f"/projects/{p}/activity", params={"limit": 500}).status_code == 422,
          "limit must be 1..200")
    v = w.u["county_admin"].client(w.slug["a"]).get(f"/projects/{w.p['versions']}/activity").json()["items"]
    made = next(i for i in v if i["event"] == "version.created")
    check(made["version"] == 2 and made["payload"]["number"] == 2, "an event that names a version carries its number")
    blob = repr([r["payload"] for r in rows_for(w.id["a"])]).lower()
    check(not any(word in blob for word in ("password", "token", "secret", "cookie", "%pdf")), "no payload mentions a password, token, secret, cookie or file contents")
    try:
        activity.record(None, None, "x.y", payload={"text": "x" * (activity.MAX_PAYLOAD + 1)})
        big = False
    except ValueError:
        big = True
    check(big, f"a payload over {activity.MAX_PAYLOAD} characters is refused")


def TestClientless(slug):
    from fastapi.testclient import TestClient
    return TestClient(app, headers={"X-Jurisdiction": slug})


def correction_who(w):
    print("Correction.who")
    p = w.p["corr"]
    reviewer = w.u["reviewer"].client(w.slug["a"])
    r = reviewer.post(f"/projects/{p}/corrections", json={"target": "facts", "row_id": w.fact, "field": "unit", "new_value": "psf", "who": "Somebody Else"})
    check(r.status_code == 201 and r.json()["who"] == "Name reviewer", f"who is the logged-in user, not the body's ({r.json().get('who')})")
    with owner.connect() as c:
        stored = c.execute(text("select who from corrections where id = :i"), {"i": r.json()["id"]}).scalar()
    check(stored == "Name reviewer", "...and so is the stored column")
    r2 = reviewer.post(f"/projects/{p}/corrections", json={"target": "facts", "row_id": w.fact, "field": "unit", "new_value": "ksf"})
    check(r2.status_code == 201 and r2.json()["who"] == "Name reviewer", "a request with no `who` at all is accepted")
    row = next(r for r in rows_for(w.id["a"], event="correction.created") if r["target_id"] == r2.json()["id"])
    check(row["actor_user_id"] == w.u["reviewer"].id and row["payload"]["field"] == "unit" and row["payload"]["new"] == "ksf", "the activity row names the same user")
    lead = w.u["review_lead"].client(w.slug["a"])
    r3 = lead.post(f"/corrections/{r2.json()['id']}/withdraw")
    check(r3.status_code == 200 and rows_for(w.id["a"], event="correction.withdrawn")[-1]["actor_user_id"] == w.u["review_lead"].id,
          "withdrawing is logged with the user who withdrew")


def worker(w):
    print("worker events")
    a, p = w.id["a"], w.p["corr"]
    def make(kind, **kw):
        with use_jurisdiction(a), Session() as s:
            job = Job(project_id=p, version_id=w.corr_version, kind=kind, **kw)
            s.add(job)
            s.commit()
            return job.id
    def last(event, job_id):
        found = [r for r in rows_for(a, event=event) if r["target_id"] == job_id]
        return found[-1] if found else None
    ok = make("extraction", steps=["agents"])
    jobs._run(ok, a, lambda session, job: None)
    started, finished = last("extraction.started", ok), last("extraction.finished", ok)
    check(started and finished and started["actor_kind"] == "system" and started["actor_user_id"] is None and finished["actor_kind"] == "system",
          "an extraction writes started and finished as the system")
    check(finished["project_id"] == p and finished["version_id"] == w.corr_version and finished["payload"]["steps"] == ["agents"] and finished["payload"]["version"] == 1,
          f"...naming project, version, steps ({finished['payload']})")
    bad = make("extraction")
    def boom(session, job):
        raise RuntimeError("boom " + "x" * 600)
    try:
        jobs._run(bad, a, boom)
        raised = False
    except RuntimeError:
        raised = True
    failed = last("extraction.failed", bad)
    check(raised and failed and failed["actor_kind"] == "system" and 0 < len(failed["payload"]["error"]) <= 300 and last("extraction.finished", bad) is None,
          "a failing extraction writes extraction.failed (error cut to 300 characters) and no finished")
    with use_jurisdiction(a), Session() as s:
        check(s.get(Job, bad).status == "failed" and s.get(Job, ok).status == "done", "the job rows say failed and done")
    intake = make("intake", file_id=w.corr_file)
    jobs._run(intake, a, lambda session, job: None)
    done = last("intake.finished", intake)
    check(done and done["payload"]["status"] == "blocked" and done["payload"]["file"] == "r.pdf" and last("extraction.started", intake) is None,
          "an intake job writes intake.finished with the file's status (and no 'started')")
    agents_job = make("extraction")
    with use_jurisdiction(a), Session() as s:
        job, project = s.get(Job, agents_job), s.get(Project, p)
        summary = jobs.step_agents(s, job, project, (0, 1))
    row = last("agents.run", agents_job)
    check(row and row["actor_kind"] == "system" and row["payload"]["findings"] == summary["findings"] and set(row["payload"]["agents"]) | set(row["payload"]["failed_agents"]) >= set(summary["agents"]),
          f"the agents step writes agents.run ({row['payload'] if row else None})")
    check(scalar("select count(*) from activity where jurisdiction_id = :j and event like 'extraction.%' and target_id = :t", j=w.id["b"], t=ok) == 0,
          "the worker's rows are in the job's county only")


def cleanup(w_ids):
    authkit.remove_users(owner)
    with owner.begin() as c:
        ids = [r[0] for r in c.execute(text("select id from outbox where payload->>'to' like '%@authkit.invalid'"))]
        c.execute(text("delete from outbox where payload->>'to' like '%@authkit.invalid'"))
    for i in ids:        # mail files the real worker wrote (only seen when cache/ is mounted)
        (Path("/code/cache/mail") / f"{i}.eml").unlink(missing_ok=True)
    from app import storage
    for j in w_ids:        # the logo the settings step uploaded (T2.7)
        storage.delete_prefix(f"logos/{j}/")
    with owner.connect() as c:        # stamped copies the approval step made (T7.5)
        for (pid,) in c.execute(text("select id from projects where jurisdiction_id = any(:j)"), {"j": list(w_ids)}):
            storage.delete_prefix(f"stamped/{pid}/")
            storage.delete_prefix(f"reports/{pid}/")
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))      # published config versions (T2.1) are deleted only with this
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))    # the settings history (T2.7) likewise
        for j in w_ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            c.execute(text("select set_config('app.purge_decisions', 'on', true)"))
            c.execute(text("delete from finding_decisions where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from comment_revisions where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from comment_templates where jurisdiction_id = :j"), {"j": j})
            for t in ("jurisdiction_settings", "record_counters"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            for t in ("support_grants", "invitations", "memberships", "corrections", "findings", "facts", "links", "statements", "tables", "sections", "regions", "sheets", "documents",
                      "blocks", "pages", "llm_calls", "jobs", "files", "versions", "projects"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("config_versions", "permit_types"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})


def main():
    suffix = uuid.uuid4().hex[:6]
    world = None
    real_add = outbox.add

    def recording_add(session, kind, payload):
        row = real_add(session, kind, payload)
        captured.append((row.id, payload))
        return row

    outbox.add = recording_add
    try:
        world = build(suffix)
        every_route(world)
        append_only(world)
        isolation(world)
        read_api(world)
        correction_who(world)
        worker(world)
    finally:
        cleanup(world.id.values() if world else [])
    gone = scalar("select count(*) from jurisdictions where slug like 'act-%'") == 0
    left = scalar("select count(*) from users where email like '%@authkit.invalid'") + scalar("select count(*) from activity where jurisdiction_id not in (select id from jurisdictions)")
    check(gone and left == 0, "cleanup: the test counties, users, projects and activity rows are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
