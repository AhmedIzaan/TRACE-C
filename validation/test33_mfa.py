"""T1.8 checks: two-factor sign-in for platform roots (app/mfa.py), mails about support grants (app/support.py), and the invitation
clean-up (app/members.py, database function `purge_invitations`). No Gemini calls.

Run in the container (it needs the scripts folder too, for make_root.py and seed_dev.py; it uses the real database, the real Redis, and
the worker only to send the mails):

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" -v "$PWD/scripts:/code/scripts" \
        api python /code/validation/test33_mfa.py

Creates two throwaway counties (`p33-*`) and users `*@authkit.invalid`; removes them and every row they made at the end.

1. Second factor, enrolment: a county user gets 401/404 on /auth/mfa/*; an un-enrolled root is `mfa_setup_required` on every /platform route
   and every county route; setup gives a secret and an otpauth URI (stored encrypted); confirm with a wrong code is refused, with the right one
   turns it on, returns 10 recovery codes (stored as hashes) and verifies the session; setup is then closed.
2. Gate: a new session of an enrolled root is `mfa_required` on every /platform and county route, also with an active support grant (nothing
   is logged under the grant); malformed and wrong codes are refused and logged; the right code (spaces allowed) opens it; the same code
   cannot be used again (even in another session); other sessions stay closed; county roles are never asked.
3. Recovery codes work once each; wrong ones are refused; the limiter (5 wrong codes, then 429) works and clears.
4. Reset only by `scripts/make_root.py --reset-mfa` (as the owner): no API route disables it; secret, codes and session marks go; the audit
   event is written; the root can enrol again. `seed_dev.py` with DEV_ROOT_TOTP_SECRET turns it on with that fixed secret.
5. Mails: a grant tells every active admin of the county (not others); the scheduler sends `grant_expiring` once per grant when it is within
   2 hours of its end (a 1-hour grant right away; a revoked grant never).
6. Invitations: finished ones older than 30 days go (accepted, revoked, expired; in every county), newer ones and pending ones stay;
   INVITATION_KEEP_DAYS changes the age; the app role cannot delete itself and cannot call the function with less than 7 days.
"""
import json
import re
import sys
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

import authkit  # noqa: E402
import make_root  # noqa: E402
import seed_dev  # noqa: E402
from app import auth, config, mailer, members, mfa, outbox, platform_root, scheduler, support  # noqa: E402
from app.db import engine as app_engine  # noqa: E402
from app.main import app  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
captured = []            # (outbox id, payload) of every mail queued during the test
DOMAIN = "@" + authkit.DOMAIN
PW = authkit.PASSWORD
T0 = time.time()


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def rows(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).mappings().all()


def owner_sql(sql, purge=None, **params):
    with owner.begin() as c:
        if purge:
            c.execute(text(f"select set_config('{purge}', 'on', true)"))
        return c.execute(text(sql), params).rowcount


def refused(run, words):
    try:
        run()
    except DBAPIError as e:
        return any(w in str(e) for w in words)
    return False


def as_app(sql, **params):
    def go():
        with app_engine.begin() as c:
            return c.execute(text(sql), params).scalar()
    return go


def events(event, **where):
    clause = "".join(f" and {k} = :{k}" for k in where)
    return rows("select * from platform_events where event = :event" + clause + " order by created_at, id", event=event, **where)


def mails(template, since=0, to=None):
    return [p for _, p in captured[since:] if p.get("template") == template and (to is None or p["to"] == to)]


def next_code(secret, user_id):
    """A code for a step later than the last accepted one, the earliest still inside the drift window (so several can be used in a row);
    waits for the clock when none is left."""
    for _ in range(80):
        last = scalar("select last_step from user_mfa where user_id = :u", u=user_id) or 0
        current = mfa.current_step()
        step = max(last + 1, current - mfa.DRIFT)
        if step <= current + mfa.DRIFT:
            return mfa.code_for(secret, step)
        time.sleep(1)
    raise AssertionError("no usable code")


def wrong_code(secret):
    return mfa.code_for(secret, mfa.current_step() + 7)          # far outside the window


def clear_limiters():
    r = auth.redis()
    for pattern in ("login_fail:*", "mail_rate:*", "invite_rate:*", "mfa_fail:*"):
        for key in r.scan_iter(pattern):
            r.delete(key)


def fill(path):
    return re.sub(r"\{[^}]+\}", "x", path)


def sweep(client, only=None):
    """(method, path, status, detail) of every route (of the platform router, or of the whole app but /health and /auth)."""
    routes = [r for r in (platform_root.router.routes if only == "platform" else app.routes) if isinstance(r, APIRoute)]
    if only != "platform":
        routes = [r for r in routes if r.path != "/health" and not r.path.startswith("/auth") and not r.path.startswith("/platform")]
    out = []
    for r in routes:
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            x = client.request(m, fill(r.path), **({"json": {}} if m != "GET" else {}))
            out.append((m, r.path, x.status_code, x.json().get("detail") if "json" in x.headers.get("content-type", "") else None))
    return out


