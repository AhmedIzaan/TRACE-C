"""T1.6 checks: staff invitations and members (backend/app/members.py, /auth/invite/*, table `invitations`). No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test31_invites.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up, ageing rows and clean-up; Redis
for the invitation limit). Creates two throwaway counties (A and B), users `*@authkit.invalid` and invitees `*@t31.invalid`,
and removes everything at the end (users, memberships, invitations, outbox rows, mail files, activity, limiter keys), also when
a check fails. `--no-live` skips part 7.
1. Catalog: `invitations` is row-secured (forced) with no DELETE for the app role; only a hash is stored; no county, no rows;
   the definer function answers only for a pending token.
2. Who may: county admin only (403 for lead, reviewer, outside reviewer); county B's admin gets 404 for A's invitations and
   members and sees only B's.
3. Invite: validation (email, role, limits, end date, other county's application), one pending per email (a new one replaces
   the old), the mail (template `invite`, secret, link), already a member 409, expiry 7 days, resend, revoke.
4. Accept: new account (verified, can log in), existing account (must be logged in as that email; not logged in 401, someone
   else 403, the token survives both), bad password/name 422 and the token survives, then the one generic 400 for unknown,
   used, revoked, replaced and expired tokens.
5. Members: outside reviewer limits apply after joining (projects, findings, role/limits via /me/access), end date (expired
   gives no access; extend; a new invitation replaces an expired membership), change role/limits, end (access gone, session
   stays, listed no more), last-admin guard, activity events, invitation rate limit.
6. Activity: the five `member.*` events, with no token or link in any payload.
7. Live (skip with --no-live): the running API on :8002 (http://host.docker.internal:8002 from the container, `T31_API` to
   change) and the real worker: invite, the mail file in cache/mail, the scrubbed outbox row, accept, login.
"""
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy as email_policy
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import auth, config, mailer, members, outbox  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Finding, Version  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
DOMAIN = "@t31.invalid"
PW = "orchard lantern seven quiet 83"
checks = []
captured = []        # (outbox id, payload) of every mail queued by the app: the links, which the worker scrubs once sent
live_ids = set()
started = []        # the database clock at the start: the live part logs in as the seeded admin, whose audit rows are purged at the end
_n = [0]


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def owner_sql(sql, **params):
    with owner.begin() as c:
        c.execute(text(sql), params)


def sha(value):
    return auth.digest(value)


def address(tag="i"):
    _n[0] += 1
    return f"{tag}{os.getpid()}x{_n[0]}{DOMAIN}"


def token_of(to):
    """The raw token of the newest invitation mail queued for `to`."""
    found = [p for _, p in captured if p["to"] == to and p["template"] == "invite"]
    return found[-1]["context"]["link"].split("token=")[1]


def mails_to(to):
    return len([1 for _, p in captured if p["to"] == to and p["template"] == "invite"])


def anon():
    return TestClient(app, headers={"Origin": authkit.ORIGIN})


def logged_in(email, password=PW, slug="demo"):
    return authkit.client_as(email, password, slug)


def active_memberships(county, user_email):
    return scalar("select count(*) from memberships m join users u on u.id = m.user_id where m.jurisdiction_id = :j and u.email = :e "
                  "and m.ended_at is null", j=county, e=user_email)


class World:
    """Counties A and B, a user per role, projects."""


def build(suffix):
    w = World()
    w.slug = {"a": f"inv-a-{suffix}", "b": f"inv-b-{suffix}"}
    w.id = {}
    with owner.begin() as c:
        for k, slug in w.slug.items():
            w.id[k] = str(uuid.uuid4())
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                      {"i": w.id[k], "n": f"Invite County {k.upper()}", "s": slug})
    mk = authkit.new_user
    w.u = {r: mk(owner, r.replace("_", ""), name=f"Name {r}") for r in ("county_admin", "review_lead", "reviewer", "outside_reviewer")}
    w.u["b_admin"] = mk(owner, "badmin", name="Name b_admin")
    w.u["existing"] = mk(owner, "existing", name="Existing Person")
    w.u["other"] = mk(owner, "other", name="Other Person")
    for role in ("county_admin", "review_lead", "reviewer"):
        authkit.add_membership(owner, w.u[role], w.id["a"], role)
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    w.admin = w.u["county_admin"].client(w.slug["a"])
    w.badmin = w.u["b_admin"].client(w.slug["b"])
    make = lambda client, name: client.post("/projects", json={"name": name, "jurisdiction": "x"}).json()["id"]
    w.p1, w.p2, w.pb = make(w.admin, "inv-1"), make(w.admin, "inv-2"), make(w.badmin, "inv-B")
    authkit.add_membership(owner, w.u["outside_reviewer"], w.id["a"], "outside_reviewer", {"applications": [w.p1], "disciplines": ["structural"]})
    return w


def invite(client, email, role="reviewer", **extra):
    return client.post("/members/invitations", json={"email": email, "role": role, **extra})


