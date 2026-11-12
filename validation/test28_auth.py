"""T1.2 checks: accounts, passwords, sessions, password reset, login limits, CSRF. No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test28_auth.py

Runs inside the api container (database as fyp_app, owner `fyp` for set-up/clean-up and for ageing rows; Redis for the
login limiter). Test accounts are `*@t28.invalid`; they, their sessions, tokens, outbox rows, mail files and limiter keys are
removed at the end (also when a check fails).
1. Catalog + units: the three tables are platform tables (no row security, app role can use them); password rules, argon2id.
2. The real app through TestClient: signup, verify, login/logout/me, wrong password and unknown email look the same, session
   idle/absolute expiry and a disabled user, forgot/reset/change (tokens hashed, expire, single use, other sessions end),
   login rate limit (5 per email, 20 per IP), signup / forgot-password hourly limit (5 per email, 20 per IP; same 202,
   nothing sent), CSRF origin check, CORS with credentials, project endpoints need a login.
3. Live (skip with --no-live): the running API on :8002 (http://host.docker.internal:8002 from the container, `T28_API` to
   change) and the real worker: signup and forgot-password write real mail files in cache/mail; the links work; a sent
   mail's token is removed from the outbox row.
"""
import hashlib
import re
import sys
import time
import os
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402
from email import message_from_bytes, policy as email_policy  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import auth, config, mailer, outbox  # noqa: E402
from app.main import app  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
DOMAIN = "@t28.invalid"
ALLOWED = config.CORS_ORIGINS[0]
EVIL = "http://evil.example"
GOOD = "correct horse battery staple"
GOOD2 = "another long passphrase 42"
checks = []
captured = []        # (outbox id, payload) of every mail queued by the app during the TestClient part
live_ids = set()


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.begin() as c:
        result = c.execute(text(sql), params)
        return result.scalar() if result.returns_rows else None


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


_n = [0]


def email():
    _n[0] += 1
    return f"u{os.getpid()}x{_n[0]}{DOMAIN}"


def link_token(payload):
    return re.search(r"token=([\w-]+)", payload["context"]["link"]).group(1)


def last_mail(to, template):
    found = [p for _, p in captured if p["to"] == to and p["template"] == template]
    return found[-1] if found else None


def reset_limits():
    r = auth.redis()
    for pattern in ("login_fail:*", "mail_rate:*"):
        for key in r.scan_iter(pattern):
            r.delete(key)


def signup(client, address, password=GOOD, name="Test User"):
    return client.post("/auth/signup", json={"email": address, "name": name, "password": password})


def login(client, address, password=GOOD, **kw):
    kw.setdefault("headers", {"Origin": ALLOWED})       # like the frontend; pass headers={} for a script with no Origin
    return client.post("/auth/login", json={"email": address, "password": password}, **kw)


def new_user(verify=False):
    """A user created through the API (so the hash and mail are real). Returns (address, id)."""
    address = email()
    c = TestClient(app)
    reset_limits()       # many accounts come from the one test address; the hourly signup limit has its own check
    assert signup(c, address).status_code == 202
    if verify:
        assert c.post("/auth/verify", json={"token": link_token(last_mail(address, "verify_email"))}).status_code == 200
    return address, scalar("select id from users where email = :e", e=address)


