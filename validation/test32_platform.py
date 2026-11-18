"""T1.4 checks: the platform root, the platform audit log and support grants (app/platform_root.py, app/support.py, app/audit.py,
table `platform_events`, `support_grants`, `users.is_platform_root`). No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test32_platform.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up, ageing grants and clean-up; Redis
for the limiters). Creates two throwaway counties (A, B), users `*@authkit.invalid`, and, through the root API, counties `p32-*`;
removes everything at the end (users, memberships, invitations, grants, outbox rows, mail files, activity, platform audit rows,
limiter keys), also when a check fails.
1. Schema: the root flag cannot be set by the app role (column privileges), `platform_events` is append-only (privileges and
   trigger, purge only as the owner), `support_grants` (row-level security, window of at most 72 h, grantee must be a root, the app
   role can only set `revoked_at`), the usage function returns counts only (no names, no content).
2. /platform: 401 without a session, 404 for a logged-in user who is not a root (every route); a root creates a county (validation,
   duplicate 409), renames it, invites its first admin and later ones (platform actor in the county's activity, any time, never a
   root's email), the admin accepts; usage counts; the platform events of all of that.
3. Auth events: signup, login ok, failed login (the email hash only, no password), logout, forgot/reset, change password.
4. Support grants: a root with no grant gets the same 404 as a stranger on every county route (also with a membership row);
   only a county admin grants (1-72 h, a reason, to a root, not twice); under a grant: reads 200, writes 403, every request
   writes `support.accessed` (denied ones too, no query string, the application id when the path names it) and the county sees
   it; revoked, expired, not-yet-started: the same 404 again; one county's grant does not open another.
"""
import json
import os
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
from app import audit, auth, authz, config, outbox, platform_root  # noqa: E402
from app.db import Session, engine as app_engine, use_jurisdiction  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Document, Finding, Page, SubmittedFile, Version  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
captured = []        # (outbox id, payload) of every mail queued during the test: the links, which the worker scrubs once sent
SECRET = "SECRET-PROJECT-NAME"
PW = authkit.PASSWORD
DOMAIN = "@" + authkit.DOMAIN
NO_PROJECT = "no-such-project"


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
        c.execute(text(sql), params)


def refused(run, words):
    """True when `run()` fails with a database error whose text has one of `words`."""
    try:
        run()
    except DBAPIError as e:
        return any(w in str(e) for w in words)
    return False


def as_app(sql, **params):
    def go():
        with app_engine.begin() as c:
            c.execute(text(sql), params)
    return go


def as_owner(sql, **params):
    def go():
        with owner.begin() as c:
            c.execute(text(sql), params)
    return go


def events(event=None, **where):
    clause = "".join(f" and {k} = :{k}" for k in where)
    return rows("select * from platform_events where true" + (" and event = :event" if event else "") + clause + " order by created_at, id",
                **({"event": event} if event else {}), **where)


def accessed(county):
    return rows("select * from activity where jurisdiction_id = :j and event = 'support.accessed' order by created_at, id", j=county)


class World:
    """Counties A and B, a root, a root2, users of A and B, one application in each."""


def build(suffix):
    w = World()
    w.slug = {"a": f"p32-a-{suffix}", "b": f"p32-b-{suffix}"}
    w.id = {}
    with owner.begin() as c:
        for k, slug in w.slug.items():
            w.id[k] = str(uuid.uuid4())
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                      {"i": w.id[k], "n": f"Platform {k.upper()}", "s": slug})
    mk = authkit.new_user
    w.u = {"root": mk(owner, "root", name="Root Person", root=True), "root2": mk(owner, "root2", name="Root Two", root=True),
           "admin": mk(owner, "admin", name="County Admin"), "reviewer": mk(owner, "reviewer", name="A Reviewer"),
           "b_admin": mk(owner, "badmin", name="B Admin"), "stranger": mk(owner, "stranger", name="A Stranger")}
    authkit.add_membership(owner, w.u["admin"], w.id["a"], "county_admin")
    authkit.add_membership(owner, w.u["reviewer"], w.id["a"], "reviewer")
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    w.admin, w.badmin = w.u["admin"].client(w.slug["a"]), w.u["b_admin"].client(w.slug["b"])
    w.pa = w.admin.post("/projects", json={"name": f"{SECRET}-{suffix}", "jurisdiction": "x"}).json()["id"]
    w.pb = w.badmin.post("/projects", json={"name": "p32-B", "jurisdiction": "x"}).json()["id"]
    with use_jurisdiction(w.id["a"]), Session() as s:
        v = s.query(Version).filter_by(project_id=w.pa).one()
        f = SubmittedFile(project_id=w.pa, version_id=v.id, slot="drawings", name="x.pdf", sha256="9" * 64, size=1, status="blocked")
        s.add(f)
        s.flush()
        d = Document(project_id=w.pa, version_id=v.id, file_id=f.id, kind="drawing_set", first_page=1, last_page=1)
        s.add(d)
        s.flush()
        page = Page(project_id=w.pa, version_id=v.id, file_id=f.id, document_id=d.id, number=1, width=100.0, height=100.0)
        s.add(page)
        s.add(Finding(project_id=w.pa, version_id=v.id, agent="ag", agent_version="1", kind="t.k", severity="info", discipline="structural",
                      sentence="a finding", fingerprint="f"))
        s.commit()
        w.page, w.file, w.version = page.id, f.id, v.id
    return w