def accept_new(email, name="New Person", password=PW, token=None):
    return anon().post("/auth/invite/accept", json={"token": token or token_of(email), "name": name, "password": password})


def listing(client):
    return client.get("/members").json()


def member_id(client, email):
    return next(m["id"] for m in listing(client)["members"] if m["email"] == email)


def events(county, event=None):
    with owner.connect() as c:
        return c.execute(text("select event, actor_user_id, payload from activity where jurisdiction_id = :j "
                              + ("and event = :e " if event else "") + "order by created_at, id"), {"j": county, "e": event}).mappings().all()


# ---------- 1. catalog ----------

def catalog(w):
    print("catalog")
    check(scalar("select relrowsecurity and relforcerowsecurity from pg_class where relname = 'invitations'"), "invitations: row-level security enabled and forced")
    check(scalar("select count(*) from pg_policies where tablename = 'invitations' and policyname = 'jurisdiction_isolation'") == 1, "invitations: the standard county policy")
    p = lambda priv: scalar("select has_table_privilege('fyp_app', 'invitations', :p)", p=priv)
    check(p("SELECT") and p("INSERT") and p("UPDATE") and not p("DELETE"), "fyp_app may select, insert, update invitations, not delete")
    check(scalar("select has_function_privilege('fyp_app', 'invitation_jurisdiction(text)', 'execute')"), "fyp_app may call invitation_jurisdiction")
    check(scalar("select count(*) from pg_attribute where attrelid = 'memberships'::regclass and attname = 'expires_at'") == 1, "memberships.expires_at exists")


# ---------- 2. who may ----------

def who_may(w):
    print("who may")
    inv = invite(w.admin, address("who"), "reviewer").json()
    mid = member_id(w.admin, w.u["reviewer"].email)
    calls = [("get", "/members", {}), ("post", "/members/invitations", {"json": {"email": address(), "role": "reviewer"}}),
             ("post", f"/members/invitations/{inv['id']}/resend", {}), ("delete", f"/members/invitations/{inv['id']}", {}),
             ("patch", f"/members/{mid}", {"json": {"role": "review_lead"}}), ("post", f"/members/{mid}/end", {})]
    for role in ("review_lead", "reviewer", "outside_reviewer"):
        client = w.u[role].client(w.slug["a"])
        codes = [getattr(client, m)(path, **kw).status_code for m, path, kw in calls]
        check(codes == [403] * len(calls), f"{role}: all {len(calls)} member endpoints are 403 ({codes})")
    check(scalar("select count(*) from invitations where id = :i and revoked_at is null", i=inv["id"]) == 1, "...and nothing changed")
    # county B's admin
    codes = [getattr(w.badmin, m)(path, **kw).status_code for m, path, kw in calls[2:]]
    check(codes == [404] * 4, f"county B's admin: A's invitation and member ids are 404 ({codes})")
    check(inv["email"] not in json.dumps(listing(w.badmin)) and w.u["reviewer"].email not in json.dumps(listing(w.badmin)), "county B's admin sees none of A's members or invitations")
    with use_jurisdiction(w.id["b"]), Session() as s:
        check(s.execute(text("select count(*) from invitations where id = :i"), {"i": inv["id"]}).scalar() == 0, "row-level security: county B sees none of A's invitations")
    with Session() as s:
        check(s.execute(text("select count(*) from invitations")).scalar() == 0, "row-level security: with no county set, no invitation rows")
    anon_codes = [getattr(anon(), m)(path, **kw).status_code for m, path, kw in calls[:2]]
    check(anon_codes == [401, 401], "no session: 401")
    check(w.admin.delete(f"/members/invitations/{inv['id']}").status_code == 204, "(clean up the probe invitation)")
    check(w.badmin.get("/me/access").json()["role"] == "county_admin", "GET /me/access: role in the request's county")


# ---------- 3. invite ----------