class World:
    pass


def build(suffix):
    w = World()
    w.slug = {"a": f"p33-a-{suffix}", "b": f"p33-b-{suffix}"}
    w.id = {}
    with owner.begin() as c:
        for k, slug in w.slug.items():
            w.id[k] = str(uuid.uuid4())
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                      {"i": w.id[k], "n": f"MFA County {k.upper()}", "s": slug})
    mk = authkit.new_user
    w.u = {"root": mk(owner, "root", name="Root Person", root=True), "root2": mk(owner, "root2", name="Root Two", root=True),
           "admin": mk(owner, "admin", name="County Admin"), "admin2": mk(owner, "admin2", name="Second Admin"),
           "ended": mk(owner, "ended", name="Ended Admin"), "disabled": mk(owner, "disabled", name="Disabled Admin"),
           "reviewer": mk(owner, "reviewer", name="A Reviewer"), "b_admin": mk(owner, "badmin", name="B Admin")}
    for name in ("admin", "admin2", "ended", "disabled"):
        authkit.add_membership(owner, w.u[name], w.id["a"], "county_admin")
    authkit.add_membership(owner, w.u["reviewer"], w.id["a"], "reviewer")
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    owner_sql("update memberships set ended_at = now() where user_id = :u", u=w.u["ended"].id)
    owner_sql("update users set disabled_at = now() where id = :u", u=w.u["disabled"].id)
    w.admin = w.u["admin"].client(w.slug["a"])
    w.project = w.admin.post("/projects", json={"name": f"p33-{suffix}", "jurisdiction": "x"}).json()["id"]
    return w


# ---------- 0. the grant mail ----------

def grant_created(w):
    print("grant created: the county's admins are told")
    before = len(captured)
    body = {"grantee_email": w.u["root"].email, "hours": 72, "reason": "Looking at a stuck extraction (ticket 7)"}
    r = w.admin.post("/support/grants", json=body)
    check(r.status_code == 201, "a county admin gives the root a 72 hour grant")
    w.grant = r.json()["id"]
    got = mails("grant_created", before)
    check(sorted(m["to"] for m in got) == sorted([w.u["admin"].email, w.u["admin2"].email]),
          "grant_created goes to each active admin of the county, not to the ended admin, the disabled admin, the reviewer or another county's admin")
    ctx = got[0]["context"]
    check(ctx["county"] == "MFA County A" and ctx["grantee_email"] == w.u["root"].email and ctx["grantee_name"] == "Root Person"
          and ctx["reason"].startswith("Looking at") and ctx["granted_by"] == "County Admin" and ctx["link"].endswith("/members") and "UTC" in ctx["ends"],
          "...naming the county, the root, the reason, who gave it, when it ends and a link to revoke")
    subject, plain, html = mailer.render("grant_created", ctx)
    check("MFA County A" in subject and "Root Person" in plain and html and "Root Person" in html, "...and the templates render (text and html)")
    check(w.admin.post("/support/grants", json=body).status_code == 409 and len(mails("grant_created", before)) == 2,
          "a refused grant (already active) sends no mail")


# ---------- 1. enrolment ----------

