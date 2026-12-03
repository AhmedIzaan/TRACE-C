"""One-click demo logins, writable (T10.8; app/auth.py `/auth/demo`, the guard `demo_guard` in app/main.py, app/demo_samples.py). No Gemini calls.

Run in the container (it uses the real database, Redis and the object store):

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test82_demo_login.py

Creates throwaway users `*@authkit.invalid` and one project; removes them and every row they made at the end.

1. Off: no buttons are listed and the login is refused.
2. On: only configured accounts that exist, are enabled, are not platform roots and have an `.invalid` address are listed, in the configured
   order, with the county the applicant opens, and can be used.
3. A demo session is a normal writable session: it makes a project. What would spoil the shared account or the county's members for the
   next visitor (every /auth route but login, logout and demo; /members; /support/grants) is refused with 403, and nothing else is.
4. A demo session uploads only the sample files: another PDF is kept as a blocked file (`not_a_sample`), a direct upload of another size is
   refused before it starts, and one of a sample's size with other bytes is blocked at completion; a sample is accepted. A password login
   of the same account uploads anything.
5. The mark cannot be removed from the cookie; logout ends the session.
"""
import hashlib
import json
import sys
import tempfile
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import auth, config, storage  # noqa: E402
from app.main import app, demo_refused  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def visitor():
    return TestClient(app, headers={"Origin": authkit.ORIGIN, "X-Jurisdiction": "demo"})


def unsafe_routes():
    """(method, path with its parameters filled in) of every route that can change something."""
    found = []
    flat = []
    for route in app.routes:      # this FastAPI keeps an included router whole (`original_router`, its prefix already on each path)
        flat += getattr(getattr(route, "original_router", None), "routes", None) or [route]
    for route in flat:
        if isinstance(route, APIRoute):
            path = route.path
            for name in route.param_convertors:
                path = path.replace("{%s}" % name, str(uuid.uuid4())).replace("{%s:path}" % name, "x")
            found += [(m, path) for m in route.methods & {"POST", "PUT", "PATCH", "DELETE"}]
    return found


def pdf(words):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), words)
    return doc.tobytes()


def blocked_codes(row):
    return [x["code"] for x in row["checks"] if x["level"] == "blocked"]