def invite_checks(w):
    print("invite")
    a = w.admin
    bad = lambda body: a.post("/members/invitations", json=body).status_code
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    good_limits = {"applications": [w.p1], "disciplines": ["structural"]}
    cases = {
        "an invalid email": {"email": "nope", "role": "reviewer"},
        "an unknown role": {"email": address(), "role": "boss"},
        "applicant is not a staff role": {"email": address(), "role": "applicant"},
        "outside reviewer with no limits": {"email": address(), "role": "outside_reviewer"},
        "outside reviewer with no discipline": {"email": address(), "role": "outside_reviewer", "limits": {"applications": [w.p1], "disciplines": []}},
        "outside reviewer with no application": {"email": address(), "role": "outside_reviewer", "limits": {"applications": [], "disciplines": ["structural"]}},
        "an application of another county": {"email": address(), "role": "outside_reviewer", "limits": {"applications": [w.pb], "disciplines": ["structural"]}},
        "an unknown application": {"email": address(), "role": "outside_reviewer", "limits": {"applications": ["nope"], "disciplines": ["structural"]}},
        "an unknown limit key": {"email": address(), "role": "outside_reviewer", "limits": {**good_limits, "everything": True}},
        "an end date in the past": {"email": address(), "role": "outside_reviewer", "limits": good_limits, "expires_at": past},
        "limits on a reviewer": {"email": address(), "role": "reviewer", "limits": good_limits},
        "an end date on a reviewer": {"email": address(), "role": "reviewer", "expires_at": future},
    }
    for what, body in cases.items():
        check(bad(body) == 422, f"{what}: 422")
    check(scalar("select count(*) from invitations where jurisdiction_id = :j and accepted_at is null and revoked_at is null", j=w.id["a"]) == 0, "...and none of them left a pending row")

    mixed = address("Mixed").replace("t31.invalid", "T31.Invalid")
    r = invite(a, mixed, "reviewer")
    body = r.json()
    e = mixed.lower()
    check(r.status_code == 201 and body["email"] == e and body["role"] == "reviewer", "invite: 201, the email is stored lower-case")
    check(not any(k in body for k in ("token", "token_hash")), "the response holds no token")
    row = owner_row("select token_hash, valid_until, created_at, invited_by from invitations where id = :i", i=body["id"])
    token = token_of(e)
    check(row["token_hash"] == sha(token) and row["token_hash"] != token and len(token) >= 40, "only the sha256 of the token is stored (the token is 43+ random characters)")
    check(abs((row["valid_until"] - row["created_at"]) - members.INVITE_TTL) < timedelta(seconds=5) and members.INVITE_TTL == timedelta(days=7), "valid for 7 days")
    check(row["invited_by"] == w.u["county_admin"].id, "invited_by is the admin")
    payload = [p for _, p in captured if p["to"] == e][-1]
    ctx = payload["context"]
    check(payload["template"] == "invite" and payload["secret"] is True, "the mail is the `invite` template and its payload is secret (the link is scrubbed once sent)")
    check(ctx["link"] == f"{config.APP_URL}/accept-invite?token={token}" and ctx["county"] == "Invite County A" and ctx["role"] == "reviewer" and ctx["inviter"] == "Name county_admin",
          "the link points at the frontend /accept-invite; the mail names the county, role and inviter")
    subject, text_body, html = mailer.render("invite", ctx)
    check("Invite County A" in subject and ctx["link"] in text_body and ctx["link"] in html and "7 days" in text_body, "the template renders (subject, text, html) with the link and 7 days")
    lst = listing(a)
    check([i["email"] for i in lst["invitations"]] == [e] and lst["invitations"][0]["invited_by"] == "Name county_admin" and lst["invitations"][0]["expired"] is False,
          "the invitation is listed as pending")
    # already a member
    check(invite(a, w.u["reviewer"].email).status_code == 409, "inviting someone who is already a member: 409")
    # replace
    first_token = token
    r2 = invite(a, e, "review_lead")
    second_token = token_of(e)
    check(r2.status_code == 201 and first_token != second_token and len(listing(a)["invitations"]) == 1, "a new invitation for the same email replaces the pending one (still one pending)")
    check(owner_row("select revoked_at from invitations where id = :i", i=body["id"])["revoked_at"] is not None, "...the old row is revoked")
    check(anon().post("/auth/invite/preview", json={"token": first_token}).status_code == 400, "the replaced token no longer works")
    w.replaced = (e, first_token, second_token)
    ev = events(w.id["a"], "member.invited")
    check(ev[-1]["payload"].get("replaced") is True and ev[-1]["payload"]["role"] == "review_lead", "member.invited says it replaced one")

    # resend
    inv_id = r2.json()["id"]
    before = mails_to(e)
    rs = a.post(f"/members/invitations/{inv_id}/resend")
    third_token = token_of(e)
    check(rs.status_code == 200 and mails_to(e) == before + 1 and third_token != second_token, "resend: 200 and a second mail with a new link")
    check(anon().post("/auth/invite/preview", json={"token": second_token}).status_code == 400, "the link before the resend stops working")
    pv = anon().post("/auth/invite/preview", json={"token": third_token})
    check(pv.status_code == 200 and pv.json() == {"email": e, "role": "review_lead", "county": "Invite County A", "has_account": False}, f"the new link previews (county, role, no account yet): {pv.json()}")
    check(a.post("/members/invitations/nope/resend").status_code == 404, "resend of an unknown invitation: 404")
    w.pending = (e, inv_id, third_token)

    # expiry and resend of an expired invitation
    owner_sql("update invitations set valid_until = now() - interval '1 minute' where id = :i", i=inv_id)
    gone = anon().post("/auth/invite/preview", json={"token": third_token})
    check(gone.status_code == 400 and listing(a)["invitations"][0]["expired"] is True, "an expired invitation: 400, and listed as expired")
    check(anon().post("/auth/invite/accept", json={"token": third_token, "name": "X", "password": PW}).status_code == 400, "...accepting it: 400 too")
    a.post(f"/members/invitations/{inv_id}/resend")
    fourth = token_of(e)
    check(anon().post("/auth/invite/preview", json={"token": fourth}).status_code == 200 and listing(a)["invitations"][0]["expired"] is False, "resending an expired invitation makes it valid again (7 days)")
    w.pending = (e, inv_id, fourth)

    # revoke
    e2 = address("rev")
    rv = invite(a, e2).json()
    t2 = token_of(e2)
    check(a.delete(f"/members/invitations/{rv['id']}").status_code == 204, "revoke: 204")
    check(anon().post("/auth/invite/accept", json={"token": t2, "name": "X", "password": PW}).status_code == 400, "a revoked token cannot be accepted")
    check(e2 not in json.dumps(listing(a)) and a.delete(f"/members/invitations/{rv['id']}").status_code == 404, "...it is not listed, and revoking again is 404")
    check(a.post(f"/members/invitations/{rv['id']}/resend").status_code == 404, "...and a revoked invitation cannot be resent")
    w.revoked_token = t2