def enrolment(w):
    print("two-factor: enrolment")
    schema_ok = (not scalar("select has_table_privilege('fyp_app', 'user_mfa', 'DELETE')") and not scalar("select has_table_privilege('fyp_app', 'mfa_recovery_codes', 'DELETE')")
                 and scalar("select has_column_privilege('fyp_app', 'user_mfa', 'secret_enc', 'UPDATE')")
                 and not scalar("select has_column_privilege('fyp_app', 'user_mfa', 'user_id', 'UPDATE')")
                 and not scalar("select has_column_privilege('fyp_app', 'users', 'is_platform_root', 'UPDATE')"))
    check(schema_ok, "fyp_app can read and insert user_mfa, update only its secret, enabled_at and last_step columns, and delete nothing; the root flag stays closed")
    check(refused(as_app("delete from user_mfa"), ["permission denied"]) and refused(as_app("delete from mfa_recovery_codes"), ["permission denied"]),
          "as fyp_app, deleting a second factor or a recovery code is refused by the database (only the reset script can)")

    admin, stranger = w.u["admin"].client(w.slug["a"]), TestClient(app, headers={"Origin": authkit.ORIGIN})
    check(stranger.post("/auth/mfa/setup").status_code == 401 and stranger.post("/auth/mfa/verify", json={"code": "123456"}).status_code == 401
          and stranger.post("/auth/mfa/confirm", json={"code": "123456"}).status_code == 401, "no session: 401 on setup, confirm and verify")
    check(all(admin.post(p, json={"code": "123456"}).status_code == 404 for p in ("/auth/mfa/setup", "/auth/mfa/confirm", "/auth/mfa/verify")),
          "a county admin is not offered the second factor: 404 on all three")
    check(admin.get("/auth/me").json()["mfa"] == "none" and admin.get("/projects").status_code == 200, "...and is never asked for it (mfa none, county routes work)")

    login = TestClient(app, headers={"Origin": authkit.ORIGIN, "X-Jurisdiction": w.slug["a"]})
    r = login.post("/auth/login", json={"email": w.u["root"].email, "password": PW})
    check(r.status_code == 200 and r.json()["mfa"] == "setup_required" and r.json()["is_platform_root"] is True, "a root that never enrolled logs in as mfa setup_required")
    root = login
    bad = [(m, p, s, d) for m, p, s, d in sweep(root, "platform") if (s, d) != (403, "mfa_setup_required")]
    check(not bad, f"mfa_setup_required: 403 on every /platform route ({bad[:3]})")
    bad = [(m, p, s, d) for m, p, s, d in sweep(root) if (s, d) != (403, "mfa_setup_required")]
    check(len(sweep(root)) >= 40 and not bad, f"...and on every county route, even with an active support grant ({bad[:3]})")
    check(not rows("select 1 from activity where event = 'support.accessed' and jurisdiction_id = :j", j=w.id["a"]), "...and nothing is logged under the grant")
    check(root.get("/auth/me").json()["mfa"] == "setup_required", "/auth/me says so")
    check(root.post("/auth/mfa/verify", json={"code": "123456"}).status_code == 409 and root.post("/auth/mfa/confirm", json={"code": "123456"}).status_code == 409,
          "verify and confirm before setup: 409")

    r = root.post("/auth/mfa/setup")
    first = r.json()
    check(r.status_code == 200 and re.fullmatch(r"[A-Z2-7]{32}", first["secret"]) and first["otpauth_uri"].startswith("otpauth://totp/")
          and f"secret={first['secret']}" in first["otpauth_uri"] and "issuer=Plan%20Review" in first["otpauth_uri"] and "Plan%20Review" in first["otpauth_uri"],
          "setup returns a base32 secret and an otpauth URI with the issuer")
    stored = scalar("select secret_enc from user_mfa where user_id = :u", u=w.u["root"].id)
    check(stored and first["secret"] not in stored and mfa.decrypt(stored) == first["secret"], "the secret is stored encrypted (Fernet), not as text")
    check(scalar("select enabled_at from user_mfa where user_id = :u", u=w.u["root"].id) is None and root.get("/auth/me").json()["mfa"] == "setup_required",
          "pending until confirmed: still mfa_setup_required")
    second = root.post("/auth/mfa/setup").json()
    check(second["secret"] != first["secret"], "setup again before confirming replaces the secret")
    secret = second["secret"]
    n = len(events("mfa.failed", actor_user_id=w.u["root"].id))
    check(root.post("/auth/mfa/confirm", json={"code": mfa.code_for(first["secret"], mfa.current_step())}).status_code == 400,
          "a code of the replaced secret is refused")
    check(root.post("/auth/mfa/confirm", json={"code": wrong_code(secret)}).status_code == 400 and root.post("/auth/mfa/confirm", json={"code": "abc"}).status_code == 400,
          "confirm with a wrong or malformed code: 400")
    ev = events("mfa.failed", actor_user_id=w.u["root"].id)
    check(len(ev) == n + 3 and ev[-1]["payload"] == {"method": "totp", "stage": "confirm"}, "...each is a platform event mfa.failed (stage confirm, no code in it)")
    check(root.get("/auth/me").json()["mfa"] == "setup_required" and root.get("/platform/counties").status_code == 403, "...still closed")
    r = root.post("/auth/mfa/confirm", json={"code": next_code(secret, w.u["root"].id)})
    codes = r.json().get("recovery_codes", [])
    check(r.status_code == 200 and len(codes) == 10 and len(set(codes)) == 10 and all(re.fullmatch(r"[0-9a-f]{4}(-[0-9a-f]{4}){3}", c) for c in codes),
          "confirm with the right code: 200 and 10 distinct recovery codes like a1b2-c3d4-e5f6-0718")
    hashes = [r["code_hash"] for r in rows("select code_hash from mfa_recovery_codes where user_id = :u", u=w.u["root"].id)]
    blob = json.dumps(rows("select * from mfa_recovery_codes where user_id = :u", u=w.u["root"].id), default=str)
    check(len(hashes) == 10 and set(hashes) == {mfa.recovery_hash(c) for c in codes} and not any(c.replace("-", "") in blob or c in blob for c in codes),
          "only the sha256 of each recovery code is stored")
    check(root.get("/auth/me").json()["mfa"] == "ok" and root.get("/platform/counties").status_code == 200, "this session is verified: /platform opens")
    check(len(events("mfa.enrolled", actor_user_id=w.u["root"].id)) == 1, "platform event mfa.enrolled")
    again = root.post("/auth/mfa/setup")
    check(again.status_code == 409 and secret not in again.text and root.post("/auth/mfa/confirm", json={"code": "123456"}).status_code == 409,
          "once on, setup and confirm are closed (409), and the secret is never shown again")
    check(secret not in root.get("/auth/me").text and all(secret not in e["payload"].__str__() for e in rows("select payload from platform_events")), "...not in /auth/me or any audit event")
    w.secret = secret
    w.codes = codes