def main():
    kept = config.DEMO_LOGIN, config.DEMO_ACCOUNTS, config.DEMO_SAMPLES_DIR
    samples = Path(tempfile.mkdtemp())
    project = None
    try:
        with owner.connect() as c:
            demo = c.execute(text("select id from jurisdictions where slug = 'demo'")).scalar()
        lead = authkit.new_user(owner, "t82lead", "Test Lead")
        authkit.add_membership(owner, lead, demo, "review_lead")
        admin = authkit.new_user(owner, "t82admin", "Test Admin")
        authkit.add_membership(owner, admin, demo, "county_admin")
        root = authkit.new_user(owner, "t82root", "Test Root", root=True)
        gone = authkit.new_user(owner, "t82gone", "Test Gone")
        with owner.begin() as c:
            c.execute(text("update users set disabled_at = now() where id = :i"), {"i": gone.id})
        config.DEMO_ACCOUNTS = {"lead": lead.email, "root": root.email, "admin": admin.email, "gone": gone.email,
                                "nobody": "nobody@authkit.invalid", "real": "someone@example.com"}
        sample = pdf("A demo sample file")
        (samples / "sample.pdf").write_bytes(sample)
        (samples / "manifest.json").write_text(json.dumps({"samples": [{"file": "sample.pdf", "title": "Sample", "slot": "drawings", "project": "Test",
                                                                        "pages": 1, "size": len(sample), "sha256": hashlib.sha256(sample).hexdigest()}]}))
        config.DEMO_SAMPLES_DIR = samples

        print("1. demo logins off")
        config.DEMO_LOGIN = False
        c = visitor()
        check(c.get("/auth/demo").json()["accounts"] == [], "off: no buttons are listed")
        check(c.post("/auth/demo", json={"account": "lead"}).status_code == 404 and not c.cookies.get(auth.COOKIE), "off: the demo login is refused and sets no cookie")
        check(c.get("/demo/samples").json() == {"samples": []} and c.get("/demo/samples/sample.pdf").status_code == 404, "off: no sample files")

        print("2. demo logins on")
        config.DEMO_LOGIN = True
        listed = c.get("/auth/demo").json()
        check(listed == {"county": config.DEMO_COUNTY, "accounts": [{"key": "lead", "name": "Test Lead"}, {"key": "admin", "name": "Test Admin"}]},
              "on: only the usable accounts are listed, in order, with the applicant's county (no root, disabled, missing or real address)")
        for key in ("root", "gone", "nobody", "real", "unknown"):
            check(c.post("/auth/demo", json={"account": key}).status_code == 404, f"on: {key!r} cannot be used")
        reply = c.post("/auth/demo", json={"account": "lead"})
        token = c.cookies.get(auth.COOKIE)
        check(reply.status_code == 200 and reply.json()["demo"] is True and token.startswith(auth.DEMO), "the demo login logs in without a password, marked demo")
        check(c.get("/auth/me").json()["demo"] is True, "/auth/me says it is a demo session")
        check(c.get("/demo/samples").json()["samples"][0]["file"] == "sample.pdf" and c.get("/demo/samples/sample.pdf").content == sample,
              "on: the sample files are listed and downloadable")

        print("3. it changes things, except the shared account and the members")
        made = c.post("/projects", json={"name": "t82 demo project", "jurisdiction": "demo"})
        check(made.status_code == 201, "a demo session makes a project (writable)")
        project = made.json()["id"]
        routes = unsafe_routes()
        guarded = [(m, p) for m, p in routes if demo_refused(p)]
        let_through = [(m, p, r.status_code) for m, p in guarded for r in [c.request(m, p, json={})] if r.status_code != 403 or "shared" not in r.text]
        check(len(guarded) >= 10 and not let_through, f"all {len(guarded)} account and member routes refuse it ({let_through[:5]})")
        others = [(m, p) for m, p in routes if not demo_refused(p) and p not in ("/auth/logout", "/auth/login", "/auth/demo")]
        refused = [(m, p) for m, p in others for r in [c.request(m, p, json={})] if r.status_code == 403 and "shared" in r.text]
        check(len(others) > 50 and not refused, f"none of the other {len(others)} unsafe routes is refused by the guard ({refused[:5]})")
        check(c.get("/auth/me").status_code == 200, "the session is still there after the refusals")

        print("4. a demo session uploads only the sample files")
        r = c.post(f"/projects/{project}/files", data={"slot": "drawings"}, files={"file": ("other.pdf", pdf("Something else"), "application/pdf")})
        check(r.status_code == 201 and blocked_codes(r.json()) == ["not_a_sample"] and r.json()["status"] == "blocked", "another PDF is kept as a blocked file, not_a_sample")
        r = c.post(f"/projects/{project}/files", data={"slot": "drawings"}, files={"file": ("sample.pdf", sample, "application/pdf")})
        check(r.status_code == 201 and r.json()["status"] != "blocked" and not blocked_codes(r.json()), "the sample file is accepted")
        r = c.post(f"/projects/{project}/uploads", json={"slot": "other", "name": "big.pdf", "size": len(sample) + 1})
        check(r.status_code == 422 and "sample" in r.text, "a direct upload of another size is refused before it starts")
        r = c.post(f"/projects/{project}/uploads", json={"slot": "other", "name": "lookalike.pdf", "size": len(sample)})
        check(r.status_code == 201, "a direct upload of a sample's size may start")
        fid = r.json()["file"]["id"]
        with owner.connect() as conn:
            key = conn.execute(text("select object_key from files where id = :i"), {"i": fid}).scalar()
        storage.put(key, bytes(len(sample)))
        r = c.post(f"/files/{fid}/complete")
        check(r.status_code == 200 and r.json()["status"] == "blocked" and blocked_codes(r.json()) == ["not_a_sample"] and not storage.exists(key),
              "with other bytes it is blocked at completion and the bytes are removed")
        full = lead.client()
        check(full.get("/auth/me").json()["demo"] is False, "a password login of the same account is not a demo session")
        r = full.post(f"/projects/{project}/files", data={"slot": "other"}, files={"file": ("other.pdf", pdf("Anything"), "application/pdf")})
        check(r.status_code == 201 and "not_a_sample" not in blocked_codes(r.json()), "and uploads any PDF")
        check(full.put("/auth/me", json={"name": "Test Lead"}).status_code == 200, "and may change its own name")

        print("5. the mark stays; logout")
        bare = visitor()
        bare.cookies.set(auth.COOKIE, token[len(auth.DEMO):])
        check(bare.get("/auth/me").status_code == 401, "the token without its mark is no session")
        check(c.post("/auth/logout").status_code == 204 and c.get("/auth/me").status_code == 401, "logout ends the demo session")
    finally:
        config.DEMO_LOGIN, config.DEMO_ACCOUNTS, config.DEMO_SAMPLES_DIR = kept
        if project:
            with owner.begin() as conn:
                conn.execute(text("select set_config('app.purge_activity', 'on', true)"))
                conn.execute(text("delete from activity where project_id = :p"), {"p": project})
                conn.execute(text("delete from projects where id = :p"), {"p": project})
        authkit.remove_users(owner)
    with owner.connect() as c:
        left = c.execute(text("select count(*) from users where email like :p"), {"p": f"t82%@{authkit.DOMAIN}"}).scalar()
    check(left == 0, "cleanup: the test's users are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