# ---------- 1. schema ----------

def schema(w):
    print("schema")
    check(scalar("select is_nullable from information_schema.columns where table_name='users' and column_name='is_platform_root'") == "NO"
          and scalar("select count(*) from users where is_platform_root and email like :p", p="%" + DOMAIN) == 2,
          "users.is_platform_root: not null, false by default (only the two test roots have it)")
    check(not scalar("select has_column_privilege('fyp_app','users','is_platform_root','UPDATE')")
          and not scalar("select has_column_privilege('fyp_app','users','is_platform_root','INSERT')")
          and scalar("select has_column_privilege('fyp_app','users','email','UPDATE')"),
          "fyp_app has no INSERT or UPDATE privilege on is_platform_root (it has them on the other columns)")
    check(refused(as_app("update users set is_platform_root = true where id = :i", i=w.u["stranger"].id), ["permission denied"]),
          "as fyp_app, making a user a root is refused by the database")
    check(refused(as_app("insert into users (id, email, name, password_hash, is_platform_root) values (gen_random_uuid()::text, 'x@y.invalid', 'x', 'x', true)"),
                  ["permission denied"]), "as fyp_app, inserting a user with the flag is refused")
    check(w.u["stranger"].client(w.slug["a"]).get("/auth/me").json()["is_platform_root"] is False
          and w.u["root"].client(w.slug["a"]).get("/auth/me").json()["is_platform_root"] is True, "/auth/me tells whether the user is a root")
    # platform_events: append-only
    row = "insert into platform_events (id, event) values (:i, 'test32.row')"
    as_app(row, i="p32-row-1")()
    check(scalar("select count(*) from platform_events where id = 'p32-row-1'") == 1, "fyp_app can add a platform event")
    check(refused(as_app("update platform_events set event = 'x' where id = 'p32-row-1'"), ["permission denied"]), "fyp_app cannot UPDATE platform_events")
    check(refused(as_app("delete from platform_events where id = 'p32-row-1'"), ["permission denied"]), "fyp_app cannot DELETE platform_events")
    check(refused(as_app("truncate platform_events"), ["permission denied"]), "fyp_app cannot TRUNCATE platform_events")
    check(refused(as_owner("update platform_events set event = 'x' where id = 'p32-row-1'"), ["append-only"]), "the owner cannot UPDATE (trigger)")
    check(refused(as_owner("delete from platform_events where id = 'p32-row-1'"), ["append-only"]), "the owner cannot DELETE without the purge setting (trigger)")
    check(refused(as_owner("truncate platform_events"), ["append-only"]), "the owner cannot TRUNCATE (trigger)")
    with owner.begin() as c:
        authkit.purge_platform_events(c, "id = 'p32-row-1'")
    check(scalar("select count(*) from platform_events where id = 'p32-row-1'") == 0, "the owner may DELETE inside a purge transaction (retention, clean-up)")
    check(scalar("select count(*) from information_schema.columns where table_name='platform_events' and column_name='jurisdiction_id'") == 0
          and not scalar("select relrowsecurity from pg_class where oid = 'public.platform_events'::regclass"), "platform_events is a platform table: no jurisdiction, no RLS")
    # support_grants
    check(scalar("select relrowsecurity and relforcerowsecurity from pg_class where oid = 'public.support_grants'::regclass")
          and scalar("select count(*) from pg_policies where tablename = 'support_grants'") == 1, "support_grants: row-level security enabled and forced, one policy")
    check(scalar("select has_column_privilege('fyp_app','support_grants','revoked_at','UPDATE')")
          and not scalar("select has_column_privilege('fyp_app','support_grants','ends_at','UPDATE')")
          and not scalar("select has_table_privilege('fyp_app','support_grants','DELETE')"),
          "fyp_app can set revoked_at on a grant, not change its window, not delete it")
    grant = ("insert into support_grants (id, jurisdiction_id, grantee_user_id, reason, starts_at, ends_at) "
             "values (:i, :j, :u, 'r', now(), now() + cast(:h as interval))")
    check(refused(as_owner(grant, i="g-1", j=w.id["a"], u=w.u["stranger"].id, h="1 hour"), ["platform root"]), "a grant to a user who is not a root is refused (trigger)")
    check(refused(as_owner(grant, i="g-2", j=w.id["a"], u=w.u["root"].id, h="73 hours"), ["ck_support_grants_window"]), "a window over 72 hours is refused (constraint)")
    check(refused(as_owner(grant, i="g-3", j=w.id["a"], u=w.u["root"].id, h="0 hours"), ["ck_support_grants_window"]), "an empty window is refused (constraint)")
    as_owner(grant, i="g-4", j=w.id["a"], u=w.u["root"].id, h="72 hours")()
    check(scalar("select count(*) from support_grants where id = 'g-4'") == 1, "a window of exactly 72 hours is allowed")
    with app_engine.begin() as c:           # row-level security: no county set, nothing visible
        check(c.execute(text("select count(*) from support_grants")).scalar() == 0, "fyp_app with no county set sees no grant")
    owner_sql("delete from support_grants where id = 'g-4'")
    # the usage function
    check(scalar("select has_function_privilege('fyp_app', 'platform_usage(text)', 'EXECUTE')")
          and not scalar("select has_function_privilege('public', 'platform_usage(text)', 'EXECUTE')"), "platform_usage: fyp_app may execute it, PUBLIC may not")
    check(scalar("select has_table_privilege('fyp_app','jurisdictions','INSERT')") is False
          and scalar("select prosecdef from pg_proc where proname = 'platform_create_jurisdiction'"), "fyp_app cannot write jurisdictions itself; only the definer function does")