# ---------- 2. the gate ----------

def gate(w):
    print("two-factor: the gate")
    uid = w.u["root"].id
    root = w.u["root"].client(w.slug["a"], verified=False)
    check(root.get("/auth/me").json()["mfa"] == "required", "a new session of an enrolled root is mfa_required")
    bad = [(m, p, s, d) for m, p, s, d in sweep(root, "platform") if (s, d) != (403, "mfa_required")]
    check(not bad, f"mfa_required: 403 on every /platform route ({bad[:3]})")
    bad = [(m, p, s, d) for m, p, s, d in sweep(root) if (s, d) != (403, "mfa_required")]
    check(not bad, f"...and on every county route while a support grant is active ({bad[:3]})")
    check(root.get("/projects").json() == {"detail": "mfa_required"}, "the body is exactly {\"detail\": \"mfa_required\"}")
    check(not rows("select 1 from activity where event = 'support.accessed' and jurisdiction_id = :j", j=w.id["a"]), "...and nothing is logged under the grant")
    check(root.post("/auth/mfa/verify", json={}).status_code == 422 and root.post("/auth/mfa/verify", json={"code": "123456", "recovery_code": "x"}).status_code == 422,
          "verify with neither or both of code and recovery_code: 422")
    n = len(events("mfa.failed", actor_user_id=uid))
    for bad_code in ("abc", "12345", "1234567", "", wrong_code(w.secret)):
        check(root.post("/auth/mfa/verify", json={"code": bad_code}).status_code == 400, f"verify with {bad_code!r}: 400")
    check(len(events("mfa.failed", actor_user_id=uid)) == n + 5 and root.get("/platform/counties").status_code == 403, "...five platform events mfa.failed, and the session stays closed")
    clear_limiters()

    code = next_code(w.secret, uid)
    spaced = code[:3] + " " + code[3:]
    r = root.post("/auth/mfa/verify", json={"code": spaced})
    check(r.status_code == 200 and root.get("/auth/me").json()["mfa"] == "ok", "the right code (with a space in it) opens the session")
    check(len(events("mfa.verified", actor_user_id=uid)) == 1, "platform event mfa.verified")
    check(root.get("/platform/counties").status_code == 200, "/platform opens")
    check(root.get("/projects").status_code == 200 and len(rows("select 1 from activity where event = 'support.accessed' and jurisdiction_id = :j", j=w.id["a"])) >= 1,
          "a county route opens under the grant (read only) and is logged as support.accessed")
    check(root.post("/projects", json={"name": "x", "jurisdiction": "x"}).status_code == 403, "...and it is still read only")

    other = w.u["root"].client(w.slug["a"], verified=False)
    check(other.post("/auth/mfa/verify", json={"code": code}).status_code == 400 and other.get("/platform/counties").status_code == 403,
          "the same code cannot be used twice, not even in another session (one step, one use)")
    check(other.get("/auth/me").json()["mfa"] == "required", "...and a second session stays closed by itself")
    check(root.get("/auth/me").json()["mfa"] == "ok", "...while the verified session stays open")
    root.post("/auth/logout")
    fresh = w.u["root"].client(w.slug["a"], verified=False)
    check(fresh.get("/platform/counties").status_code == 403, "after logout, a new login needs the second factor again")
    check(len(events("mfa.verified", actor_user_id=uid)) == 1, "...and the failed attempts did not add mfa.verified events")
    # county roles never
    check(w.admin.get("/auth/me").json()["mfa"] == "none" and w.admin.get("/projects").status_code == 200 and w.admin.get("/members").status_code == 200,
          "county admins are unaffected")
    check(w.u["reviewer"].client(w.slug["a"]).get("/projects").status_code == 200, "...and so are reviewers")
    w.fresh = fresh


# ---------- 3. recovery codes and the limiter ----------

