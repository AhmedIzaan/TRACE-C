"""One-click demo logins (app/auth.py `/auth/demo`, the guard `view_only_guard` in app/main.py). No Gemini calls.

Run in the container (it uses the real database and Redis):

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test81_demo_login.py

Creates throwaway users `*@authkit.invalid`; removes them and every row they made at the end.

1. Off: no buttons are listed and the login is refused.
2. On: only configured accounts that exist, are enabled, are not platform roots and have an `.invalid` address are listed and can be used.
3. A demo session reads what its account reads, says it is view only, and EVERY unsafe route of the API refuses it, except leaving and
   logging in again.
4. The mark cannot be removed from the cookie; a password login of the same account is not view only; logout ends the session.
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

import authkit  # noqa: E402
from app import auth, config  # noqa: E402
from app.main import VIEW_ONLY_MAY, app  # noqa: E402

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
    for route in app.routes:
        if isinstance(route, APIRoute):
            path = route.path
            for name in route.param_convertors:
                path = path.replace("{%s}" % name, str(uuid.uuid4())).replace("{%s:path}" % name, "x")
            found += [(m, path) for m in route.methods & {"POST", "PUT", "PATCH", "DELETE"}]
    return found


def main():
    kept = config.DEMO_LOGIN, config.DEMO_ACCOUNTS
    try:
        with owner.connect() as c:
            demo = c.execute(text("select id from jurisdictions where slug = 'demo'")).scalar()
        lead = authkit.new_user(owner, "t81lead", "Test Lead")
        authkit.add_membership(owner, lead, demo, "review_lead")
        root = authkit.new_user(owner, "t81root", "Test Root", root=True)
        gone = authkit.new_user(owner, "t81gone", "Test Gone")
        with owner.begin() as c:
            c.execute(text("update users set disabled_at = now() where id = :i"), {"i": gone.id})
        config.DEMO_ACCOUNTS = {"lead": lead.email, "root": root.email, "gone": gone.email, "nobody": "nobody@authkit.invalid", "real": "someone@example.com"}

        print("1. demo logins off")
        config.DEMO_LOGIN = False
        c = visitor()
        check(c.get("/auth/demo").json() == {"accounts": []}, "off: no buttons are listed")
        check(c.post("/auth/demo", json={"account": "lead"}).status_code == 404 and not c.cookies.get(auth.COOKIE), "off: the demo login is refused and sets no cookie")

        print("2. demo logins on")
        config.DEMO_LOGIN = True
        listed = c.get("/auth/demo").json()["accounts"]
        check(listed == [{"key": "lead", "name": "Test Lead"}], "on: only the usable account is listed (no root, disabled, missing or real address)")
        for key in ("root", "gone", "nobody", "real", "unknown"):
            reply = c.post("/auth/demo", json={"account": key})
            check(reply.status_code == 404, f"on: {key!r} cannot be used")
        reply = c.post("/auth/demo", json={"account": "lead"})
        token = c.cookies.get(auth.COOKIE)
        check(reply.status_code == 200 and reply.json()["view_only"] is True and token.startswith(auth.VIEW_ONLY), "the demo login logs in without a password, view only")

        print("3. it reads, and changes nothing")
        check(c.get("/auth/me").json()["view_only"] is True, "/auth/me says the session is view only")
        check(c.get("/projects").status_code == 200 and c.get("/me/counties").status_code == 200, "it reads the county's projects")
        routes = [(m, p) for m, p in unsafe_routes() if p not in VIEW_ONLY_MAY]
        let_through = [(m, p, r.status_code) for m, p in routes for r in [c.request(m, p, json={})] if r.status_code != 403 or "view-only" not in r.text]
        check(len(routes) > 50 and not let_through, f"all {len(routes)} other unsafe routes refuse it ({let_through[:5]})")
        check(c.get("/auth/me").status_code == 200, "the session is still there after the refusals")

        print("4. the mark stays; a password login is not marked")
        bare = visitor()
        bare.cookies.set(auth.COOKIE, token[len(auth.VIEW_ONLY):])
        check(bare.get("/auth/me").status_code == 401, "the token without its mark is no session")
        full = lead.client()
        check(full.get("/auth/me").json()["view_only"] is False, "a password login of the same account is not view only")
        check(full.put("/auth/me", json={"name": "Test Lead"}).status_code == 200, "and may change its own name")
        check(c.post("/auth/logout").status_code == 204 and c.get("/auth/me").status_code == 401, "logout ends the demo session")
    finally:
        config.DEMO_LOGIN, config.DEMO_ACCOUNTS = kept
        authkit.remove_users(owner)
    with owner.connect() as c:
        left = c.execute(text("select count(*) from users where email like :p"), {"p": f"t81%@{authkit.DOMAIN}"}).scalar()
    check(left == 0, "cleanup: the test's users are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