# ---------- 2. /platform ----------

def platform_routes():
    return [r for r in platform_root.router.routes if isinstance(r, APIRoute)]


def route_path(route, county):
    path = route.path
    for name in route.param_convertors:
        path = path.replace("{" + name + "}", county)
    return path


def request(client, route, county, **kw):
    out = []
    for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
        out.append(client.request(method, route_path(route, county), **({"json": {}} if method != "GET" else {}), **kw))
    return out


def platform(w, outbox_ids):
    print("/platform")
    routes = platform_routes()
    check(len(routes) >= 6, f"the platform router has {len(routes)} routes")
    anon = TestClient(app, headers={"Origin": authkit.ORIGIN})
    plain = w.u["admin"].client(w.slug["a"])
    bad = [(m, r.path, x.status_code) for r in routes for m, x in zip(sorted(r.methods - {"HEAD", "OPTIONS"}), request(anon, r, w.id["a"])) if x.status_code != 401]
    check(not bad, f"no session: 401 on every /platform route ({bad[:3]})")
    bad = [(m, r.path, x.status_code, x.text[:60]) for r in routes for m, x in zip(sorted(r.methods - {"HEAD", "OPTIONS"}), request(plain, r, w.id["a"]))
           if (x.status_code, x.json()) != (404, {"detail": "Not found"})]
    check(not bad, f"a county admin (not a root): 404 on every /platform route ({bad[:3]})")
    bad = [(m, r.path, x.status_code) for r in routes for m, x in zip(sorted(r.methods - {"HEAD", "OPTIONS"}), request(w.u["stranger"].client("none"), r, w.id["a"])) if x.status_code != 404]
    check(not bad, "a user with no role anywhere: 404 on every /platform route")

    unverified = w.u["root"].client(verified=False)
    check(unverified.get("/platform/counties").json() == {"detail": "mfa_setup_required"} and unverified.get("/platform/counties").status_code == 403,
          "a root that has not passed the second factor (T1.8) gets 403 mfa_setup_required on /platform (authkit marks the other root sessions verified; test33 has the rest)")
    root = w.u["root"].client()
    listing = root.get("/platform/counties")
    check(listing.status_code == 200, "a root lists the counties")
    by = {c["slug"]: c for c in listing.json()}
    a, b = by[w.slug["a"]], by[w.slug["b"]]
    check(a["members"] == 2 and a["admins"] == 1 and a["projects"] == 1 and a["versions"] == 1 and a["pages"] == 1 and a["findings"] == 1
          and a["files"] == 1 and b["members"] == 1 and b["projects"] == 1 and b["pages"] == 0, "usage: counts per county (members, admins, applications, versions, pages, findings)")
    expected_keys = {"id", "slug", "name", "state", "created_at", "last_activity", "my_grant_until", "members", "admins", "projects", "versions", "files",
                     "pages", "findings", "llm_calls", "llm_tokens_in", "llm_tokens_out", "active_grants"}
    ok = set(a) == expected_keys and all(isinstance(a[k], int) for k in expected_keys - {"id", "slug", "name", "state", "created_at", "last_activity", "my_grant_until"})
    check(ok and SECRET not in listing.text and "p32-B" not in listing.text and a["last_activity"] is not None,
          "usage holds counts and times only: no application name or any content")
    # create
    new = f"p32-{w.slug['a'][-6:]}-new"
    r = root.post("/platform/counties", json={"slug": new, "name": "  Brand New County ", "state": "tx"})
    check(r.status_code == 201 and r.json()["slug"] == new and r.json()["name"] == "Brand New County" and r.json()["state"] == "TX", "create a county")
    w.new = r.json()["id"]
    check(scalar("select count(*) from jurisdictions where id = :i and slug = :s", i=w.new, s=new) == 1, "...it is in jurisdictions")
    check(root.post("/platform/counties", json={"slug": new, "name": "Again"}).status_code == 409, "the same short name again: 409")
    for slug, why in (("Bad Slug", "spaces and capitals"), ("a", "too short"), ("-x-", "dashes at the ends"), ("x" * 61, "too long"), ("a/b", "slash")):
        check(root.post("/platform/counties", json={"slug": slug, "name": "N"}).status_code == 422, f"short name refused: {slug[:12]!r} ({why})")
    check(root.post("/platform/counties", json={"slug": "p32-ok-name", "name": " "}).status_code == 422, "an empty name is refused")
    check(root.post("/platform/counties", json={"slug": "p32-ok-name", "name": "N", "state": "Texas"}).status_code == 422, "a state of more than two letters is refused")
    ev = events("jurisdiction.created", actor_user_id=w.u["root"].id)
    check(len(ev) == 1 and ev[0]["target"] == f"jurisdiction:{w.new}" and ev[0]["payload"]["slug"] == new and ev[0]["ip"], "platform event jurisdiction.created (actor, target, ip)")
    # update
    r = root.patch(f"/platform/counties/{w.new}", json={"name": "Renamed County"})
    check(r.status_code == 200 and r.json()["name"] == "Renamed County" and r.json()["state"] == "TX", "rename a county")
    check(root.patch(f"/platform/counties/{w.new}", json={}).status_code == 422 and root.patch(f"/platform/counties/{uuid.uuid4()}", json={"name": "x"}).status_code == 404,
          "an empty change is 422, an unknown county 404")
    check(len(events("jurisdiction.updated", actor_user_id=w.u["root"].id)) == 1, "platform event jurisdiction.updated")
    # the first admin
    email = f"first-{uuid.uuid4().hex[:8]}{DOMAIN}"
    r = root.post(f"/platform/counties/{w.new}/admins", json={"email": email})
    check(r.status_code == 201 and r.json()["role"] == "county_admin" and r.json()["email"] == email, "invite the county's first admin")
    mail = [(i, p) for i, p in captured if p["to"] == email and p["template"] == "invite"]
    check(len(mail) == 1 and mail[0][1]["context"]["county"] == "Renamed County" and "county admin" in mail[0][1]["context"]["role"], "...the mail names the county and the role")
    outbox_ids.add(mail[0][0])
    act = rows("select * from activity where jurisdiction_id = :j and event = 'member.invited'", j=w.new)
    check(len(act) == 1 and act[0]["actor_kind"] == "platform" and act[0]["actor_user_id"] == w.u["root"].id, "...the county's activity says the platform did it (actor_kind platform)")
    pe = events("admin.invited", actor_user_id=w.u["root"].id)
    check(len(pe) == 1 and pe[0]["payload"] == {"email": email} and pe[0]["target"] == f"jurisdiction:{w.new}", "...and platform event admin.invited")
    first_token = [p for i, p in captured if p["to"] == email and p["template"] == "invite"][-1]["context"]["link"].split("token=")[1]
    r2 = root.post(f"/platform/counties/{w.new}/admins", json={"email": email})
    check(r2.status_code == 201 and scalar("select count(*) from invitations where jurisdiction_id = :j and revoked_at is null and accepted_at is null", j=w.new) == 1,
          "inviting again before it is accepted replaces the pending invitation")
    token = [p for i, p in captured if p["to"] == email and p["template"] == "invite"][-1]["context"]["link"].split("token=")[1]
    outbox_ids.update(i for i, p in captured if p["to"] == email)
    stranger = TestClient(app, headers={"Origin": authkit.ORIGIN})
    check(stranger.post("/auth/invite/accept", json={"token": first_token, "name": "First Admin", "password": PW}).status_code == 400, "the replaced invitation's link no longer works")
    accept = stranger.post("/auth/invite/accept", json={"token": token, "name": "First Admin", "password": PW})
    check(accept.status_code == 200 and accept.json()["role"] == "county_admin" and accept.json()["county"] == new, "the first admin accepts: a county admin")
    uid = scalar("select id from users where email = :e", e=email)
    pe = events("invite.accepted", actor_user_id=uid)
    check(len(pe) == 1 and pe[0]["target"] == f"jurisdiction:{w.new}" and pe[0]["payload"] == {"role": "county_admin", "new_account": True}, "platform event invite.accepted (the joiner is the actor)")
    first = authkit.client_as(email, PW, new)
    check(first.get("/members").status_code == 200 and first.get("/me/access").json()["role"] == "county_admin", "the first admin signs in to the new county and manages members")
    # since T2.1 (founders): the root may invite a county admin at any time, also when the county has one
    again = root.post(f"/platform/counties/{w.new}/admins", json={"email": f"x-{email}"})
    check(again.status_code == 201 and again.json()["role"] == "county_admin", "a county that already has an admin: the root can invite another (201)")
    older = root.post(f"/platform/counties/{w.id['a']}/admins", json={"email": f"x2-{email}"})
    check(older.status_code == 201, "the same for an older county that has an admin")
    outbox_ids.update(i for i, p in captured if p["to"] in (f"x-{email}", f"x2-{email}"))
    check(len(rows("select * from activity where jurisdiction_id = :j and event = 'member.invited' and actor_kind = 'platform'", j=w.id["a"])) == 1
          and len(events("admin.invited", actor_user_id=w.u["root"].id)) == 4, "...logged in the county's activity (platform) and as admin.invited")
    check(root.post(f"/platform/counties/{uuid.uuid4()}/admins", json={"email": email}).status_code == 404, "an unknown county: 404")
    # no admin yet, and a root's own email
    other = root.post("/platform/counties", json={"slug": f"p32-{w.slug['a'][-6:]}-two", "name": "Two"}).json()["id"]
    w.two = other
    r = root.post(f"/platform/counties/{other}/admins", json={"email": w.u["root2"].email})
    check(r.status_code == 409 and "platform account" in r.json()["detail"], "a root's email cannot be invited into a county (409)")
    check(root.post(f"/platform/counties/{other}/admins", json={"email": "not an email"}).status_code == 422, "an invalid email: 422")
    token2 = "p32-token-" + uuid.uuid4().hex
    owner_sql("insert into invitations (id, jurisdiction_id, email, role, token_hash, valid_until) values (:i, :j, :e, 'county_admin', :h, now() + interval '1 day')",
              i=str(uuid.uuid4()), j=other, e=w.u["root2"].email, h=auth.digest(token2))
    login2 = w.u["root2"].client()
    r = login2.post("/auth/invite/accept", json={"token": token2})
    check(r.status_code == 409 and scalar("select count(*) from memberships where user_id = :u", u=w.u["root2"].id) == 0,
          "a root accepting an invitation (made by hand): 409, no membership")
    # events list
    page = root.get("/platform/events?limit=5")
    check(page.status_code == 200 and len(page.json()["items"]) == 5 and page.json()["total"] >= 5, "GET /platform/events lists the audit log")
    check(page.json()["items"][0]["created_at"] >= page.json()["items"][-1]["created_at"], "...newest first")
    check(root.get("/platform/events?limit=0").status_code == 422, "...with a limit of at least 1")
    # a root has no role in any county by being root
    owner_sql("insert into memberships (id, jurisdiction_id, user_id, role, limits) values (:i, :j, :u, 'county_admin', '{}')",
              i=str(uuid.uuid4()), j=w.id["b"], u=w.u["root2"].id)
    r = w.u["root2"].client(w.slug["b"]).get("/projects")
    check(r.status_code == 404, "a root with a membership row in a county still has no access without a grant (root is never a member by being root)")
    owner_sql("delete from memberships where user_id = :u", u=w.u["root2"].id)