def recovery(w):
    print("two-factor: recovery codes and the limiter")
    uid = w.u["root"].id
    root = w.fresh
    check(root.post("/auth/mfa/verify", json={"recovery_code": "0000-0000-0000-0000"}).status_code == 400
          and root.post("/auth/mfa/verify", json={"recovery_code": "nonsense"}).status_code == 400, "a wrong recovery code: 400")
    ev = events("mfa.failed", actor_user_id=uid)
    check(ev[-1]["payload"] == {"method": "recovery", "stage": "verify"}, "...logged as mfa.failed (method recovery)")
    one = w.codes[0]
    r = root.post("/auth/mfa/verify", json={"recovery_code": one.upper().replace("-", " ")})
    check(r.status_code == 200 and r.json()["recovery_codes_left"] == 9 and root.get("/platform/counties").status_code == 200,
          "a recovery code (any case, spaces for dashes) opens the session and says 9 are left")
    e = events("mfa.recovery_used", actor_user_id=uid)
    check(len(e) == 1 and e[0]["payload"] == {"codes_left": 9}, "platform event mfa.recovery_used (how many are left, not the code)")
    second = w.u["root"].client(w.slug["a"], verified=False)
    check(second.post("/auth/mfa/verify", json={"recovery_code": one}).status_code == 400, "the same recovery code again: 400 (single use)")
    check(scalar("select count(*) from mfa_recovery_codes where user_id = :u and used_at is not null", u=uid) == 1, "...exactly one code is marked used")
    check(second.post("/auth/mfa/verify", json={"recovery_code": w.codes[1]}).status_code == 200, "another recovery code works")

    # limiter: 5 wrong codes, then 429 even for a right one
    clear_limiters()
    third = w.u["root"].client(w.slug["a"], verified=False)
    statuses = [third.post("/auth/mfa/verify", json={"code": wrong_code(w.secret)}).status_code for _ in range(5)]
    check(statuses == [400] * 5, "five wrong codes: 400 each")
    r = third.post("/auth/mfa/verify", json={"recovery_code": w.codes[2]})
    check(r.status_code == 429 and int(r.headers["Retry-After"]) > 0, "the sixth attempt, even with a good recovery code: 429 with Retry-After")
    check(third.get("/platform/counties").status_code == 403 and scalar("select used_at from mfa_recovery_codes where code_hash = :h", h=mfa.recovery_hash(w.codes[2])) is None,
          "...and nothing was spent or opened")
    check(w.admin.get("/projects").status_code == 200 and w.u["reviewer"].client(w.slug["a"]).get("/projects").status_code == 200,
          "the limiter is for the root's account: county users are not affected")
    clear_limiters()
    check(third.post("/auth/mfa/verify", json={"recovery_code": w.codes[2]}).status_code == 200, "after the window (cleared by hand here) the code works")
    check(len(events("mfa.failed", actor_user_id=uid)) >= 7, "every wrong code is in the audit log")
    w.root_client = third


# ---------- 4. reset and the dev seed ----------

