"""T3.6 checks: submitting an application (`POST /portal/{county}/applications/{id}/submit`) and the state machine. No Gemini calls:
the extraction job the submit queues is caught, not run; the worker's move to intake is run with an empty job body.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test43_submit.py

Needs the worker (file intake jobs). One throwaway county with a published house type.
1. Refused: problems in the answers or a required document missing (422 with both lists), no certification (422), a document
   still being checked or one that cannot be used (409), someone else's draft (404).
2. Submit: a record number in the county's format, the certification (statement, name, time, IP), version 1 frozen, the
   extraction job queued, state draft → submitted → processing, activity logged. County staff now see it.
3. After: a second submit, autosave, delete and new uploads are refused (409).
4. The worker moves it to intake when extraction finishes. A move the table does not allow is refused.
5. Two drafts submitted at the same moment get different numbers.
"""
import sys
import threading
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
import formfill  # noqa: E402
from app import config, jobs, states, storage  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
queued = []
_enqueue = jobs.enqueue


def catch(job):
    """Extraction jobs are caught (no Gemini); file checks go to the worker as usual."""
    if job.kind == "extraction":
        queued.append(job.id)
    else:
        _enqueue(job)


jobs.enqueue = catch


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def pdf():
    doc = pymupdf.open()
    doc.new_page(width=1728, height=1152).insert_text((72, 72), "S-01 FOUNDATION PLAN", fontsize=24)
    return doc.tobytes()


class World:
    pass


def build():
    w = World()
    w.slug, w.id = f"p43-{uuid.uuid4().hex[:6]}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, state, settings, adopted_codes) values (:i, 'Submit County', :s, 'TX', '{}', '{}')"),
                  {"i": w.id, "s": w.slug})
    w.u = {n: authkit.new_user(owner, n) for n in ("admin", "alice", "bob")}
    authkit.add_membership(owner, w.u["admin"], w.id, "county_admin")
    w.admin = w.u["admin"].client(w.slug)
    assert w.admin.post("/permit-types", json={"template": "house"}).status_code == 201
    assert w.admin.post("/permit-types/house/publish").status_code == 200
    w.alice, w.bob = w.u["alice"].client(w.slug), w.u["bob"].client(w.slug)
    return w


def draft(w, fill=True):
    body = w.alice.post(f"/portal/{w.slug}/applications", json={"permit_type": "house"}).json()
    if fill:          # the slots that are required can depend on the answers: use the list that comes back
        body = w.alice.patch(f"/portal/{w.slug}/applications/{body['id']}", json={"answers": formfill.answers(body["form"])}).json()
        assert body["errors"] == []
    return body


def upload(w, pid, slot, data):
    t = w.alice.post(f"/projects/{pid}/uploads", json={"slot": slot, "name": "set.pdf", "size": len(data)}, headers={"X-Jurisdiction": w.slug}).json()
    storage.put(storage.incoming_key(t["file"]["id"]), data)
    assert w.alice.post(f"/files/{t['file']['id']}/complete").status_code == 200
    return t["file"]["id"]


def wait(fid):
    for _ in range(120):
        status = scalar("select status from files where id = :f", f=fid)
        if status not in ("checking", "uploading"):
            return status
        time.sleep(1)


def required(app):
    return [s["key"] for s in app["slots"] if s["required"]]


def documents(w, app):
    for slot in required(app):
        wait(upload(w, app["id"], slot, pdf()))


def submit(client, w, pid, **body):
    return client.post(f"/portal/{w.slug}/applications/{pid}/submit", json={"certify": True, "name": "Alice Applicant", **body})


def refused(w):
    print("refused")
    empty = draft(w, fill=False)
    r = submit(w.alice, w, empty["id"])
    check(r.status_code == 422 and r.json()["detail"]["errors"] and r.json()["detail"]["missing"] == required(empty),
          "answers with problems and missing documents: 422 listing both")
    app = draft(w)
    r = submit(w.alice, w, app["id"])
    check(r.status_code == 422 and not r.json()["detail"]["errors"] and r.json()["detail"]["missing"], "answers complete, documents missing: 422")
    documents(w, app)
    check(submit(w.alice, w, app["id"], certify=False).status_code == 422, "without the certification ticked: 422")
    check(submit(w.alice, w, app["id"], name="   ").status_code == 422, "without a typed name: 422")
    check(submit(w.bob, w, app["id"]).status_code == 404, "someone else's draft: 404")
    slot = required(app)[0]
    t = w.alice.post(f"/projects/{app['id']}/uploads", json={"slot": "other" if "other" in [s["key"] for s in app["slots"]] else slot,
                                                              "name": "late.pdf", "size": 10}, headers={"X-Jurisdiction": w.slug}).json()
    check(submit(w.alice, w, app["id"]).status_code == 409, "a document still uploading: 409")
    w.alice.delete(f"/files/{t['file']['id']}", headers={"X-Jurisdiction": w.slug})
    bad = upload(w, app["id"], "other" if "other" in [s["key"] for s in app["slots"]] else slot, b"not a pdf at all" * 10)
    check(wait(bad) == "blocked" and submit(w.alice, w, app["id"]).status_code == 409, "a document that cannot be used: 409")
    w.alice.delete(f"/files/{bad}", headers={"X-Jurisdiction": w.slug})
    check(scalar("select state from projects where id = :p", p=app["id"]) == "draft" and not queued, "nothing changed and nothing was queued")
    return app


