"""T3.4 checks: direct uploads to storage with signed URLs (`POST /projects/{id}/uploads`, `POST /files/{id}/complete`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test42_uploads.py

Needs the worker (it runs the intake job). One throwaway county with a published house type. The signed URL names the address browsers use
(S3_PUBLIC_ENDPOINT); from inside compose the test sends to `storage:8333` with that address as the Host header (the signature covers it).
1. Start: a ticket with a PUT URL; the file is `uploading`; the intake status is `checking` (no extraction yet).
2. Complete before the bytes or with too few: 409. Complete: `checking`, then the worker hashes it, checks it, files it under files/<sha256>
   and deletes incoming/<id>.
3. 120 MB: a 120 MB PDF goes up and is checked (the ticket's "done when").
4. Not a PDF: blocked by the worker; its bytes are deleted.
5. Rules: unknown slot 422, over the size limit 413, a single-file slot taken by an upload in progress 409, a wrong URL signature refused
   by storage, completing twice 409.
6. Remove: deleting an upload in progress deletes its bytes. An abandoned upload is purged by the scheduler task.
7. Applicants: the owner uploads to its draft; another user 404.
"""
import io
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import httpx  # noqa: E402
import pymupdf  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import config, storage  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def pdf(pages=2, padding_mb=0):
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page(width=1728, height=1152).insert_text((72, 72), f"S-{i + 1:02d} FOUNDATION PLAN", fontsize=24)
    if padding_mb:
        doc.embfile_add("padding.bin", os.urandom(int(padding_mb * 1_000_000)))     # incompressible bytes to reach a real-world size
    return doc.tobytes(garbage=0, deflate=False)


def send(ticket, data, tamper=False):
    """PUT the bytes to the signed URL as a browser would (to the address inside compose, with the signed Host)."""
    url = ticket["url"]
    parts = urlsplit(url)
    inside = urlunsplit(parts._replace(netloc=urlsplit(config.S3_ENDPOINT).netloc))
    if tamper:
        inside = inside.replace("X-Amz-Signature=", "X-Amz-Signature=0")
    return httpx.put(inside, content=data, headers={**ticket["headers"], "Host": parts.netloc}, timeout=600)


def wait_checked(client, file_id, seconds=180):
    end = time.time() + seconds
    while time.time() < end:
        status = scalar("select status from files where id = :f", f=file_id)
        if status not in ("checking", "uploading"):
            return status
        time.sleep(1)
    return "timeout"


class World:
    pass


def build():
    w = World()
    suffix = uuid.uuid4().hex[:6]
    w.slug, w.id = f"p42-{suffix}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, state, settings, adopted_codes) values (:i, 'Uploads County', :s, 'TX', '{}', '{}')"),
                  {"i": w.id, "s": w.slug})
    w.u = {n: authkit.new_user(owner, n) for n in ("admin", "alice", "bob")}
    authkit.add_membership(owner, w.u["admin"], w.id, "county_admin")
    w.admin = w.u["admin"].client(w.slug)
    assert w.admin.post("/permit-types", json={"template": "house"}).status_code == 201
    assert w.admin.post("/permit-types/house/publish").status_code == 200
    r = w.admin.post("/projects", json={"name": "p42", "jurisdiction": "x", "permit_type": "house"})
    assert r.status_code == 201, r.text
    w.pid = r.json()["id"]
    w.slots = {s["key"]: s for s in w.admin.get(f"/projects/{w.pid}/slots").json()}
    w.multi = next(k for k, s in w.slots.items() if s["multiple"])
    w.single = next((k for k, s in w.slots.items() if not s["multiple"]), None)
    return w


def start(client, pid, slot, data, name="set.pdf"):
    return client.post(f"/projects/{pid}/uploads", json={"slot": slot, "name": name, "size": len(data)})