def reset(w):
    print("two-factor: reset and the dev seed")
    uid, email = w.u["root"].id, w.u["root"].email
    paths = [(r.path, sorted(r.methods)) for r in auth.router.routes if isinstance(r, APIRoute) and r.path.startswith("/auth/mfa")]
    check(sorted(p for p, _ in paths) == ["/auth/mfa/confirm", "/auth/mfa/setup", "/auth/mfa/verify"], "the API has setup, confirm and verify only: no route turns it off")
    root = w.root_client
    check(root.get("/platform/counties").status_code == 200, "before the reset the verified session works")
    for argv, why in ((["--reset-mfa", "--remove", email], "both flags"), (["--reset-mfa"], "no email"), ([w.u["admin"].email, "--reset-mfa"], "not a root"),
                      (["nobody-" + uuid.uuid4().hex[:6] + "@authkit.invalid", "--reset-mfa"], "unknown email")):
        try:
            make_root.main(argv)
            ok = False
        except SystemExit:
            ok = True
        check(ok, f"make_root.py --reset-mfa refused: {why}")
    check(scalar("select count(*) from user_mfa where user_id = :u", u=uid) == 1, "...and changed nothing")
    make_root.main([email, "--reset-mfa"])
    check(scalar("select count(*) from user_mfa where user_id = :u", u=uid) == 0 and scalar("select count(*) from mfa_recovery_codes where user_id = :u", u=uid) == 0,
          "--reset-mfa deletes the secret and the recovery codes")
    ev = events("mfa.reset", target=f"user:{uid}")
    check(len(ev) == 1 and ev[0]["actor_user_id"] is None, "platform event mfa.reset (no actor: done on the database)")
    check(root.get("/auth/me").json()["mfa"] == "setup_required" and root.get("/platform/counties").json() == {"detail": "mfa_setup_required"},
          "the session that was verified is closed at once: mfa_setup_required")
    check(scalar("select count(*) from sessions where user_id = :u and mfa_at is not null", u=uid) == 0, "...no session of that root keeps a second-factor mark")
    r = root.post("/auth/mfa/setup")
    secret = r.json()["secret"]
    r = root.post("/auth/mfa/confirm", json={"code": next_code(secret, uid)})
    check(r.status_code == 200 and len(r.json()["recovery_codes"]) == 10 and secret != w.secret and root.get("/platform/counties").status_code == 200,
          "the root enrols again with a new secret and new recovery codes")
    check(w.codes[3] not in json.dumps(rows("select * from mfa_recovery_codes where user_id = :u", u=uid), default=str)
          and w.u["root"].client(w.slug["a"], verified=False).post("/auth/mfa/verify", json={"recovery_code": w.codes[3]}).status_code == 400,
          "an old recovery code no longer works")
    check(scalar("select count(*) from platform_events where event like 'mfa.%' and (payload::text like :a or payload::text like :b)", a=f"%{secret}%", b=f"%{w.secret}%") == 0,
          "no audit event holds a secret")

    # the dev seed
    import os
    email2, secret2 = w.u["root2"].email, "DEVSEEDTEST2FASECRET234567ABCDEF"
    saved = {k: os.environ.get(k) for k in ("DEV_ROOT_EMAIL", "DEV_ROOT_PASSWORD", "DEV_ROOT_TOTP_SECRET")}
    os.environ.update({"DEV_ROOT_EMAIL": email2, "DEV_ROOT_PASSWORD": PW, "DEV_ROOT_TOTP_SECRET": secret2})
    try:
        seed_dev.seed_root()
        row = rows("select secret_enc, enabled_at from user_mfa where user_id = :u", u=w.u["root2"].id)
        check(len(row) == 1 and row[0]["enabled_at"] is not None and mfa.decrypt(row[0]["secret_enc"]) == secret2 and secret2 not in row[0]["secret_enc"],
              "seed_dev with DEV_ROOT_TOTP_SECRET turns the dev root's second factor on with that fixed secret (stored encrypted)")
        c = w.u["root2"].client(w.slug["a"], verified=False)
        check(c.get("/auth/me").json()["mfa"] == "required", "...so its next login asks for a code")
        r = c.post("/auth/mfa/verify", json={"code": next_code(secret2, w.u["root2"].id)})
        check(r.status_code == 200 and c.get("/platform/counties").status_code == 200, "...and a code computed from the dev secret opens it")
        before = scalar("select secret_enc from user_mfa where user_id = :u", u=w.u["root2"].id)
        seed_dev.seed_root()
        check(scalar("select secret_enc from user_mfa where user_id = :u", u=w.u["root2"].id) == before, "running the seed again changes nothing")
        os.environ["DEV_ROOT_TOTP_SECRET"] = "not base32 !"
        try:
            seed_dev.seed_root()
            ok = False
        except SystemExit:
            ok = True
        check(ok, "a secret that is not base32 is refused")
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------- 5. expiry mail ----------

def expiry(w):
    print("grant expiry mail")
    admins = sorted([w.u["admin"].email, w.u["admin2"].email])
    before = len(captured)
    support.notify_expiring()
    check(not mails("grant_expiring", before), "a grant with 72 hours left sends no expiry mail yet")
    owner_sql("update support_grants set starts_at = now() - interval '70 hours', ends_at = now() + interval '110 minutes' where id = :g", g=w.grant)
    scheduler.tick()
    got = mails("grant_expiring", before)
    check(sorted(m["to"] for m in got) == admins, "the scheduler (tick) mails each active admin when the grant has under 2 hours left")
    ctx = got[0]["context"]
    check(ctx["county"] == "MFA County A" and ctx["grantee_email"] == w.u["root"].email and "hour" in ctx["left"] and "UTC" in ctx["ends"],
          "...naming the county, the root, the time left and the end")
    subject, plain, html = mailer.render("grant_expiring", ctx)
    check("MFA County A" in subject and w.u["root"].email in plain and html and w.u["root"].email in html, "...and the templates render (text and html)")
    check(scalar("select expiry_notice_sent_at from support_grants where id = :g", g=w.grant) is not None, "expiry_notice_sent_at is set")
    scheduler.tick()
    scheduler.tick()
    check(len(mails("grant_expiring", before)) == 2, "later ticks send nothing more: once per grant")

    # a revoked grant is never announced
    r = w.admin.post("/support/grants", json={"grantee_email": w.u["root2"].email, "hours": 72, "reason": "to be revoked"})
    check(r.status_code == 201, "(a grant for the second root)")
    g2 = r.json()["id"]
    check(w.admin.post(f"/support/grants/{g2}/revoke").status_code == 200, "...revoked by the admin")
    owner_sql("update support_grants set starts_at = now() - interval '70 hours', ends_at = now() + interval '90 minutes' where id = :g", g=g2)
    scheduler.tick()
    check(len(mails("grant_expiring", before)) == 2 and scalar("select expiry_notice_sent_at from support_grants where id = :g", g=g2) is None,
          "a revoked grant gets no expiry mail")
    # a grant shorter than 2 hours is announced at its start
    r = w.admin.post("/support/grants", json={"grantee_email": w.u["root2"].email, "hours": 1, "reason": "short one"})
    check(r.status_code == 201, "(a 1 hour grant)")
    g3 = r.json()["id"]
    created = [m for m in mails("grant_created", before) if m["context"]["reason"] == "short one"]
    scheduler.tick()
    short = [m for m in mails("grant_expiring", before) if m["context"]["reason"] == "short one"]
    check(len(created) == 2 and sorted(m["to"] for m in short) == admins and ("minute" in short[0]["context"]["left"] or "hour" in short[0]["context"]["left"]),
          "a grant shorter than 2 hours is announced right after it starts (one grant_created and one grant_expiring per admin)")
    scheduler.tick()
    check(len([m for m in mails("grant_expiring", before) if m["context"]["reason"] == "short one"]) == 2, "...also only once")
    check(scalar("select count(*) from support_grants where jurisdiction_id = :j and expiry_notice_sent_at is not null", j=w.id["a"]) == 2,
          "two of the three grants were announced")
    # another county's admin heard nothing about county A's grants
    check(not [m for _, m in captured if m["to"] == w.u["b_admin"].email and m["template"].startswith("grant_")], "another county's admin got no grant mail")
    w.admin.post(f"/support/grants/{g3}/revoke")
    check(refused(as_app("update support_grants set reason = 'x' where id = :g", g=w.grant), ["permission denied"])
          and scalar("select has_column_privilege('fyp_app', 'support_grants', 'expiry_notice_sent_at', 'UPDATE')"),
          "fyp_app may set expiry_notice_sent_at and still not change other columns of a grant")