def owner_row(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).mappings().one()


# ---------- 4. accept ----------

def accept_checks(w):
    print("accept")
    e, inv_id, token = w.pending
    generic = anon().post("/auth/invite/accept", json={"token": "x" * 43, "name": "N", "password": PW})
    check(generic.status_code == 400, "an unknown token: 400")
    wrong = {"unknown": generic.json()["detail"]}
    for what, t in (("revoked", w.revoked_token), ("replaced", w.replaced[1])):
        wrong[what] = anon().post("/auth/invite/accept", json={"token": t, "name": "N", "password": PW}).json()["detail"]
    # the token survives mistakes
    c = anon()
    r = c.post("/auth/invite/accept", json={"token": token, "password": PW})
    check(r.status_code == 422, "no name: 422")
    r = c.post("/auth/invite/accept", json={"token": token, "name": "New Person", "password": "short"})
    check(r.status_code == 422, "a short password: 422")
    r = c.post("/auth/invite/accept", json={"token": token, "name": "New Person", "password": "password1234"})
    check(r.status_code == 422, "a common password: 422")
    check(scalar("select count(*) from users where email = :e", e=e) == 0 and scalar("select accepted_at is null from invitations where id = :i", i=inv_id), "...no account was made and the invitation is still pending")
    r = c.post("/auth/invite/accept", json={"token": token, "name": "New Person", "password": PW})
    check(r.status_code == 200 and r.json() == {"ok": True, "county": w.slug["a"], "county_name": "Invite County A", "role": "review_lead", "new_account": True}, f"accept: 200 ({r.json()})")
    user = owner_row("select id, name, email_verified_at, password_hash from users where email = :e", e=e)
    check(user["name"] == "New Person" and user["email_verified_at"] is not None and user["password_hash"].startswith("$argon2id$") and PW not in user["password_hash"],
          "the new account has the name given, a verified email and an argon2id hash")
    check(active_memberships(w.id["a"], e) == 1 and scalar("select role from memberships where user_id = :u", u=user["id"]) == "review_lead", "...and one active membership as review lead in county A")
    me = logged_in(e, PW, w.slug["a"])
    acc = me.get("/me/access").json()
    check(acc["role"] == "review_lead" and acc["county"]["slug"] == w.slug["a"] and "member.manage" not in acc["actions"] and "project.read" in acc["actions"], "they can log in, /me/access shows role review_lead without member.manage")
    check(me.get("/projects").status_code == 200 and me.get("/members").status_code == 403, "...and they can work (projects) but not manage members")
    wrong["used"] = anon().post("/auth/invite/accept", json={"token": token, "name": "New Person", "password": PW}).json()["detail"]
    check(anon().post("/auth/invite/accept", json={"token": token, "name": "New Person", "password": PW}).status_code == 400, "reuse of the token: 400")
    ee = address("exp")
    expired_inv = invite(w.admin, ee).json()
    t_exp = token_of(ee)
    owner_sql("update invitations set valid_until = now() - interval '1 minute' where id = :i", i=expired_inv["id"])
    wrong["expired"] = anon().post("/auth/invite/accept", json={"token": t_exp, "name": "N", "password": PW}).json()["detail"]
    check(len(set(wrong.values())) == 1, f"unknown, revoked, replaced, used and expired tokens all give the same message ({sorted(wrong)})")
    check(anon().post("/auth/invite/accept", json={"token": t_exp}).status_code == 400, "...and an expired token is refused before any field is looked at")
    w.admin.delete(f"/members/invitations/{expired_inv['id']}")
    w.joined = (e, user["id"])

    # an existing account
    ex = w.u["existing"]
    inv = invite(w.admin, ex.email, "reviewer").json()
    t = token_of(ex.email)
    pv = anon().post("/auth/invite/preview", json={"token": t}).json()
    check(pv["has_account"] is True and pv["email"] == ex.email, "preview: the email already has an account")
    r = anon().post("/auth/invite/accept", json={"token": t, "name": "Ignored", "password": "Ignored password 123"})
    check(r.status_code == 401, "an existing account that is not logged in: 401")
    other = w.u["other"].client(w.slug["a"])     # logged in as someone else
    r = other.post("/auth/invite/accept", json={"token": t})
    check(r.status_code == 403 and ex.email in r.json()["detail"], "logged in as someone else: 403")
    check(scalar("select accepted_at is null from invitations where id = :i", i=inv["id"]), "...the invitation is still pending after both")
    mine = authkit.client_as(ex.email, authkit.PASSWORD, w.slug["a"])
    check(mine.get("/projects").status_code == 404, "before accepting they have no role in A (404)")
    r = mine.post("/auth/invite/accept", json={"token": t, "name": "Ignored", "password": "Ignored password 123"})
    check(r.status_code == 200 and r.json()["new_account"] is False and r.json()["role"] == "reviewer", "logged in as that email: 200, new_account false")
    check(mine.get("/projects").status_code == 200 and active_memberships(w.id["a"], ex.email) == 1, "...they now have the role in A")
    check(scalar("select name from users where email = :e", e=ex.email) == "Existing Person" and logged_in(ex.email, authkit.PASSWORD, w.slug["a"]).get("/projects").status_code == 200,
          "...an existing account's name and password are not changed by accepting")
    check(mine.post("/auth/invite/accept", json={"token": t}).status_code == 400, "...and the token is used up")
    check(invite(w.admin, ex.email).status_code == 409, "inviting them again: already a member (409)")
    # someone who joined meanwhile (an invitation accepted by a new account) cannot be invited again
    late = address("late")
    invite(w.admin, late)
    tl = token_of(late)
    accept_new(late, token=tl)
    inv2 = invite(w.admin, late)
    check(inv2.status_code == 409, "inviting an email that joined meanwhile: 409")