def submitted(w, app):
    print("submit")
    pid = app["id"]
    check(w.admin.get(f"/projects/{pid}").status_code == 404, "before: county staff do not see the draft")
    r = submit(w.alice, w, pid, name="  Alice Applicant ")
    body = r.json()
    check(r.status_code == 200 and body["state"] == "processing" and body["record_number"] and body["submitted_at"],
          f"submitted: {body.get('record_number')}, processing")
    cert = scalar("select certification from projects where id = :p", p=pid)
    check(cert["name"] == "Alice Applicant" and cert["ip"] == "testclient" and cert["statement"] == body["statement"] and cert["at"]
          and cert["email"] == w.u["alice"].email, "certification stored: statement, typed name, email, time, IP")
    check(scalar("select status from versions where project_id = :p and number = 1", p=pid) == "frozen", "version 1 is frozen")
    check(len(queued) == 1 and scalar("select kind from jobs where id = :j", j=queued[0]) == "extraction", "extraction is queued")
    moves = [r[0] for r in owner.connect().execute(text(
        "select payload->>'to' from activity where project_id = :p and event = 'application.state_changed' order by created_at, id"), {"p": pid})]
    check(sorted(moves) == ["processing", "submitted"], "activity: draft → submitted → processing")
    check(scalar("select payload->>'record_number' from activity where project_id = :p and event = 'application.submitted'", p=pid) == body["record_number"],
          "activity: application.submitted with the record number")
    check(w.admin.get(f"/projects/{pid}").status_code == 200, "county staff now see it")
    return pid


def after(w, pid):
    print("after")
    check(submit(w.alice, w, pid).status_code == 409, "a second submit: 409")
    check(w.alice.patch(f"/portal/{w.slug}/applications/{pid}", json={"answers": {"name": "x"}}).status_code == 409, "autosave: 409")
    check(w.alice.delete(f"/portal/{w.slug}/applications/{pid}").status_code == 409, "delete: 409")
    r = w.alice.post(f"/projects/{pid}/uploads", json={"slot": "other", "name": "a.pdf", "size": 10}, headers={"X-Jurisdiction": w.slug})
    check(r.status_code in (403, 409), f"a new upload to the frozen version: {r.status_code}")
    check(w.alice.get(f"/portal/{w.slug}/applications/{pid}").json()["state"] == "processing", "the applicant still reads it")
    app = w.alice.get(f"/portal/{w.slug}/applications/{pid}").json()
    check(app["turn"] == "county" and [v["number"] for v in app["versions"]] == [1] and app["versions"][0]["status"] == "frozen"
          and len(app["versions"][0]["files"]) == len(app["files"]) > 0, "T3.7: turn is the county's; versions list v1 with its files")
    mine = [a for a in w.alice.get("/portal/applications").json() if a["id"] == pid]
    check(mine and mine[0]["turn"] == "county", "T3.7: the list carries whose turn")
    h = w.alice.get(f"/portal/{w.slug}/applications/{pid}/activity").json()
    events = [e["event"] for e in h]
    check("application.draft_created" in events and "application.submitted" in events and "file.uploaded" in events, "T3.7: history has create, upload, submit")
    check(not any(e["detail"].get("to") in ("submitted", "processing") for e in h), "T3.7: the submitted and processing moves are folded into the submit line")
    check("ip" not in str(h) and "sha256" not in str(h), "T3.7: no IP or hashes in the applicant's history")
    check(w.bob.get(f"/portal/{w.slug}/applications/{pid}/activity").status_code == 404, "T3.7: someone else's history: 404")


def worker(w, pid):
    print("worker")
    jobs._run(queued[0], w.id, lambda session, job: None)
    check(scalar("select state from projects where id = :p", p=pid) == "intake", "extraction finished: intake")
    check(scalar("select count(*) from activity where project_id = :p and event = 'application.state_changed' and actor_kind = 'system' and payload->>'to' = 'intake'", p=pid) == 1,
          "the move is logged as the system's")
    check(not states.can_move("draft", "approved") and states.can_move("intake", "in_review"), "the table allows only listed moves")
    try:
        class P:
            state, id = "approved", pid
        states.move(None, None, P(), "draft")
        ok = False
    except HTTPException as e:
        ok = e.status_code == 409
    check(ok, "a move the table does not allow: 409")


def together(w):
    print("two at once")
    apps = [draft(w) for _ in range(2)]
    for a in apps:
        documents(w, a)
    out = [None, None]

    def go(i):
        out[i] = submit(w.u["alice"].client(w.slug), w, apps[i]["id"]).json().get("record_number")

    threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check(all(out) and out[0] != out[1], f"different numbers: {out}")


def cleanup(ids):
    keys = []
    with owner.begin() as c:
        for j in ids:
            keys += [r[0] for r in c.execute(text("select object_key from files where jurisdiction_id = :j and object_key is not null"), {"j": j})]
            for (pid,) in c.execute(text("select id from projects where jurisdiction_id = :j"), {"j": j}):       # reports and stamped copies the app made (T7.1, T7.5)
                storage.delete_prefix(f"reports/{pid}/")
                storage.delete_prefix(f"stamped/{pid}/")
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        for j in ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            c.execute(text("select set_config('app.purge_decisions', 'on', true)"))
            c.execute(text("delete from finding_decisions where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from comment_revisions where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from comment_templates where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from outbox where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from memberships where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters", "jurisdiction_settings"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
        c.execute(text("select set_config('app.purge_platform_events', 'on', true)"))
        c.execute(text("delete from platform_events where target = any(:t)"), {"t": [f"jurisdiction:{j}" for j in ids]})
    for key in keys:
        if not scalar("select count(*) from files where object_key = :k", k=key):
            storage.delete(key)
            if key.startswith("files/"):
                storage.delete_prefix(f"previews/{key[6:]}/")


def main():
    cleanup([r[0] for r in owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = build()
    try:
        app = refused(w)
        pid = submitted(w, app)
        after(w, pid)
        worker(w, pid)
        together(w)
    finally:
        cleanup([w.id])
    check(scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