# ---------- 6. invitations ----------

def invitations(w):
    print("invitation clean-up")
    fn = ("select has_function_privilege('fyp_app', 'purge_invitations(integer)', 'EXECUTE')",
          "select prosecdef from pg_proc where proname = 'purge_invitations'")
    check(scalar(fn[0]) and scalar(fn[1]) and not scalar("select has_function_privilege('public', 'purge_invitations(integer)', 'EXECUTE')"),
          "purge_invitations is a SECURITY DEFINER function that fyp_app (and not everyone) may call")
    check(not scalar("select has_table_privilege('fyp_app', 'invitations', 'DELETE')") and refused(as_app("delete from invitations"), ["permission denied"]),
          "fyp_app itself has no DELETE on invitations")
    check(refused(as_app("select purge_invitations(3)"), ["at least 7"]) and refused(as_app("select purge_invitations(null)"), ["at least 7"]),
          "the function refuses to keep less than 7 days")

    ids = {}

    def add(county, label, **times):
        ids[label] = str(uuid.uuid4())
        cols = {"accepted_at": None, "revoked_at": None, "valid_until": "now() + interval '5 days'", **times}
        owner_sql(f"insert into invitations (id, jurisdiction_id, email, role, limits, token_hash, created_at, valid_until, accepted_at, revoked_at) "
                  f"values (:i, :j, :e, 'reviewer', '{{}}', :h, now() - interval '100 days', {cols['valid_until']}, {cols['accepted_at'] or 'null'}, {cols['revoked_at'] or 'null'})",
                  i=ids[label], j=w.id[county], e=f"inv-{label}{DOMAIN}", h=uuid.uuid4().hex + uuid.uuid4().hex)

    ago = lambda d: f"now() - interval '{d} days'"  # noqa: E731
    add("a", "acc_old", accepted_at=ago(40), valid_until=ago(45))
    add("a", "acc_new", accepted_at=ago(5), valid_until=ago(3))
    add("a", "rev_old", revoked_at=ago(40), valid_until=ago(33))
    add("a", "rev_new", revoked_at=ago(10), valid_until=ago(8))
    add("a", "exp_old", valid_until=ago(40))
    add("a", "exp_new", valid_until=ago(10))
    add("a", "pending", valid_until="now() + interval '3 days'")
    add("b", "b_rev_old", revoked_at=ago(60), valid_until=ago(50))
    add("b", "b_pending", valid_until="now() + interval '1 day'")

    def left():
        return {r["id"] for r in rows("select id from invitations where jurisdiction_id in (:a, :b)", a=w.id["a"], b=w.id["b"])}

    n_events = len(rows("select 1 from platform_events where event = 'invitations.purged' and created_at >= to_timestamp(:t)", t=T0))
    deleted = members.purge_old_invitations()
    gone = {k for k, v in ids.items() if v not in left()}
    check(gone == {"acc_old", "rev_old", "exp_old", "b_rev_old"}, f"the scheduler job deletes accepted, revoked and expired invitations over 30 days old, in every county (gone: {sorted(gone)})")
    check(deleted >= 4, "...and returns how many")
    check({"acc_new", "rev_new", "exp_new", "pending", "b_pending"} <= {k for k, v in ids.items() if v in left()},
          "newer finished invitations and pending ones are kept")
    ev = rows("select payload from platform_events where event = 'invitations.purged' and created_at >= to_timestamp(:t) order by created_at", t=T0)
    check(len(ev) == n_events + 1 and ev[-1]["payload"] == {"deleted": deleted, "keep_days": 30}, "platform event invitations.purged (counts only)")
    again = members.purge_old_invitations()
    check(again == 0 and len(rows("select 1 from platform_events where event = 'invitations.purged' and created_at >= to_timestamp(:t)", t=T0)) == n_events + 1,
          "a second run deletes nothing and writes no event")

    config.INVITATION_KEEP_DAYS = 7
    try:
        members.purge_old_invitations()
    finally:
        config.INVITATION_KEEP_DAYS = 30
    gone = {k for k, v in ids.items() if v not in left()}
    check(gone == {"acc_old", "rev_old", "exp_old", "b_rev_old", "rev_new", "exp_new"} and "acc_new" not in gone and "pending" not in gone and "b_pending" not in gone,
          "INVITATION_KEEP_DAYS=7: the 10-day-old ones go too; the 5-day-old accepted one and the pending ones stay")
    check(members.purge_old_invitations in scheduler.TASKS and support.notify_expiring in scheduler.TASKS, "both jobs are in the scheduler's TASKS")
    with app_engine.begin() as c:
        c.execute(text("select purge_invitations(30)"))
        county = c.execute(text("select current_setting('app.jurisdiction', true)")).scalar()
    check(county in (None, "") and scalar("select count(*) from invitations where id = :i", i=ids["pending"]) == 1,
          "the function leaves no county set on its connection and keeps the pending invitation")