# ---------- 5. members ----------

def outside_and_expiry(w):
    print("outside reviewer, limits, end date")
    a = w.admin
    e = address("out")
    end = (datetime.now(timezone.utc) + timedelta(days=30))
    r = invite(a, e, "outside_reviewer", limits={"applications": [w.p1], "disciplines": ["Structural ", "structural"]}, expires_at=end.isoformat())
    check(r.status_code == 201 and r.json()["limits"] == {"applications": [w.p1], "disciplines": ["structural"]}, f"outside reviewer invitation: limits are normalised ({r.json()['limits']})")
    ctx = [p for _, p in captured if p["to"] == e][-1]["context"]
    check(ctx["outside"] is True and ctx["ends"] == end.strftime("%Y-%m-%d") and f"until {ctx['ends']}" in mailer.render("invite", ctx)[1], "the mail says it is limited, and until when")
    # a finding in each of two disciplines on p1
    with use_jurisdiction(w.id["a"]), Session() as s:
        v = s.query(Version).filter_by(project_id=w.p1).one()
        for disc in ("structural", "geotech"):
            s.add(Finding(project_id=w.p1, version_id=v.id, agent=f"ag-{disc}", agent_version="1", kind="t.k", severity="info", discipline=disc,
                          sentence=f"a {disc} finding", fingerprint=disc))
        s.commit()
    check(accept_new(e, "Outside Firm").status_code == 200, "accept as a new outside reviewer")
    me = logged_in(e, PW, w.slug["a"])
    acc = me.get("/me/access").json()
    check(acc["role"] == "outside_reviewer" and acc["limits"] == {"applications": [w.p1], "disciplines": ["structural"]} and "member.manage" not in acc["actions"], "/me/access shows the role and limits")
    check([p["id"] for p in me.get("/projects").json()] == [w.p1], "limits apply: the project list holds only the given application")
    check(me.get(f"/projects/{w.p2}").status_code == 404 and me.get(f"/projects/{w.p1}").status_code == 200, "...another application is 404, the given one opens")
    check({f["discipline"] for f in me.get(f"/projects/{w.p1}/findings").json()} == {"structural"}, "...and only the given discipline's findings show")
    check(me.post(f"/projects/{w.p1}/extract").status_code == 403 and me.get("/members").status_code == 403, "...an outside reviewer cannot extract or manage members (403)")
    mem = next(m for m in listing(a)["members"] if m["email"] == e)
    check(mem["role"] == "outside_reviewer" and mem["expires_at"] is not None and mem["expired"] is False, "the member list shows the role, the end date, not expired")
    # the end date passes
    owner_sql("update memberships set expires_at = now() - interval '1 minute' where id = :i", i=mem["id"])
    check(me.get("/projects").status_code == 404 and me.get("/auth/me").status_code == 200, "after the end date: no access to the county (404), the login itself stays")
    check(next(m for m in listing(a)["members"] if m["email"] == e)["expired"] is True, "...the admin sees them as expired")
    # extend
    r = a.patch(f"/members/{mem['id']}", json={"expires_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()})
    check(r.status_code == 200 and r.json()["expired"] is False and me.get("/projects").status_code == 200, "an admin extends the end date: access is back")
    check(a.patch(f"/members/{mem['id']}", json={"expires_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}).status_code == 422, "an end date in the past: 422")
    check(a.patch(f"/members/{mem['id']}", json={"expires_at": None}).json()["expires_at"] is None, "the end date can be cleared")
    # expired membership + a new invitation
    owner_sql("update memberships set expires_at = now() - interval '1 minute' where id = :i", i=mem["id"])
    r = invite(a, e, "outside_reviewer", limits={"applications": [w.p2], "disciplines": ["geotech"]})
    check(r.status_code == 201, "an expired outside reviewer can be invited again (not 'already a member')")
    r = me.post("/auth/invite/accept", json={"token": token_of(e)})
    check(r.status_code == 200, "...they accept (logged in as that email)")
    check(active_memberships(w.id["a"], e) == 1 and scalar("select count(*) from memberships m join users u on u.id = m.user_id where u.email = :e", e=e) == 2, "...the expired membership is ended and a new one made (one active, two rows)")
    check([p["id"] for p in me.get("/projects").json()] == [w.p2], "...with the new limits")
    w.outside = e


def change_and_end(w):
    print("change role, end")
    a = w.admin
    u = authkit.new_user(owner, "chg", name="Change Me")
    authkit.add_membership(owner, u, w.id["a"], "reviewer")
    mid = member_id(a, u.email)
    client = u.client(w.slug["a"])
    check(client.get("/members").status_code == 403, "a reviewer cannot manage members")
    n = len(events(w.id["a"], "member.role_changed"))
    r = a.patch(f"/members/{mid}", json={"role": "review_lead"})
    check(r.status_code == 200 and r.json()["role"] == "review_lead" and client.get("/me/access").json()["role"] == "review_lead", "change to review lead: takes effect on the user's next request")
    check(len(events(w.id["a"], "member.role_changed")) == n + 1, "...member.role_changed written")
    r = a.patch(f"/members/{mid}", json={"role": "review_lead"})
    check(r.status_code == 200 and len(events(w.id["a"], "member.role_changed")) == n + 1, "changing to the same role is a no-op (200, no activity)")
    check(client.get("/members").status_code == 403, "a review lead cannot manage members")
    check(a.patch(f"/members/{mid}", json={"role": "county_admin"}).status_code == 200 and client.get("/members").status_code == 200, "promoted to county admin: member.manage works at once")
    check(a.patch(f"/members/{mid}", json={"role": "boss"}).status_code == 422, "an unknown role: 422")
    check(a.patch(f"/members/{mid}", json={"role": "outside_reviewer"}).status_code == 422, "to outside reviewer without limits: 422")
    check(a.patch(f"/members/{mid}", json={"role": "outside_reviewer", "limits": {"applications": [w.pb], "disciplines": ["structural"]}}).status_code == 422, "...with another county's application: 422")
    exp = (datetime.now(timezone.utc) + timedelta(days=9)).isoformat()
    r = a.patch(f"/members/{mid}", json={"role": "outside_reviewer", "limits": {"applications": [w.p1, w.p2], "disciplines": ["structural", "geotech"]}, "expires_at": exp})
    row = owner_row("select role, limits, expires_at from memberships where id = :i", i=mid)
    check(r.status_code == 200 and row["role"] == "outside_reviewer" and row["limits"]["applications"] == [w.p1, w.p2] and row["expires_at"] is not None, "to outside reviewer with limits and an end date")
    check({p["id"] for p in client.get("/projects").json()} == {w.p1, w.p2}, "...the user's project list follows the new limits")
    r = a.patch(f"/members/{mid}", json={"limits": {"applications": [w.p1], "disciplines": ["structural"]}})
    check(r.status_code == 200 and r.json()["limits"]["applications"] == [w.p1] and r.json()["expires_at"] is not None, "limits alone can be changed (the end date stays)")
    r = a.patch(f"/members/{mid}", json={"role": "reviewer"})
    row = owner_row("select role, limits, expires_at from memberships where id = :i", i=mid)
    check(r.status_code == 200 and row["limits"] == {} and row["expires_at"] is None, "back to reviewer: limits and end date are cleared")
    check(a.patch("/members/nope", json={"role": "reviewer"}).status_code == 404, "an unknown member: 404")
    # end
    n = len(events(w.id["a"], "member.ended"))
    check(a.post(f"/members/{mid}/end").status_code == 200, "end a membership: 200")
    check(client.get("/projects").status_code == 404 and client.get("/auth/me").status_code == 200, "their access is gone at once (404) while their session stays (/auth/me 200)")
    check(u.email not in json.dumps(listing(a)) and scalar("select ended_at is not null from memberships where id = :i", i=mid), "...they are no longer listed; the row is kept with ended_at")
    check(a.post(f"/members/{mid}/end").status_code == 404 and a.patch(f"/members/{mid}", json={"role": "reviewer"}).status_code == 404, "ending or changing an ended membership: 404")
    check(len(events(w.id["a"], "member.ended")) == n + 1, "member.ended written once")
    check(invite(a, u.email).status_code == 201 and client.post("/auth/invite/accept", json={"token": token_of(u.email)}).status_code == 200 and client.get("/projects").status_code == 200,
          "they can be invited again and accept (a second membership row)")
    check(scalar("select count(*) from memberships where user_id = :u", u=u.id) == 2 and active_memberships(w.id["a"], u.email) == 1, "...one active of two rows")


def last_admin(w):
    print("last admin")
    a = w.admin
    me = w.u["county_admin"]
    mid = member_id(a, me.email)
    others = [m for m in listing(a)["members"] if m["role"] == "county_admin" and m["email"] != me.email]
    # make the admin the only one: demote anyone else first
    for m in others:
        check(a.patch(f"/members/{m['id']}", json={"role": "reviewer"}).status_code == 200, "(demote another admin: allowed while another admin remains)")
    n = len(events(w.id["a"]))
    r = a.post(f"/members/{mid}/end")
    check(r.status_code == 409 and "last county admin" in r.json()["detail"], "the last admin ending themself: 409")
    check(a.patch(f"/members/{mid}", json={"role": "review_lead"}).status_code == 409, "the last admin demoting themself: 409")
    check(a.patch(f"/members/{mid}", json={"role": "county_admin"}).status_code == 200, "(a change that keeps them admin is fine)")
    check(len(events(w.id["a"])) == n and a.get("/members").status_code == 200, "...the refusals changed nothing and wrote no activity")
    # a second admin by invitation
    e = address("adm")
    check(invite(a, e, "county_admin").status_code == 201 and accept_new(e, "Second Admin").status_code == 200, "invite and accept a second county admin")
    second = logged_in(e, PW, w.slug["a"])
    check(second.get("/members").status_code == 200, "...the second admin can manage members")
    check(a.patch(f"/members/{mid}", json={"role": "review_lead"}).status_code == 200 and a.get("/members").status_code == 403, "now the first may demote themself (200) and loses member.manage")
    check(second.post(f"/members/{member_id(second, e)}/end").status_code == 409, "the second admin is now the last: ending themself 409")
    check(second.patch(f"/members/{member_id(second, e)}", json={"role": "reviewer"}).status_code == 409, "...and demoting themself 409")
    check(second.post(f"/members/{mid}/end").status_code == 200, "...but they may end the first (now a review lead)")


def rate_limit(w):
    print("invitation rate limit")
    key = f"invite_rate:{w.id['b']}"
    r = auth.redis()
    r.delete(key)
    r.set(key, members.INVITE_LIMIT - 2)
    check(members.INVITE_LIMIT == 50 and members.INVITE_WINDOW == 3600, "the limit is 50 per hour per county")
    ok = [invite(w.badmin, address("rl")).status_code for _ in range(2)]
    over = invite(w.badmin, address("rl"))
    check(ok == [201, 201] and over.status_code == 429 and "Too many" in over.json()["detail"], f"the 51st invitation in the hour: 429 ({ok} then {over.status_code})")
    some = listing(w.badmin)["invitations"][0]["id"]
    check(w.badmin.post(f"/members/invitations/{some}/resend").status_code == 429, "a resend counts too: 429")
    check(0 < r.ttl(key) <= 3600, "the counter expires with the hour")
    rejected = scalar("select count(*) from invitations where jurisdiction_id = :j", j=w.id["b"])
    check(rejected == 2, "the refused ones left no invitation row")
    r.delete(key)


# ---------- 6. activity ----------

def activity_checks(w):
    print("activity")
    names = {e["event"] for e in events(w.id["a"]) if e["event"].startswith("member.")}
    check(names == {"member.invited", "member.invite_revoked", "member.joined", "member.role_changed", "member.ended"}, f"all five member events were written ({sorted(names)})")
    rows = [e for e in events(w.id["a"]) if e["event"].startswith("member.")]
    blob = json.dumps([e["payload"] for e in rows])
    secrets_seen = [t for _, p in captured for t in [p["context"]["link"].split("token=")[1]] if t in blob]
    check(not secrets_seen and "token" not in blob and "http" not in blob and "password" not in blob, "no payload holds a token, a link or a password")
    check(all(len(json.dumps(e["payload"])) < 400 for e in rows), "payloads are small")
    joined = [e for e in rows if e["event"] == "member.joined"]
    check(all(j["actor_user_id"] and j["payload"]["role"] and j["payload"]["email"] for j in joined), "member.joined names the joiner as actor, with role and email")


# ---------- 7. live ----------

def eml_text(path):
    message = message_from_bytes(path.read_bytes(), policy=email_policy.default)
    return message["Subject"] + "\n" + message.get_body(("plain",)).get_content()


def live():
    base = os.environ.get("T31_API", "http://host.docker.internal:8002")
    print(f"live ({base}, real worker)")
    mail_dir = Path("/code/cache/mail")
    origin = config.CORS_ORIGINS[0]
    admin = httpx.Client(base_url=base, headers={"Origin": origin, "X-Jurisdiction": "demo"}, timeout=20)
    r = admin.post("/auth/login", json={"email": os.environ["DEV_ADMIN_EMAIL"], "password": os.environ["DEV_ADMIN_PASSWORD"]})
    check(r.status_code == 200, "live: the dev admin logs in")
    e = address("live")
    r = admin.post("/members/invitations", json={"email": e, "role": "reviewer"})
    check(r.status_code == 201, "live: invite 201")
    end, mid = time.time() + 30, None
    while time.time() < end and mid is None:
        with owner.connect() as conn:
            found = conn.execute(text("select id from outbox where payload->>'to' = :t and payload->>'template' = 'invite' and status = 'sent'"), {"t": e}).scalar()
        if found and (mail_dir / f"{found}.eml").exists():
            mid = found
        else:
            time.sleep(0.5)
    check(mid is not None, "live: the worker wrote the invitation mail to cache/mail")
    live_ids.add(mid)
    eml = eml_text(mail_dir / f"{mid}.eml")
    check("Demo County" in eml and "reviewer" in eml and f"{config.APP_URL}/accept-invite?token=" in eml, "live: the mail names the county and role and has the accept link")
    token = re.search(r"accept-invite\?token=([\w-]+)", eml).group(1)
    after = scalar("select payload from outbox where id = :i", i=mid)
    check("context" not in after and after["to"] == e, "live: once sent, the outbox row no longer holds the link")
    pv = httpx.post(f"{base}/auth/invite/preview", json={"token": token})
    check(pv.status_code == 200 and pv.json()["county"] == "Demo County" and pv.json()["has_account"] is False, "live: preview")
    r = httpx.post(f"{base}/auth/invite/accept", json={"token": token, "name": "Live Invitee", "password": PW}, headers={"Origin": origin})
    check(r.status_code == 200 and r.json()["county"] == "demo", "live: accept")
    c = httpx.Client(base_url=base, headers={"Origin": origin, "X-Jurisdiction": "demo"}, timeout=20)
    check(c.post("/auth/login", json={"email": e, "password": PW}).status_code == 200, "live: the invited user logs in")
    acc = c.get("/me/access").json()
    check(acc["role"] == "reviewer" and acc["county"]["slug"] == "demo", "live: /me/access: reviewer in demo")
    check(c.get("/projects").status_code == 200 and c.get("/members").status_code == 403, "live: they can list projects, not members")
    check(httpx.post(f"{base}/auth/invite/accept", json={"token": token, "name": "Again", "password": PW}).status_code == 400, "live: the token works once")
    names = [m["email"] for m in admin.get("/members").json()["members"]]
    check(e in names, "live: the admin's member list shows the new reviewer")


# ---------- clean-up ----------

def cleanup(w):
    authkit.remove_users(owner)
    with owner.begin() as c:
        ids = [r[0] for r in c.execute(text("select id from outbox where payload->>'to' like :p"), {"p": "%" + DOMAIN})]
        c.execute(text("delete from outbox where payload->>'to' like :p"), {"p": "%" + DOMAIN})
        c.execute(text("delete from outbox where jurisdiction_id in (select id from jurisdictions where slug like 'inv-%')"))
        authkit.purge_events_of_users(c, "%" + DOMAIN)                                          # the platform audit rows (T1.4)
        authkit.purge_platform_events(c, "created_at >= :t and actor_user_id in (select id from users where email = :e)",
                                      t=started[0], e=os.environ.get("DEV_ADMIN_EMAIL", ""))     # the seeded admin's live logins
        c.execute(text("delete from users where email like :p"), {"p": "%" + DOMAIN})          # memberships and sessions cascade
        c.execute(text("delete from invitations where email like :p"), {"p": "%" + DOMAIN})      # (live part: the demo county)
        authkit.purge_activity(c, "payload->>'email' like :p", p="%" + DOMAIN)
        for j in (w.id.values() if w else []):
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            for t in ("support_grants", "invitations", "memberships", "findings", "versions", "projects"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
    for i in set(ids) | live_ids | {i for i, _ in captured}:
        (Path("/code/cache/mail") / f"{i}.eml").unlink(missing_ok=True)
    try:
        r = auth.redis()
        for pattern in ("invite_rate:*", "login_fail:*"):
            for key in r.scan_iter(pattern):
                r.delete(key)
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
    started.append(scalar("select now()"))
    try:
        w = build(suffix)
        catalog(w)
        who_may(w)
        invite_checks(w)
        accept_checks(w)
        outside_and_expiry(w)
        change_and_end(w)
        rate_limit(w)
        last_admin(w)
        activity_checks(w)
        if "--no-live" not in sys.argv:
            live()
    finally:
        outbox.add = real_add
        cleanup(w)
    left = (scalar("select count(*) from jurisdictions where slug like 'inv-%'") + scalar("select count(*) from users where email like '%@t31.invalid' or email like '%@authkit.invalid'")
            + scalar("select count(*) from invitations where email like '%@t31.invalid'") + scalar("select count(*) from outbox where payload->>'to' like '%@t31.invalid'")
            + scalar("select count(*) from activity where payload->>'email' like '%@t31.invalid'"))
    check(left == 0, "cleanup: counties, users, memberships, invitations, outbox rows and activity are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