def catalog():
    print("catalog and units")
    for t in ("users", "sessions", "auth_tokens"):
        check(scalar("select count(*) from pg_tables where schemaname='public' and tablename=:t", t=t) == 1, f"table {t} exists")
        check(scalar("select relrowsecurity or relforcerowsecurity from pg_class where oid = ('public.' || :t)::regclass", t=t) is False,
              f"{t} is a platform table: no row-level security")
        check(scalar("select count(*) from information_schema.columns where table_name=:t and column_name='jurisdiction_id'", t=t) == 0,
              f"{t} has no jurisdiction_id")
        # users: INSERT and UPDATE are per column since T1.4 (everything but is_platform_root; test32 checks that column)
        check(all(scalar(f"select has_table_privilege('fyp_app', '{t}', '{p}')") for p in ("SELECT", "DELETE"))
              and all(scalar(f"select has_table_privilege('fyp_app', '{t}', '{p}') or has_any_column_privilege('fyp_app', '{t}', '{p}')") for p in ("INSERT", "UPDATE")),
              f"fyp_app can select, insert, update and delete {t}")
    check(scalar("select count(*) from pg_constraint where conname in ('ck_users_email_lower', 'ck_auth_tokens_purpose')") == 2,
          "constraints: lower-case email, token purpose reset/verify")
    for bad, why in (("short1", "too short"), ("password1234", "common word + digits"), ("Password123456!", "common word + digits and symbol"),
                     ("qwertyuiop", "short common"), ("iloveyou2024!!", "common + suffix"), ("aaaaaabbbbbb", "two characters only"),
                     ("x" * 129, "too long"), ("1234567890123", "common sequence")):
        check(auth.password_problem(bad) is not None, f"password refused: {bad[:16]!r} ({why})")
    check(auth.password_problem("same@example.com") is None and auth.password_problem("same@example.com", "same@example.com") is not None,
          "password equal to the email is refused")
    check(auth.password_problem(GOOD) is None and auth.password_problem(GOOD2) is None, "a long passphrase is accepted")
    h = auth.hash_password(GOOD)
    check(h.startswith("$argon2id$") and auth.password_ok(h, GOOD) and not auth.password_ok(h, GOOD + "x") and not auth.password_ok("garbage", GOOD),
          "hash is argon2id; right password verifies, wrong or garbage hash does not")
    for name, ctx in (("password_reset", {"minutes": 60}), ("verify_email", {"hours": 48}), ("account_exists", {})):
        subject, body, html = mailer.render(name, {"name": "Ada", "link": "http://x/y?token=T", **ctx})
        check(subject and "http://x/y?token=T" in body and html and "http://x/y?token=T" in html, f"template {name}: subject, link in text and html")


def signup_and_verify():
    print("signup and verify")
    c = TestClient(app)
    a = email()
    r = signup(c, a, name="  Ada  ")
    check(r.status_code == 202 and r.json() == {"ok": True}, "signup: 202")
    row = scalar("select count(*) from users where email = :e and name = 'Ada' and email_verified_at is null and disabled_at is null", e=a)
    check(row == 1, "signup: user stored (name trimmed, not verified)")
    pw = scalar("select password_hash from users where email = :e", e=a)
    check(pw.startswith("$argon2id$") and GOOD not in pw, "signup: password stored as an argon2id hash only")
    check("set-cookie" not in r.headers, "signup: no session is started (the new user logs in)")
    mail = last_mail(a, "verify_email")
    check(mail is not None and mail["context"]["link"].startswith(f"{config.APP_URL}/verify-email?token=") and mail.get("secret") is True,
          "signup: a verify_email mail is queued with the link to APP_URL, marked secret")
    token = link_token(mail)
    stored = scalar("select token_hash from auth_tokens where user_id = (select id from users where email = :e) and purpose = 'verify'", e=a)
    check(stored == sha(token) and scalar("select count(*) from auth_tokens where token_hash = :t", t=token) == 0, "verify token: only its sha256 is stored")
    ttl = scalar("select extract(epoch from expires_at - created_at)/3600 from auth_tokens where token_hash = :t", t=stored)
    check(abs(float(ttl) - 48) < 0.01, "verify token expires in 48 h")
    check(scalar("select count(*) from outbox where payload->>'to' = :e", e=a) == 1, "signup: exactly one outbox row")

    # same answer for an existing email; that person gets an account_exists mail instead
    users_before = scalar("select count(*) from users")
    r2 = signup(c, a, password=GOOD2, name="Mallory")
    check(r2.status_code == 202 and r2.json() == r.json(), "signup with an existing email: the same 202 answer")
    check(scalar("select count(*) from users") == users_before and scalar("select name from users where email = :e", e=a) == "Ada"
          and scalar("select password_hash from users where email = :e", e=a) == pw, "existing email: nothing changed")
    check(last_mail(a, "account_exists") is not None and last_mail(a, "account_exists")["context"]["link"] == f"{config.APP_URL}/login",
          "existing email: an account_exists mail is queued")
    # bad input
    check(signup(c, email(), password="short").status_code == 422, "signup: short password is 422")
    check(signup(c, email(), password="password123456").status_code == 422, "signup: common password is 422")
    check(signup(c, "not-an-email").status_code == 422 and signup(c, email(), name="  ").status_code == 422, "signup: bad email or empty name is 422")
    check(c.post("/auth/signup", json={"email": "x"}).status_code == 422, "signup: missing fields is 422")
    check(signup(c, a.upper(), password=GOOD2).status_code == 202 and scalar("select count(*) from users where email = :e", e=a) == 1,
          "signup: email is case-insensitive (same account)")

    # verify
    check(c.post("/auth/verify", json={"token": "nonsense"}).status_code == 400, "verify: unknown token is 400")
    check(c.post("/auth/verify", json={"token": token}).status_code == 200, "verify: the token works")
    check(scalar("select email_verified_at is not null from users where email = :e", e=a), "verify: email_verified_at is set")
    check(c.post("/auth/verify", json={"token": token}).status_code == 400, "verify: a used token is 400")
    b = email()
    signup(c, b)
    tb = link_token(last_mail(b, "verify_email"))
    scalar("update auth_tokens set expires_at = now() - interval '1 minute' where token_hash = :t", t=sha(tb))
    check(c.post("/auth/verify", json={"token": tb}).status_code == 400, "verify: an expired token is 400")
    check(scalar("select email_verified_at is null from users where email = :e", e=b), "verify: expired token leaves the user unverified")
    d = email()
    signup(c, d)
    forgot = TestClient(app).post("/auth/password/forgot", json={"email": d})
    check(forgot.status_code == 202, "forgot for an unverified user: 202")
    check(c.post("/auth/verify", json={"token": link_token(last_mail(d, "password_reset"))}).status_code == 400,
          "verify: a reset token cannot verify an email (purpose is checked)")