# ---------- clean-up ----------

def cleanup(w):
    if w is None:
        return
    deadline = time.time() + 20                       # let the worker finish mails it already took
    while time.time() < deadline and scalar("select count(*) from outbox where payload->>'to' like :p and status in ('pending', 'sending')", p="%" + DOMAIN):
        time.sleep(1)
    with owner.begin() as c:
        ids = [r[0] for r in c.execute(text("select id from jurisdictions where slug like 'p33-%'"))]
        users = [r[0] for r in c.execute(text("select id from users where email like :p"), {"p": "%" + DOMAIN})]
        mail_ids = {r[0] for r in c.execute(text("select id from outbox where payload->>'to' like :p or jurisdiction_id = any(:j)"), {"p": "%" + DOMAIN, "j": ids})}
        c.execute(text("delete from outbox where payload->>'to' like :p or jurisdiction_id = any(:j)"), {"p": "%" + DOMAIN, "j": ids})
        authkit.purge_events_of_users(c, "%" + DOMAIN)
        authkit.purge_platform_events(c, "target = any(:t) or (event = 'invitations.purged' and created_at >= to_timestamp(:t0))",
                                      t=[f"jurisdiction:{i}" for i in ids] + [f"user:{u}" for u in users], t0=T0)
    authkit.remove_users(owner)
    with owner.begin() as c:
        for j in ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            for t in ("support_grants", "invitations", "memberships", "findings", "pages", "documents", "files", "versions", "projects"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
    for i in mail_ids | {i for i, _ in captured}:
        (Path("/code/cache/mail") / f"{i}.eml").unlink(missing_ok=True)
    try:
        clear_limiters()
    except Exception:
        pass


def main():
    real_add = outbox.add

    def recording_add(session, kind, payload):
        row = real_add(session, kind, payload)
        captured.append((row.id, payload))
        return row

    outbox.add = recording_add
    suffix = uuid.uuid4().hex[:6]
    w = None
    try:
        clear_limiters()
        w = build(suffix)
        grant_created(w)
        enrolment(w)
        gate(w)
        recovery(w)
        reset(w)
        expiry(w)
        invitations(w)
    finally:
        outbox.add = real_add
        cleanup(w)
    left = (scalar("select count(*) from jurisdictions where slug like 'p33-%'") + scalar("select count(*) from users where email like :p", p="%" + DOMAIN)
            + scalar("select count(*) from outbox where payload->>'to' like :p", p="%" + DOMAIN)
            + scalar("select count(*) from user_mfa where user_id not in (select id from users)")
            + scalar("select count(*) from platform_events where ip = 'testclient' or event = 'mfa.reset' and created_at >= to_timestamp(:t)", t=T0))
    check(left == 0, "cleanup: counties, users, second factors, outbox rows, grants, invitations and audit rows of the test are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