def basic(w):
    print("start and complete")
    data = pdf()
    r = start(w.admin, w.pid, w.multi, data)
    t = r.json()
    check(r.status_code == 201 and t["file"]["status"] == "uploading" and t["url"].startswith(config.S3_PUBLIC_ENDPOINT) and "X-Amz-Signature" in t["url"],
          "start: a signed PUT URL for the browser's address; the file is uploading")
    fid = t["file"]["id"]
    intake = w.admin.get(f"/projects/{w.pid}/intake").json()
    check(intake["status"] == "checking" and not intake["can_extract"], "while uploading the intake is checking and cannot be extracted")
    check(w.admin.post(f"/files/{fid}/complete").status_code == 409, "complete before the bytes arrive: 409")
    check(send(t, data[: len(data) // 2]).status_code == 200 and w.admin.post(f"/files/{fid}/complete").status_code == 409, "complete with too few bytes: 409")
    check(send(t, data, tamper=True).status_code in (400, 403), "a tampered signature is refused by storage")
    check(send(t, data).status_code == 200, "PUT to the signed URL")
    r = w.admin.post(f"/files/{fid}/complete")
    check(r.status_code == 200 and r.json()["status"] == "checking", "complete: checking")
    check(w.admin.post(f"/files/{fid}/complete").status_code == 409, "completing twice: 409")
    status = wait_checked(w.admin, fid)
    sha = scalar("select sha256 from files where id = :f", f=fid)
    key = scalar("select object_key from files where id = :f", f=fid)
    check(status in ("ok", "warnings") and len(sha) == 64 and key == f"files/{sha}", f"the worker checked it ({status}) and filed it under its content")
    check(storage.size_of(storage.incoming_key(fid)) is None and storage.size_of(key) == len(data), "incoming/<id> deleted; the stored object is whole")
    check(scalar("select pages from files where id = :f", f=fid) == 2, "the page count is read")
    check(scalar("select count(*) from activity where target_id = :f and event in ('file.upload_started', 'file.uploaded')", f=fid) == 2,
          "activity: file.upload_started and file.uploaded")


def large(w):
    print("120 MB")
    data = pdf(pages=4, padding_mb=120)
    t = start(w.admin, w.pid, w.multi, data, "large-set.pdf").json()
    began = time.time()
    check(send(t, data).status_code == 200, f"PUT {len(data) / 1e6:.0f} MB in {time.time() - began:.1f} s")
    check(w.admin.post(f"/files/{t['file']['id']}/complete").status_code == 200, "complete")
    status = wait_checked(w.admin, t["file"]["id"], 300)
    check(status in ("ok", "warnings"), f"a {len(data) / 1e6:.0f} MB set is checked: {status}")


def not_pdf(w):
    print("not a PDF")
    data = b"this is not a pdf" * 100
    t = start(w.admin, w.pid, w.multi, data, "notes.docx").json()
    send(t, data)
    w.admin.post(f"/files/{t['file']['id']}/complete")
    status = wait_checked(w.admin, t["file"]["id"])
    found = [f for f in w.admin.get(f"/projects/{w.pid}/intake").json()["files"] if f["id"] == t["file"]["id"]][0]
    reasons = [c.get("code") or c.get("key") for c in found["checks"]]
    check(status == "blocked" and "not_pdf" in reasons, "blocked by the worker: not a PDF")
    check(storage.size_of(storage.incoming_key(t["file"]["id"])) is None, "its bytes are deleted")
    w.admin.delete(f"/files/{t['file']['id']}")


def rules(w):
    print("rules")
    check(w.admin.post(f"/projects/{w.pid}/uploads", json={"slot": "nope", "name": "a.pdf", "size": 10}).status_code == 422, "unknown slot: 422")
    too_big = config.MAX_UPLOAD_MB * 1_000_000 + 1
    check(w.admin.post(f"/projects/{w.pid}/uploads", json={"slot": w.multi, "name": "a.pdf", "size": too_big}).status_code == 413, "over the size limit: 413")
    if w.single:
        first = start(w.admin, w.pid, w.single, b"x" * 10)
        check(first.status_code == 201 and start(w.admin, w.pid, w.single, b"x" * 10).status_code == 409,
              "a single-file slot with an upload in progress takes no second one: 409")
        w.admin.delete(f"/files/{first.json()['file']['id']}")


def remove(w):
    print("remove and abandon")
    data = pdf(1)
    t = start(w.admin, w.pid, w.multi, data).json()
    send(t, data)
    check(w.admin.delete(f"/files/{t['file']['id']}").status_code == 204 and storage.size_of(storage.incoming_key(t["file"]["id"])) is None,
          "deleting an upload in progress deletes its bytes")
    t = start(w.admin, w.pid, w.multi, data).json()
    send(t, data)
    with owner.begin() as c:
        c.execute(text("update files set uploaded_at = now() - make_interval(hours => :h) where id = :f"), {"h": config.UPLOAD_ABANDON_HOURS + 1, "f": t["file"]["id"]})
    storage.purge_abandoned_uploads()
    check(scalar("select count(*) from files where id = :f", f=t["file"]["id"]) == 0 and storage.size_of(storage.incoming_key(t["file"]["id"])) is None,
          "an abandoned upload is purged with its bytes")


def applicants(w):
    print("applicants")
    alice = w.u["alice"].client(w.slug)
    draft = alice.post(f"/portal/{w.slug}/applications", json={"permit_type": "house"}).json()["id"]
    data = pdf(1)
    r = start(alice, draft, w.multi, data)
    check(r.status_code == 201, "the owner starts an upload on its draft")
    send(r.json(), data)
    check(alice.post(f"/files/{r.json()['file']['id']}/complete").status_code == 200, "and completes it")
    bob = w.u["bob"].client(w.slug)
    check(start(bob, draft, w.multi, data).status_code == 404 and bob.post(f"/files/{r.json()['file']['id']}/complete").status_code == 404,
          "another user: 404")
    check(wait_checked(alice, r.json()["file"]["id"]) in ("ok", "warnings"), "the draft's file is checked")


def cleanup(ids):
    keys = []
    with owner.begin() as c:
        for j in ids:
            keys += [r[0] for r in c.execute(text("select object_key from files where jurisdiction_id = :j and object_key is not null"), {"j": j})]
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        for j in ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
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
    cleanup([r[0] for r in owner.connect().execute(text("select id from jurisdictions where slug like 'p42-%'"))])
    w = build()
    try:
        basic(w)
        large(w)
        not_pdf(w)
        rules(w)
        remove(w)
        applicants(w)
    finally:
        cleanup([w.id])
    check(scalar("select count(*) from jurisdictions where slug like 'p42-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