def login_flow():
    print("login, logout, sessions")
    reset_limits()
    a, uid = new_user()
    c = TestClient(app)
    check(c.get("/auth/me").status_code == 401, "me without a cookie: 401")
    wrong = login(c, a, "wrong password here")
    unknown = login(c, email(), GOOD)
    check(wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json(), "wrong password and unknown email: the same 401 and body")
    check(login(c, "garbage", GOOD).status_code == 401, "an invalid email address: 401 too")
    r = login(c, a)
    cookie = r.cookies.get("session")
    flags = r.headers["set-cookie"].lower()
    check(r.status_code == 200 and r.json()["email"] == a and r.json()["email_verified"] is False and "password" not in r.text, "login: 200 with the user (no hash)")
    check("httponly" in flags and "samesite=lax" in flags and "path=/" in flags and "max-age=604800" in flags, "cookie: HttpOnly, SameSite=Lax, Path=/, 7 days")
    check(("secure" in flags) == config.COOKIE_SECURE, f"cookie: Secure follows COOKIE_SECURE (now {config.COOKIE_SECURE})")
    original = config.COOKIE_SECURE
    config.COOKIE_SECURE = True
    try:
        check("secure" in login(TestClient(app), a).headers["set-cookie"].lower(), "cookie: Secure flag is set when COOKIE_SECURE is on")
    finally:
        config.COOKIE_SECURE = original
    check(len(cookie) >= 43, "cookie: a long random token")
    check(scalar("select count(*) from sessions where id = :i and user_id = :u", i=sha(cookie), u=uid) == 1
          and scalar("select count(*) from sessions where id = :i", i=cookie) == 0, "session: only the sha256 of the cookie is stored")
    check(scalar("select ip from sessions where id = :i", i=sha(cookie)) == "testclient", "session: ip recorded")
    check(c.get("/auth/me").json()["id"] == uid, "me: 200 with the cookie")
    life = scalar("select extract(epoch from expires_at - created_at)/86400 from sessions where id = :i", i=sha(cookie))
    check(abs(float(life) - 7) < 0.01, "session: absolute lifetime 7 days")
    fake = TestClient(app)
    fake.cookies.set("session", "x" * 43)
    check(fake.get("/auth/me").status_code == 401, "a made-up cookie: 401")
    # a second login gives a different token; logging in with the first cookie present replaces it
    r2 = login(c, a, headers={"Origin": ALLOWED})
    check(r2.cookies.get("session") != cookie and scalar("select count(*) from sessions where id = :i", i=sha(cookie)) == 0,
          "login again: a new token, the presented old session is removed")
    # logout
    cookie2 = r2.cookies.get("session")
    out = c.post("/auth/logout", headers={"Origin": ALLOWED})
    check(out.status_code == 204 and "session=" in out.headers["set-cookie"] and "max-age=0" in out.headers["set-cookie"].lower(), "logout: 204 and the cookie is cleared")
    check(scalar("select count(*) from sessions where id = :i", i=sha(cookie2)) == 0, "logout: the session row is gone")
    check(TestClient(app).post("/auth/logout").status_code == 204, "logout without a session: 204")
    stale = TestClient(app)
    stale.cookies.set("session", cookie2)
    check(stale.get("/auth/me").status_code == 401, "the old cookie no longer works after logout")

    # idle and absolute timeouts
    for what, sql, expect in (
            ("idle 11 h: still valid", "update sessions set last_seen_at = now() - interval '11 hours' where id = :i", 200),
            ("idle 13 h: expired", "update sessions set last_seen_at = now() - interval '13 hours' where id = :i", 401),
    ):
        c = TestClient(app)
        login(c, a)
        sid = sha(c.cookies.get("session"))
        scalar(sql, i=sid)
        check(c.get("/auth/me").status_code == expect, f"session {what}")
        if expect == 401:
            check(scalar("select count(*) from sessions where id = :i", i=sid) == 0, "an expired session row is deleted when used")
        else:
            check(scalar("select last_seen_at > now() - interval '1 minute' from sessions where id = :i", i=sid), "an active session slides last_seen_at")
    c = TestClient(app)
    login(c, a)
    sid = sha(c.cookies.get("session"))
    scalar("update sessions set last_seen_at = now(), expires_at = now() - interval '1 second' where id = :i", i=sid)
    check(c.get("/auth/me").status_code == 401, "session past its absolute 7 days: expired even if active")
    # disabled user
    c = TestClient(app)
    login(c, a)
    scalar("update users set disabled_at = now() where id = :u", u=uid)
    check(c.get("/auth/me").status_code == 401, "a disabled user's session stops working")
    check(login(TestClient(app), a).status_code == 401, "a disabled user cannot log in (same 401)")
    scalar("update users set disabled_at = null where id = :u", u=uid)
    # purge task
    scalar("insert into sessions (id, user_id, expires_at, last_seen_at) values (:i, :u, now() - interval '1 hour', now())", i="p" * 64, u=uid)
    scalar("insert into sessions (id, user_id, expires_at, last_seen_at) values (:i, :u, now() + interval '1 day', now() - interval '20 hours')", i="q" * 64, u=uid)
    scalar("insert into auth_tokens (token_hash, user_id, purpose, expires_at) values (:i, :u, 'reset', now() - interval '2 days')", i="r" * 64, u=uid)
    auth.purge_expired()
    check(scalar("select count(*) from sessions where id in (:p, :q)", p="p" * 64, q="q" * 64) == 0
          and scalar("select count(*) from auth_tokens where token_hash = :i", i="r" * 64) == 0, "purge task: expired and idle sessions and old tokens are deleted")
    check(scalar("select count(*) from sessions where user_id = :u", u=uid) >= 1, "purge task: live sessions are kept")