# ---------- 3. auth events ----------

def auth_events(w, outbox_ids):
    print("auth events in the platform audit log")
    email = f"s32-{uuid.uuid4().hex[:8]}{DOMAIN}"
    c = TestClient(app, headers={"Origin": authkit.ORIGIN})
    check(c.post("/auth/signup", json={"email": email, "name": "Signer", "password": PW}).status_code == 202, "signup")
    uid = scalar("select id from users where email = :e", e=email)
    ev = events("signup", actor_user_id=uid)
    check(uid and len(ev) == 1 and ev[0]["ip"], "platform event signup (actor = the new user)")
    c.post("/auth/signup", json={"email": email, "name": "Signer", "password": PW})
    check(len(events("signup", actor_user_id=uid)) == 1, "a second signup of the same email adds no event (no account was made)")
    check(c.post("/auth/login", json={"email": email, "password": "the wrong passphrase 99"}).status_code == 401, "a wrong password: 401")
    bad = events("login.failed", actor_user_id=uid)
    check(len(bad) == 1 and bad[0]["payload"] == {"email_hash": audit.email_hash(email)}, "platform event login.failed: the email's sha256 only")
    ghost = f"ghost-{uuid.uuid4().hex[:8]}{DOMAIN}"
    check(c.post("/auth/login", json={"email": ghost, "password": "the wrong passphrase 99"}).status_code == 401, "an unknown email: the same 401")
    g = [e for e in events("login.failed") if e["payload"].get("email_hash") == audit.email_hash(ghost)]
    check(len(g) == 1 and g[0]["actor_user_id"] is None, "...and an event with no actor")
    blob = json.dumps([dict(e, created_at=str(e["created_at"])) for e in events()], default=str)
    check(ghost not in blob and email not in blob.replace(w.u["root"].email, "") and "wrong passphrase" not in blob and PW not in blob,
          "no password and no plain email in any failed-login event")
    check(c.post("/auth/login", json={"email": email, "password": PW}).status_code == 200, "login")
    check(len(events("login.ok", actor_user_id=uid)) == 1, "platform event login.ok")
    new_pw = "another long passphrase 77"
    check(c.post("/auth/password/change", json={"current_password": PW, "new_password": new_pw}).status_code == 200, "change the password")
    check(len(events("password.changed", actor_user_id=uid)) == 1, "platform event password.changed")
    check(c.post("/auth/logout").status_code == 204, "logout")
    check(len(events("logout", actor_user_id=uid)) == 1, "platform event logout")
    check(TestClient(app).post("/auth/logout").status_code == 204 and len(events("logout", actor_user_id=uid)) == 1, "a logout with no session adds no event")
    check(c.post("/auth/password/forgot", json={"email": email}).status_code == 202, "forgot password")
    mails = [(i, p) for i, p in captured if p["to"] == email and p["template"] == "password_reset"]
    outbox_ids.update(i for i, p in captured if p["to"] == email)
    token = mails[-1][1]["context"]["link"].split("token=")[1]
    check(c.post("/auth/password/reset", json={"token": token, "password": "a third long passphrase 55"}).status_code == 200, "reset the password")
    check(len(events("password.reset", actor_user_id=uid)) == 1, "platform event password.reset")
    mine = [e for e in events() if e["actor_user_id"] == uid]
    check(all(e["ip"] == "testclient" and len(json.dumps(e["payload"])) < 200 for e in mine), "each carries the client address and a small payload")


