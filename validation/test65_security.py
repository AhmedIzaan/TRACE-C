"""T10.6 checks: security headers and the limit on changes per minute (`app/security.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test65_security.py

1. Every answer carries the headers (nosniff, no referrer, no framing, nothing granted); JSON, PDF and ZIP answers a Content-Security-Policy of default-src 'none'; the interactive docs
   do not (they need scripts); HSTS when cookies are Secure; a logged-in read is not cached (no-store) while a route's own cache setting stays.
2. Changes per minute: over the limit one session gets 429 with Retry-After; another session and reads are not affected; 0 turns it off; if Redis cannot be reached nothing is blocked.
3. CSRF is still enforced (a cross-origin write 403) and the session cookie is HttpOnly, SameSite=Lax.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import auth, config  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    saved_limit, saved_redis, saved_secure = config.WRITES_PER_MINUTE, auth.redis, config.COOKIE_SECURE
    try:
        admin, alice, bob = w.admin, w.alice, w.bob

        print("headers")
        r = admin.get("/projects")
        need = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-site"}
        check(all(r.headers.get(k) == v for k, v in need.items()) and "camera=()" in r.headers["permissions-policy"], "a JSON answer carries the headers")
        check(r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'", "and a Content-Security-Policy that allows nothing")
        check(r.headers["cache-control"] == "no-store", "a logged-in read is not cached")
        d = admin.get("/docs")
        check(d.status_code == 200 and "content-security-policy" not in d.headers and d.headers["x-content-type-options"] == "nosniff", "the interactive docs have the other headers but no CSP (they need scripts)")
        h = admin.get("/health")
        check(h.status_code == 200 and h.headers["x-frame-options"] == "DENY", "even /health")
        check("strict-transport-security" in r.headers if config.COOKIE_SECURE else "strict-transport-security" not in r.headers, f"HSTS follows the Secure-cookie setting ({config.COOKIE_SECURE})")
        pid = admin.post("/projects", json={"name": "Sec house", "jurisdiction": "x"}).json()["id"]
        check(admin.get(f"/projects/{pid}/export.zip").headers["cache-control"] == "private, no-store", "a route's own Cache-Control is kept")
        e = admin.post("/projects", json={"name": "x" * 400, "jurisdiction": "x"})
        check(e.status_code == 422, "a name longer than its column: 422, not a database error")
        check(e.headers.get("x-content-type-options") == "nosniff", "an error answer carries them too")

        print("changes per minute")
        config.WRITES_PER_MINUTE = 5
        for key in auth.redis().scan_iter("writes:*"):
            auth.redis().delete(key)
        codes = [alice.post(f"/portal/{w.slug}/applications", json={"permit_type": "nope"}).status_code for _ in range(8)]
        check(codes[:5] == [404] * 5 and codes[5:] == [429] * 3, f"five changes pass, then 429 ({codes})")
        r = alice.post(f"/portal/{w.slug}/applications", json={"permit_type": "nope"})
        check(r.status_code == 429 and r.headers["retry-after"] == "60" and "Too many" in r.json()["detail"], "429 says how long to wait")
        check(bob.post(f"/portal/{w.slug}/applications", json={"permit_type": "nope"}).status_code == 404, "another session is not affected")
        check(alice.get("/portal/applications").status_code == 200, "reads are not limited")
        config.WRITES_PER_MINUTE = 0
        check(all(alice.post(f"/portal/{w.slug}/applications", json={"permit_type": "nope"}).status_code == 404 for _ in range(3)), "0 turns the limit off")
        config.WRITES_PER_MINUTE = 1
        for key in auth.redis().scan_iter("writes:*"):
            auth.redis().delete(key)

        class Broken:
            def pipeline(self):
                raise ConnectionError("redis is down")
        auth.redis = lambda: Broken()
        check(all(admin.post("/projects", json={"name": f"Open {i}", "jurisdiction": "x"}).status_code == 201 for i in range(3)), "if Redis cannot be reached nothing is blocked (fail open)")
        auth.redis = saved_redis
        config.WRITES_PER_MINUTE = saved_limit

        print("CSRF and cookies")
        check(admin.post("/projects", json={"name": "From elsewhere", "jurisdiction": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403, "a write from another site is refused")
        login = authkit.new_user(t.owner, "cookie")
        from fastapi.testclient import TestClient
        from app.main import app as fastapi_app
        c = TestClient(fastapi_app, base_url="http://localhost")
        r = c.post("/auth/login", json={"email": login.email, "password": authkit.PASSWORD}, headers={"Origin": config.CORS_ORIGINS[0]})
        cookie = r.headers.get("set-cookie", "")
        check("HttpOnly" in cookie and "SameSite=lax" in cookie.replace("Lax", "lax") and r.status_code == 200, f"the session cookie is HttpOnly and SameSite=Lax ({cookie[:60]}...)")
    finally:
        config.WRITES_PER_MINUTE, auth.redis, config.COOKIE_SECURE = saved_limit, saved_redis, saved_secure
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