def rate_limit():
    print("login rate limit")
    reset_limits()
    a, _ = new_user()
    c = TestClient(app)
    codes = [login(c, a, f"wrong password {i}").status_code for i in range(5)]
    check(codes == [401] * 5, "5 failed logins for one email: 401 each")
    blocked = login(c, a, GOOD)
    check(blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0, "the 6th attempt, even with the right password: 429 with Retry-After")
    ttl = auth.redis().ttl(f"login_fail:email:{sha(a)}")
    check(800 < ttl <= 900, f"the counter lives 15 minutes ({ttl} s left)")
    other, _ = new_user()
    check(login(c, other).status_code == 200, "another email is not blocked by it")
    # success clears the email counter
    b, _ = new_user()
    for i in range(3):
        login(c, b, "wrong password x")
    check(login(c, b).status_code == 200 and auth.redis().get(f"login_fail:email:{sha(b)}") is None, "a successful login clears the email's failure count")
    # 20 per IP
    reset_limits()
    victim, _ = new_user()
    reset_limits()
    for i in range(20):
        login(c, f"nobody{i}{DOMAIN}", "wrong password here")
    check(int(auth.redis().get("login_fail:ip:testclient")) == 20, "20 failures from one address are counted against the address")
    check(login(c, victim, GOOD).status_code == 429, "the 21st attempt from that address (any email, right password): 429")
    reset_limits()
    check(login(c, victim, GOOD).status_code == 200, "after the window (counters cleared) login works again")
    # changing the password counts wrong guesses the same way
    reset_limits()
    d, _ = new_user()
    cd = TestClient(app)
    login(cd, d)
    reset_limits()
    wrong = [cd.post("/auth/password/change", json={"current_password": "nope nope nope nope", "new_password": GOOD2},
                     headers={"Origin": ALLOWED}).status_code for _ in range(5)]
    check(wrong == [403] * 5 and cd.post("/auth/password/change", json={"current_password": GOOD, "new_password": GOOD2},
                                         headers={"Origin": ALLOWED}).status_code == 429, "password change: wrong current password counts toward the limit (then 429)")
    reset_limits()