# ---------- 4. support grants ----------

CASES_GET = ["{p}/slots", "/projects", "{p}", "{p}/versions", "{p}/findings", "{p}/pages", "{p}/corrections", "{p}/activity", "{p}/intake",
             "{p}/search?q=secretterm", "/pages/{page}", "/me/access"]


def support(w, outbox_ids):
    print("support grants")
    root = w.u["root"].client(w.slug["a"])
    stranger = w.u["stranger"].client(w.slug["a"])
    p = f"/projects/{w.pa}"
    # no grant: identical to a stranger
    r0, s0 = root.get("/projects"), stranger.get("/projects")
    check(r0.status_code == 404 and (r0.status_code, r0.json()) == (s0.status_code, s0.json()), "a root with no grant gets the stranger's 404 (same body)")
    routes = [r for r in app.routes if isinstance(r, APIRoute) and r.path != "/health"]
    bad = []
    for r in routes:
        path = r.path.replace("{project_id}", w.pa).replace("{file_id}", w.file).replace("{page_id}", w.page).replace("{document_id}", "x") \
            .replace("{correction_id}", "x").replace("{job_id}", "x").replace("{invitation_id}", "x").replace("{membership_id}", "x").replace("{grant_id}", "x")
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            x = root.request(m, path, **({"json": {}} if m != "GET" else {}))
            if (x.status_code, x.json()) != (404, {"detail": "Unknown jurisdiction"}):
                bad.append((m, r.path, x.status_code))
    check(len(routes) >= 40 and not bad, f"root, no grant: 404 on all {len(routes)} county routes ({bad[:3]})")
    check(not accessed(w.id["a"]), "...and nothing is written to the county's activity")

    # who grants
    body = {"grantee_email": w.u["root"].email, "hours": 2, "reason": "Debugging extraction for ticket 42"}
    reviewer = w.u["reviewer"].client(w.slug["a"])
    check(reviewer.post("/support/grants", json=body).status_code == 403 and reviewer.get("/support/grants").status_code == 403
          and reviewer.get("/support/log").status_code == 403, "a reviewer cannot grant, list or read the log (403)")
    check(root.post("/support/grants", json=body).status_code == 404, "the root cannot grant itself access (no role in the county: 404)")
    for bad_body, why in (({**body, "hours": 0}, "0 hours"), ({**body, "hours": 73}, "73 hours"), ({**body, "hours": -1}, "negative"), ({**body, "hours": "x"}, "not a number"),
                          ({**body, "reason": "  "}, "no reason"), ({**body, "reason": "r" * 501}, "reason too long"),
                          ({**body, "grantee_email": w.u["reviewer"].email}, "grantee is not a root"), ({**body, "grantee_email": "nobody@nowhere.invalid"}, "unknown grantee"),
                          ({**body, "grantee_email": "nope"}, "not an email")):
        r = w.admin.post("/support/grants", json=bad_body)
        check(r.status_code == 422, f"grant refused: {why}")
    check(w.admin.post("/support/grants", json={**body, "grantee_email": w.u["reviewer"].email}).json() == w.admin.post("/support/grants", json={**body, "grantee_email": "nobody@nowhere.invalid"}).json(),
          "a non-root and an unknown email get the same answer")
    owner_sql("update users set disabled_at = now() where id = :u", u=w.u["root2"].id)
    check(w.admin.post("/support/grants", json={**body, "grantee_email": w.u["root2"].email}).status_code == 422, "a disabled root cannot be granted")
    owner_sql("update users set disabled_at = null where id = :u", u=w.u["root2"].id)
    check(scalar("select count(*) from support_grants where jurisdiction_id = :j", j=w.id["a"]) == 0, "...none of those made a grant")

    # create, list
    r = w.admin.post("/support/grants", json=body)
    check(r.status_code == 201 and r.json()["status"] == "active" and r.json()["granted_by"] == "County Admin" and r.json()["grantee_email"] == w.u["root"].email,
          "a county admin grants a root support access for 2 hours")
    g1 = r.json()
    hours = scalar("select extract(epoch from ends_at - starts_at) / 3600 from support_grants where id = :i", i=g1["id"])
    check(float(hours) == 2.0, "...the window is 2 hours, from the database clock")
    check(w.admin.post("/support/grants", json=body).status_code == 409, "a second active grant to the same root: 409")
    act = rows("select * from activity where jurisdiction_id = :j and event = 'support.granted'", j=w.id["a"])
    check(len(act) == 1 and act[0]["actor_user_id"] == w.u["admin"].id and act[0]["actor_kind"] == "user" and act[0]["payload"]["hours"] == 2
          and "ticket 42" in act[0]["payload"]["reason"], "activity support.granted: the admin, the hours and the reason")
    check(w.badmin.get("/support/grants").json() == [] and w.badmin.post(f"/support/grants/{g1['id']}/revoke").status_code == 404,
          "another county's admin sees no grant of A and cannot revoke it (404)")

    # under a grant: without the second factor nothing opens and nothing is logged
    raw = w.u["root"].client(w.slug["a"], verified=False)
    check(raw.get("/projects").status_code == 403 and raw.get("/projects").json() == {"detail": "mfa_setup_required"} and not accessed(w.id["a"]),
          "a root session without the second factor gets 403 on a county route even under a grant, and nothing is logged")
    # under a grant: reads
    before = len(accessed(w.id["a"]))
    wrong = []
    for path in CASES_GET:
        n = len(accessed(w.id["a"]))
        r = root.get(path.replace("{p}", p).replace("{page}", w.page))
        if r.status_code != 200 or len(accessed(w.id["a"])) != n + 1:
            wrong.append((path, r.status_code))
    check(not wrong, f"under a grant: {len(CASES_GET)} read requests answer 200 and each writes exactly one support.accessed row ({wrong})")
    me = root.get("/me/access").json()
    check(me["role"] == "support" and me["actions"] == sorted(authz.PERMISSIONS["support"]) and "member.manage" not in me["actions"]
          and "support.manage" not in me["actions"] and me["county"]["slug"] == w.slug["a"], "/me/access: role support, read-only actions")
    check(root.get(f"{p}").json()["name"].startswith(SECRET) and len(root.get(f"{p}/findings").json()) == 1 and len(root.get("/projects").json()) == 1,
          "the root reads the county's applications and findings")
    rows_a = accessed(w.id["a"])
    mine = [r for r in rows_a if r["payload"]["path"].endswith("/pages") and r["payload"]["path"].startswith("/projects/")][0]
    check(mine["actor_kind"] == "support" and mine["actor_user_id"] == w.u["root"].id and mine["project_id"] == w.pa and mine["target_type"] == "grant"
          and mine["target_id"] == g1["id"] and mine["payload"] == {"method": "GET", "path": f"{p}/pages", "grant": g1["id"]}, "the row: support actor, application, grant id, method and path")
    by_page = [r for r in rows_a if r["payload"]["path"] == f"/pages/{w.page}"]
    check(by_page and by_page[0]["project_id"] == w.pa, "a path naming a page records the page's application")
    check(all("secretterm" not in json.dumps(r["payload"]) and "?" not in r["payload"]["path"] for r in rows_a), "no query string in a support.accessed row")
    check(any(r["payload"]["path"] == "/me/access" and r["project_id"] is None for r in rows_a), "a path naming no application has none")
    # writes: 403, and logged
    writes = [("post", "/projects", {"json": {"name": "x", "jurisdiction": "x"}}), ("patch", p, {"json": {"scope": "x"}}), ("post", f"{p}/versions", {}),
              ("post", f"{p}/files", {"data": {"slot": "drawings"}, "files": {"file": ("x.txt", b"not a pdf", "text/plain")}}), ("delete", f"/files/{w.file}", {}),
              ("post", f"{p}/extract", {}), ("post", f"{p}/corrections", {"json": {"target": "facts", "row_id": "n", "field": "value_text", "new_value": "1"}}),
              ("get", "/members", {}), ("post", "/members/invitations", {"json": {"email": "x@y.invalid", "role": "reviewer"}}),
              ("get", "/support/grants", {}), ("post", "/support/grants", {"json": body}), ("get", "/support/log", {}),
              ("post", f"/support/grants/{g1['id']}/revoke", {})]
    wrong, n_before = [], len(accessed(w.id["a"]))
    for method, path, kw in writes:
        r = getattr(root, method)(path, **kw)
        if r.status_code != 403:
            wrong.append((method, path, r.status_code))
    check(not wrong, f"under a grant: {len(writes)} writes and county-admin requests are refused with 403 ({wrong})")
    check(len(accessed(w.id["a"])) == n_before + len(writes), "...and every one of them was logged too")
    check(scalar("select count(*) from projects where jurisdiction_id = :j", j=w.id["a"]) == 1 and scalar("select count(*) from support_grants where jurisdiction_id = :j", j=w.id["a"]) == 1
          and not scalar("select revoked_at from support_grants where id = :i", i=g1["id"]), "...and nothing changed")
    check(root.get(f"/projects/{w.pb}").status_code == 404 and root.get(f"/projects/{uuid.uuid4()}").status_code == 404,
          "under A's grant, B's application and unknown ids are 404")
    other = w.u["root"].client(w.slug["b"])
    check(other.get("/projects").status_code == 404 and other.get("/projects").json() == {"detail": "Unknown jurisdiction"}, "A's grant does not open county B (the same 404)")
    check(not accessed(w.id["b"]), "...and county B's activity has no support row")
    unknown = w.u["root"].client("no-such-county-" + uuid.uuid4().hex[:6]).get("/projects")
    check(unknown.status_code == 404 and unknown.json() == {"detail": "Unknown jurisdiction"}, "an unknown county: the same 404")
    check(w.u["root2"].client(w.slug["a"]).get("/projects").status_code == 404, "another root without a grant: 404")
    # the county sees it
    items = w.admin.get(f"{p}/activity?limit=200").json()["items"]
    sup = [i for i in items if i["event"] == "support.accessed"]
    check(len(sup) >= 8 and all(i["actor_kind"] == "support" and i["actor_name"] == "Root Person" for i in sup), "the county admin sees the visits in the application's activity, named")
    log = w.admin.get("/support/log?limit=200").json()
    kinds = {i["event"] for i in log["items"]}
    check(log["total"] == len(accessed(w.id["a"])) + 1 and kinds == {"support.accessed", "support.granted"}, "GET /support/log: every visit and the grant, county-wide")
    lst = w.admin.get("/support/grants").json()
    check(len(lst) == 1 and lst[0]["uses"] == len(accessed(w.id["a"])) and lst[0]["last_used_at"] is not None and lst[0]["reason"] == body["reason"],
          "GET /support/grants: the grant with its use count and last use")
    usage = {c["slug"]: c for c in w.u["root"].client().get("/platform/counties").json()}
    check(usage[w.slug["a"]]["my_grant_until"] is not None and usage[w.slug["a"]]["active_grants"] == 1 and usage[w.slug["b"]]["my_grant_until"] is None,
          "/platform/counties: the root sees its own grant window and the number of active grants")
    gl = w.u["root"].client().get(f"/platform/counties/{w.id['a']}/grants").json()
    check(len(gl) == 1 and gl[0]["id"] == g1["id"] and set(gl[0]) == {"id", "grantee_name", "grantee_email", "granted_by", "reason", "starts_at", "ends_at", "revoked_at",
                                                                    "created_at", "status", "uses", "last_used_at"}, "/platform/counties/<id>/grants: grant metadata for the root, no county data")

    # revoke
    r = reviewer.post(f"/support/grants/{g1['id']}/revoke")
    check(r.status_code == 403, "a reviewer cannot revoke (403)")
    n = len(accessed(w.id["a"]))
    r = w.admin.post(f"/support/grants/{g1['id']}/revoke")
    check(r.status_code == 200 and r.json()["status"] == "revoked", "the admin revokes the grant")
    after = root.get("/projects")
    check((after.status_code, after.json()) == (r0.status_code, r0.json()) and len(accessed(w.id["a"])) == n, "revoked: the root gets the same 404 as before any grant, and nothing is logged")
    check(w.admin.post(f"/support/grants/{g1['id']}/revoke").status_code == 409 and w.admin.post(f"/support/grants/{uuid.uuid4()}/revoke").status_code == 404,
          "revoking twice: 409; an unknown grant: 404")
    check(len(rows("select * from activity where jurisdiction_id = :j and event = 'support.revoked'", j=w.id["a"])) == 1, "activity support.revoked")
    # expired
    g2 = w.admin.post("/support/grants", json=body).json()
    check(root.get("/projects").status_code == 200, "a new grant after the revoke works")
    owner_sql("update support_grants set starts_at = now() - interval '3 hours', ends_at = now() - interval '1 hour' where id = :i", i=g2["id"])
    after = root.get("/projects")
    check((after.status_code, after.json()) == (r0.status_code, r0.json()), "expired: the same 404")
    check([g["status"] for g in w.admin.get("/support/grants").json()][:1] == ["expired"] and w.admin.post(f"/support/grants/{g2['id']}/revoke").status_code == 409, "...listed as expired and cannot be revoked")
    # not yet started
    g3 = w.admin.post("/support/grants", json=body).json()
    owner_sql("update support_grants set starts_at = now() + interval '1 hour', ends_at = now() + interval '3 hours' where id = :i", i=g3["id"])
    check(root.get("/projects").status_code == 404, "a grant that has not started yet gives no access")
    owner_sql("delete from support_grants where id = :i", i=g3["id"])
    # 72 hours
    big = w.admin.post("/support/grants", json={**body, "hours": 72})
    check(big.status_code == 201 and float(scalar("select extract(epoch from ends_at - starts_at) / 3600 from support_grants where id = :i", i=big.json()["id"])) == 72.0,
          "72 hours is the longest grant and is accepted")
    check(root.get("/projects").status_code == 200, "...and it works")
    check(root.post("/projects", json={"name": "x", "jurisdiction": "x"}).status_code == 403, "...read only")
    w.admin.post(f"/support/grants/{big.json()['id']}/revoke")
    check(root.get("/projects").status_code == 404, "...and ends when revoked")
    # a root who is also disabled: no session at all
    owner_sql("update users set disabled_at = now() where id = :u", u=w.u["root"].id)
    check(root.get("/projects").status_code == 401, "a disabled root: 401 at once")
    owner_sql("update users set disabled_at = null where id = :u", u=w.u["root"].id)
    # a grant outlives nothing: it is county data
    check(len(accessed(w.id["b"])) == 0 and scalar("select count(*) from activity where jurisdiction_id = :j and actor_kind = 'support'", j=w.id["b"]) == 0, "county B never saw a support row")