def mails(to, template):
    return len([1 for _, p in captured if p["to"] == to and p["template"] == template])


def mail_rate_limit():
    print("signup / forgot-password rate limit")
    reset_limits()
    c = TestClient(app)
    a, _ = new_user()
    reset_limits()
    forgot = lambda who: c.post("/auth/password/forgot", json={"email": who})
    first = forgot(a)
    codes = [forgot(a).status_code for _ in range(4)]
    check(first.status_code == 202 and codes == [202] * 4 and mails(a, "password_reset") == 5, "forgot-password: 5 requests for one email send 5 mails")
    sixth = forgot(a)
    check(sixth.status_code == 202 and sixth.json() == first.json() and mails(a, "password_reset") == 5,
          "the 6th within the hour: the same 202 and body, and no mail")
    ttl = auth.redis().ttl(f"mail_rate:forgot:email:{sha(a)}")
    check(3000 < ttl <= 3600, f"the counter lives an hour ({ttl} s left)")
    b, _ = new_user()
    check(forgot(b).status_code == 202 and mails(b, "password_reset") == 1, "another email is not limited by it")
    ghost = f"ghost{os.getpid()}{DOMAIN}"
    check([forgot(ghost).status_code for _ in range(7)] == [202] * 7, "an unknown email gets the same 202 every time (limited or not)")
    # per address: 20 an hour from one address, whatever the emails
    reset_limits()
    for i in range(20):
        forgot(f"nobody{i}{DOMAIN}")
    check(int(auth.redis().get("mail_rate:forgot:ip:testclient")) == 20, "requests from one address are counted against the address")
    over = forgot(b)
    check(over.status_code == 202 and mails(b, "password_reset") == 1, "the 21st from that address (a real email): 202, no mail")
    reset_limits()
    check(forgot(b).status_code == 202 and mails(b, "password_reset") == 2, "after the window (counters cleared) mail is sent again")
    # signup: the same two limits, and nothing is created when limited
    reset_limits()
    s = email()
    codes = [signup(c, s).status_code for _ in range(5)]
    check(codes == [202] * 5 and mails(s, "verify_email") == 1 and mails(s, "account_exists") == 4, "signup: 5 requests for one email: the first signs up, the rest mail the owner")
    before = len(captured)
    again = signup(c, s)
    check(again.status_code == 202 and again.json() == {"ok": True} and len(captured) == before, "the 6th signup for it: the same 202, no mail")
    reset_limits()
    for i in range(20):
        signup(c, email())
    fresh = email()
    over = signup(c, fresh)
    check(over.status_code == 202 and over.json() == {"ok": True} and scalar("select count(*) from users where email = :e", e=fresh) == 0 and mails(fresh, "verify_email") == 0,
          "the 21st signup from the address: 202, no account is created, no mail")
    check(signup(c, "not an email").status_code == 422, "validation errors are unchanged by the limiter")
    reset_limits()
    # no Redis: refuse (503), the same whatever the email
    real = auth.redis
    auth.redis = lambda: (_ for _ in ()).throw(ConnectionError("down"))
    try:
        check(forgot(a).status_code == 503 and forgot(ghost).status_code == 503 and signup(c, email()).status_code == 503,
              "Redis down: 503 for known and unknown emails alike (nothing sent)")
    finally:
        auth.redis = real
    reset_limits()


def reset_flow():
    print("forgot, reset, change password")
    reset_limits()
    c = TestClient(app)
    a, uid = new_user()
    s1, s2 = TestClient(app), TestClient(app)
    login(s1, a)
    login(s2, a)
    unknown = email()
    before = scalar("select count(*) from outbox")
    f_unknown = c.post("/auth/password/forgot", json={"email": unknown})
    f_known = c.post("/auth/password/forgot", json={"email": a})
    check(f_unknown.status_code == f_known.status_code == 202 and f_unknown.json() == f_known.json(), "forgot: the same 202 for a known and an unknown email")
    check(last_mail(unknown, "password_reset") is None and scalar("select count(*) from outbox") == before + 1, "forgot: nothing is queued for an unknown email")
    check(c.post("/auth/password/forgot", json={"email": "garbage"}).status_code == 202, "forgot: even an invalid address is 202")
    mail = last_mail(a, "password_reset")
    t1 = link_token(mail)
    check(mail["context"]["link"].startswith(f"{config.APP_URL}/reset-password?token=") and mail["secret"] is True, "forgot: password_reset mail with the link to APP_URL, marked secret")
    row = scalar("select count(*) from auth_tokens where token_hash = :h and purpose = 'reset' and used_at is null", h=sha(t1))
    ttl = scalar("select extract(epoch from expires_at - created_at)/60 from auth_tokens where token_hash = :h", h=sha(t1))
    check(row == 1 and abs(float(ttl) - 60) < 0.01 and scalar("select count(*) from auth_tokens where token_hash = :t", t=t1) == 0,
          "reset token: only the sha256 is stored, valid 1 hour")
    c.post("/auth/password/forgot", json={"email": a})
    t2 = link_token(last_mail(a, "password_reset"))
    check(t1 != t2 and c.post("/auth/password/reset", json={"token": t1, "password": GOOD2}).status_code == 400, "a newer reset link makes the older one invalid")
    # weak password does not burn the token
    check(c.post("/auth/password/reset", json={"token": t2, "password": "short"}).status_code == 422
          and c.post("/auth/password/reset", json={"token": t2, "password": "password123456"}).status_code == 422, "reset: a weak password is 422")
    check(c.post("/auth/password/reset", json={"token": "x" * 43, "password": GOOD2}).status_code == 400, "reset: an unknown token is 400")
    # expired
    c.post("/auth/password/forgot", json={"email": a})
    t_exp = link_token(last_mail(a, "password_reset"))
    scalar("update auth_tokens set expires_at = now() - interval '1 second' where token_hash = :h", h=sha(t_exp))
    check(c.post("/auth/password/reset", json={"token": t_exp, "password": GOOD2}).status_code == 400, "reset: an expired token is 400")
    # the good one
    c.post("/auth/password/forgot", json={"email": a})
    t3 = link_token(last_mail(a, "password_reset"))
    r = c.post("/auth/password/reset", json={"token": t3, "password": GOOD2})
    check(r.status_code == 200, "reset: 200 with a good token and password")
    check(scalar("select email_verified_at is not null from users where id = :u", u=uid), "reset: also marks the email verified")
    check(s1.get("/auth/me").status_code == 401 and s2.get("/auth/me").status_code == 401, "reset: every session of the user ends")
    check(c.post("/auth/password/reset", json={"token": t3, "password": GOOD}).status_code == 400, "reset: the token works only once")
    check(login(TestClient(app), a, GOOD).status_code == 401 and login(TestClient(app), a, GOOD2).status_code == 200, "reset: the old password is gone, the new one works")
    # disabled users get no mail and cannot reset
    scalar("update users set disabled_at = now() where id = :u", u=uid)
    n = len([1 for _, p in captured if p["to"] == a and p["template"] == "password_reset"])
    c.post("/auth/password/forgot", json={"email": a})
    check(len([1 for _, p in captured if p["to"] == a and p["template"] == "password_reset"]) == n, "forgot: a disabled user gets no mail")
    scalar("update users set disabled_at = null where id = :u", u=uid)

    # change password
    reset_limits()
    cur, other = TestClient(app), TestClient(app)
    login(cur, a, GOOD2)
    login(other, a, GOOD2)
    body = {"current_password": GOOD2, "new_password": GOOD}
    h = {"Origin": ALLOWED}
    check(TestClient(app).post("/auth/password/change", json=body).status_code == 401, "change: not logged in is 401")
    check(cur.post("/auth/password/change", json={**body, "current_password": "wrong wrong wrong"}, headers=h).status_code == 403, "change: wrong current password is 403")
    check(cur.post("/auth/password/change", json={**body, "new_password": "short"}, headers=h).status_code == 422, "change: weak new password is 422")
    check(cur.post("/auth/password/change", json=body, headers=h).status_code == 200, "change: 200")
    check(cur.get("/auth/me").status_code == 200 and other.get("/auth/me").status_code == 401, "change: this session stays, all other sessions end")
    check(login(TestClient(app), a, GOOD2).status_code == 401 and login(TestClient(app), a, GOOD).status_code == 200, "change: old password gone, new one works")
    reset_limits()