# ---------- clean-up ----------

def cleanup(w, outbox_ids):
    with owner.begin() as c:
        ids = [r[0] for r in c.execute(text("select id from jurisdictions where slug like 'p32-%'"))]
        outbox_ids.update(r[0] for r in c.execute(text("select id from outbox where payload->>'to' like :p or jurisdiction_id = any(:j)"),
                                                  {"p": "%" + DOMAIN, "j": ids}))
        c.execute(text("delete from outbox where payload->>'to' like :p or jurisdiction_id = any(:j)"), {"p": "%" + DOMAIN, "j": ids})
        authkit.purge_events_of_users(c, "%" + DOMAIN)
        authkit.purge_platform_events(c, "target = any(:t)", t=[f"jurisdiction:{i}" for i in ids])
    authkit.remove_users(owner)
    with owner.begin() as c:
        for j in ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            for t in ("support_grants", "invitations", "memberships", "findings", "pages", "documents", "files", "versions", "projects"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
    for i in outbox_ids | {i for i, _ in captured}:
        (Path("/code/cache/mail") / f"{i}.eml").unlink(missing_ok=True)
    try:
        r = auth.redis()
        for pattern in ("login_fail:*", "mail_rate:*", "invite_rate:*"):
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
    outbox_ids, w = set(), None
    try:
        try:                                    # the limiters count the test clients (address "testclient"): start from zero
            r = auth.redis()
            for pattern in ("login_fail:*", "mail_rate:*", "invite_rate:*"):
                for key in r.scan_iter(pattern):
                    r.delete(key)
        except Exception:
            pass
        w = build(suffix)
        schema(w)
        platform(w, outbox_ids)
        auth_events(w, outbox_ids)
        support(w, outbox_ids)
    finally:
        outbox.add = real_add
        cleanup(w, outbox_ids)
    left = (scalar("select count(*) from jurisdictions where slug like 'p32-%'") + scalar("select count(*) from users where email like :p", p="%" + DOMAIN)
            + scalar("select count(*) from outbox where payload->>'to' like :p", p="%" + DOMAIN)
            + scalar("select count(*) from platform_events where ip = 'testclient' or event = 'test32.row'")
            + scalar("select count(*) from activity where actor_kind in ('support', 'platform') and jurisdiction_id not in (select id from jurisdictions where slug = 'demo')"))
    check(left == 0, "cleanup: counties, users, grants, outbox rows, activity and platform audit rows of the test are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