def csrf_and_cors():
    print("CSRF origin check, CORS")
    reset_limits()
    a, _ = new_user()
    c = TestClient(app)
    check(login(c, a, headers={"Origin": EVIL}).status_code == 403, "POST /auth/login from another origin: 403")
    check(login(c, a, headers={"Origin": "null"}).status_code == 403, "POST with Origin: null: 403")
    check(c.post("/auth/password/forgot", json={"email": a}, headers={"Origin": EVIL}).status_code == 403, "POST /auth/password/forgot from another origin: 403")
    check(login(c, a, headers={"Origin": ALLOWED}).status_code == 200, "POST from an allowed origin: processed")
    check(login(TestClient(app), a, headers={}).status_code == 200, "POST with no Origin and no session cookie (a script, a test): allowed")
    check(c.post("/auth/logout").status_code == 403 and c.get("/auth/me").status_code == 200,
          "POST with no Origin but a session cookie: 403, and the session is untouched")
    check(c.post("/auth/logout", headers={"Origin": EVIL}).status_code == 403, "logout from another origin: 403 (no logout CSRF)")
    check(c.get("/auth/me", headers={"Origin": EVIL}).status_code == 200, "GET is never checked")
    for method, path in (("post", "/projects"), ("patch", "/projects/x"), ("put", "/projects/x"), ("delete", "/files/x")):
        got = getattr(TestClient(app), method)(path, headers={"Origin": EVIL}, **({"json": {}} if method != "delete" else {}))
        check(got.status_code == 403, f"{method.upper()} {path} from another origin: 403 (the check covers every route)")
    before = scalar("select count(*) from projects")
    TestClient(app).post("/projects", json={"name": "csrf", "jurisdiction": "x"}, headers={"Origin": EVIL})
    check(scalar("select count(*) from projects") == before, "no project was created by the refused request")
    # CORS
    pre = c.options("/auth/login", headers={"Origin": ALLOWED, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-jurisdiction"})
    check(pre.status_code == 200 and pre.headers.get("access-control-allow-origin") == ALLOWED and pre.headers.get("access-control-allow-credentials") == "true",
          "CORS preflight from an allowed origin: allowed, with credentials")
    pre = c.options("/auth/login", headers={"Origin": EVIL, "Access-Control-Request-Method": "POST"})
    check("access-control-allow-origin" not in pre.headers, "CORS preflight from another origin: no allow header")
    got = login(TestClient(app), a, headers={"Origin": ALLOWED})
    check(got.headers.get("access-control-allow-origin") == ALLOWED and got.headers.get("access-control-allow-credentials") == "true",
          "CORS on a real response: the origin is echoed (not *) and credentials are allowed")
    # project endpoints need a login (T1.3; the full matrix is test29)
    check(TestClient(app).get("/projects", headers={"X-Jurisdiction": "demo"}).status_code == 401, "project endpoints need a login (401)")
    check(auth.current_user is not None and auth.optional_user is not None, "the current_user dependency exists")


def eml_text(path):
    """The mail file as one string: headers plus the decoded plain-text body."""
    message = message_from_bytes(path.read_bytes(), policy=email_policy.default)
    headers = [f"{k}: {v}" for k, v in message.items()]
    return chr(10).join(headers) + chr(10) * 2 + message.get_body(("plain",)).get_content()


def live():
    base = os.environ.get("T28_API", "http://host.docker.internal:8002")
    print(f"live ({base}, real worker)")
    mail_dir = Path("/code/cache/mail")
    c = httpx.Client(base_url=base, headers={"Origin": ALLOWED}, timeout=20)
    a = email()
    check(c.get("/health").json() == {"ok": True}, "the API on :8002 answers")

    def mail_for(to, template, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            with owner.connect() as conn:
                found = conn.execute(text("select id from outbox where payload->>'to' = :t and payload->>'template' = :k and status = 'sent' order by created_at desc"),
                                     {"t": to, "k": template}).scalar()
            if found and (mail_dir / f"{found}.eml").exists():
                live_ids.add(found)
                return found, round(30 - (end - time.time()), 1)
            time.sleep(0.5)
        return None, None

    check(c.post("/auth/signup", json={"email": a, "name": "Live Test", "password": GOOD}).status_code == 202, "live: signup 202")
    mid, took = mail_for(a, "verify_email")
    check(mid is not None, f"live: the verify_email file appeared in cache/mail via the worker ({took} s)")
    eml = eml_text(mail_dir / f"{mid}.eml")
    check(f"{config.APP_URL}/verify-email?token=" in eml and "Subject: Confirm your email address" in eml and f"To: {a}" in eml, "live: the file has the subject, recipient and verify link")
    token = re.search(r"verify-email\?token=([\w-]+)", eml).group(1)
    check(c.post("/auth/verify", json={"token": token}).status_code == 200, "live: the emailed verify token works")
    after = scalar("select payload from outbox where id = :i", i=mid)
    check("context" not in after and after["to"] == a and after["template"] == "verify_email", "live: once sent, the outbox row no longer holds the link/token")
    check(c.post("/auth/password/forgot", json={"email": a}).status_code == 202, "live: forgot 202")
    rid, took = mail_for(a, "password_reset")
    check(rid is not None, f"live: the password_reset file appeared in cache/mail ({took} s)")
    eml = eml_text(mail_dir / f"{rid}.eml")
    token = re.search(r"reset-password\?token=([\w-]+)", eml).group(1)
    check("Subject: Reset your password" in eml, "live: reset mail subject")
    check(c.post("/auth/password/reset", json={"token": token, "password": GOOD2}).status_code == 200, "live: the emailed reset token works")
    r = c.post("/auth/login", json={"email": a, "password": GOOD2})
    flags = r.headers["set-cookie"].lower()
    check(r.status_code == 200 and "httponly" in flags and "samesite=lax" in flags, "live: login works with the new password; cookie is HttpOnly, SameSite=Lax")
    check(("secure" in flags) == (os.environ.get("COOKIE_SECURE") != "0"), "live: Secure flag is off only because COOKIE_SECURE=0 (dev.env)")
    check(c.get("/auth/me").json()["email"] == a, "live: /auth/me with the cookie")
    check(c.get("/projects", headers={"X-Jurisdiction": "demo"}).status_code == 404, "live: the project endpoints check the session: a new account has no role in demo (404; test29)")
    check(c.post("/auth/logout").status_code == 204 and c.get("/auth/me").status_code == 401, "live: logout")
    check(httpx.post(f"{base}/auth/login", json={"email": a, "password": GOOD2}, headers={"Origin": EVIL}).status_code == 403, "live: cross-origin login is 403")
    pre = httpx.options(f"{base}/auth/login", headers={"Origin": ALLOWED, "Access-Control-Request-Method": "POST"})
    check(pre.headers.get("access-control-allow-credentials") == "true", "live: CORS allows credentials")


def cleanup():
    with owner.begin() as c:
        ids = [r[0] for r in c.execute(text("select id from outbox where payload->>'to' like :p"), {"p": "%" + DOMAIN})]
        c.execute(text("delete from outbox where payload->>'to' like :p"), {"p": "%" + DOMAIN})
        authkit.purge_events_of_users(c, "%" + DOMAIN)                                       # the platform audit rows (T1.4)
        c.execute(text("delete from users where email like :p"), {"p": "%" + DOMAIN})      # sessions and tokens cascade
        c.execute(text("delete from sessions where id in (:p, :q)"), {"p": "p" * 64, "q": "q" * 64})
    for i in set(ids) | live_ids | {i for i, _ in captured}:
        (Path("/code/cache/mail") / f"{i}.eml").unlink(missing_ok=True)
    try:
        reset_limits()
    except Exception:
        pass


if __name__ == "__main__":
    real_add = outbox.add

    def recording_add(session, kind, payload):
        row = real_add(session, kind, payload)
        captured.append((row.id, payload))
        return row

    outbox.add = recording_add
    auth.outbox.add = recording_add
    try:
        catalog()
        signup_and_verify()
        login_flow()
        rate_limit()
        mail_rate_limit()
        reset_flow()
        csrf_and_cors()
        if "--no-live" not in sys.argv:
            live()
    finally:
        cleanup()
    left = [scalar("select count(*) from users where email like :p", p="%" + DOMAIN),
            scalar("select count(*) from outbox where payload->>'to' like :p", p="%" + DOMAIN),
            scalar("select count(*) from sessions"), scalar("select count(*) from auth_tokens")]
    check(left[0] == 0 and left[1] == 0, "cleanup: test users and outbox rows removed (sessions and tokens cascade)")
    print(f"\nALL {len(checks)} CHECKS PASSED")
