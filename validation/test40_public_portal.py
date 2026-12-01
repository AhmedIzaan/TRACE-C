"""T3.1 / T3.2 checks: the public county pages' data and the caller's counties (`backend/app/portal.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test40_public_portal.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Needs the worker (for the live
sign-up mail). Creates three throwaway counties (A: open, with branding, a logo and four permit types; B: branding only, no permit type; C: a
second staff county whose only permit type is a draft) and removes everything at the end.
1. Public data: no login needed; branding and contact; only ACTIVE permit types with a PUBLISHED version; the published version's slots (not a
   draft's) with `required` / `conditional` + reason in words / `optional`; description and form section titles; one type by key; an edit shows
   after it is published, a type that is switched off disappears and comes back.
2. Nothing else: a county with applications, members and answers leaks none of them (exact key sets; searched for every private string).
3. Not open: unknown, malformed, empty (no permit type) and draft-only counties all answer the same 404 on every endpoint, including the logo.
4. The logo: served with its type and `nosniff` to everyone; 404 without one.
5. Rate limit: per address, 429 with Retry-After over the limit, another address is not affected, the limit is per minute window.
6. `/me/counties`: staff in two counties, a county admin, an applicant (owns an application), a user with a role nowhere, an ended and an expired
   membership, a platform root (every county, with its grant), a root without the second factor (403), no session (401).
7. Sign-up: the account gets no role in any county (no membership, no county answers it, `/me/counties` is empty), the verification mail's link
   carries the county, a bad county hint is ignored; a platform-reserved short name cannot be used for a county.
"""
import io
import json
import re
import sys
import time
import uuid
from email import message_from_bytes, policy as email_policy
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import auth, config, portal, storage  # noqa: E402
from app.main import app  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
ORIGIN = authkit.ORIGIN
PASSWORD = "a long throwaway passphrase 42"


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def rows(sql, **params):
    with owner.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings()]


def png(side=32, color=180):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, side, side), False)
    pix.clear_with(color)
    return pix.tobytes("png")


def reset_rate():
    r = auth.redis()
    for pattern in ("public_rate:*", "mail_rate:*", "login_fail:*"):
        for key in r.scan_iter(pattern):
            r.delete(key)


class World:
    """Counties a, b, c; users; strings that must never appear on a public page."""


def anon():
    """A client with no session and no county header, like a visitor."""
    return TestClient(app)


# ---------- set-up ----------

def make_world(suffix):
    """The three counties (rows only), so that clean-up finds them even if the set-up below fails half way."""
    w = World()
    w.slug = {k: f"p40-{k}-{suffix}" for k in "abc"}
    w.id = {k: str(uuid.uuid4()) for k in "abc"}
    with owner.begin() as c:
        for k in "abc":
            c.execute(text("insert into jurisdictions (id, name, slug, state, settings, adopted_codes) values (:i, :n, :s, 'TX', '{}', '{}')"),
                      {"i": w.id[k], "n": f"Portal {k.upper()} County", "s": w.slug[k]})
    return w


def build(w, suffix):
    mk = authkit.new_user
    w.u = {n: mk(owner, n, name=f"Name {n}") for n in ("admin", "multi", "admin_c", "applicant", "dual", "nobody", "ended", "expired")}
    w.u["root"] = mk(owner, "root", name="Name root", root=True)
    am = authkit.add_membership
    am(owner, w.u["admin"], w.id["a"], "county_admin")
    am(owner, w.u["multi"], w.id["a"], "reviewer")
    am(owner, w.u["multi"], w.id["c"], "review_lead")
    am(owner, w.u["dual"], w.id["a"], "reviewer")
    am(owner, w.u["admin_c"], w.id["c"], "county_admin")
    am(owner, w.u["ended"], w.id["a"], "reviewer")
    am(owner, w.u["expired"], w.id["a"], "outside_reviewer", {"applications": [], "disciplines": ["structural"]})
    with owner.begin() as c:
        c.execute(text("update memberships set ended_at = now() where user_id = :u"), {"u": w.u["ended"].id})
        c.execute(text("update memberships set created_at = now() - interval '3 days', expires_at = now() - interval '1 day' where user_id = :u"), {"u": w.u["expired"].id})
    w.admin = w.u["admin"].client(w.slug["a"])
    w.admin_c = w.u["admin_c"].client(w.slug["c"])

    # County A: four permit types from the starter templates: two published, one only a draft, one published then switched off.
    for key in ("commercial_building", "house"):
        assert w.admin.post("/permit-types", json={"template": key}).status_code == 201
        assert w.admin.post(f"/permit-types/{key}/publish").status_code == 200
    assert w.admin.post("/permit-types", json={"template": "house", "key": "draft_only", "name": "Draft only type"}).status_code == 201
    assert w.admin.post("/permit-types", json={"template": "house", "key": "retired", "name": "Retired type"}).status_code == 201
    assert w.admin.post("/permit-types/retired/publish").status_code == 200
    assert w.admin.patch("/permit-types/retired", json={"active": False}).status_code == 200
    # Settings and a logo.
    branding = {"display_name": "Portal A Building Division", "primary_color": "#0043ce", "contact_email": "permits@portal-a.example.invalid",
                "contact_phone": "(555) 010-0140", "address": "1 Example Way, Testville"}
    assert w.admin.put("/settings", json={"content": {"branding": branding}}).status_code == 200
    r = w.admin.post("/settings/logo", files={"file": ("logo.png", png(), "image/png")})
    assert r.status_code == 200, r.text
    w.logo_sha = r.json()["content"]["branding"]["logo"]["sha256"]
    w.branding = branding
    # County B: branding, no permit type. County C: a permit type that is only a draft.
    assert w.admin_c.post("/permit-types", json={"template": "house"}).status_code == 201
    # Application data, members and answers in A: strings that must not appear on any public page.
    w.secret = {"name": f"LEAK-PROJECT-{suffix}", "address": f"{suffix} Secret Street", "scope": f"leak scope {suffix}"}
    r = w.admin.post("/projects", json={"name": w.secret["name"], "jurisdiction": "x", "address": w.secret["address"], "scope": w.secret["scope"],
                                        "permit_type": "commercial_building",
                                        "answers": {"name": w.secret["name"], "address": w.secret["address"], "scope": w.secret["scope"]}})
    assert r.status_code == 201, r.text
    w.record_number = r.json()["record_number"]
    w.pid = r.json()["id"]
    # An application owned by two users in county C, so they have a role there as applicants (no permit type: C has none published).
    for name in ("applicant", "dual"):
        pid = w.admin_c.post("/projects", json={"name": f"p40-owned-{name}", "jurisdiction": "x"}).json()["id"]
        with owner.begin() as c:
            c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u[name].id, "p": pid})
    return w


# ---------- 1. public data ----------

PUBLIC_TYPE_KEYS = {"key", "name", "description", "sections", "slots"}
PUBLIC_SLOT_KEYS = {"key", "label", "kind", "help", "requirement", "reason"}


def public_data(w):
    print("public data")
    c, slug = anon(), w.slug["a"]
    reply = c.get(f"/public/counties/{slug}")
    body = reply.json()
    check(reply.status_code == 200 and set(body) == {"slug", "name", "state", "branding"} and body["slug"] == slug and body["name"] == "Portal A County" and body["state"] == "TX",
          "GET /public/counties/{slug}: 200 with no login, only slug, name, state and branding")
    b = body["branding"]
    check(b["display_name"] == w.branding["display_name"] and b["primary_color"] == w.branding["primary_color"] and b["contact_email"] == w.branding["contact_email"]
          and b["contact_phone"] == w.branding["contact_phone"] and b["address"] == w.branding["address"] and b["logo"] == w.logo_sha and set(b) == {
              "display_name", "primary_color", "logo", "contact_email", "contact_phone", "address"},
          "branding: display name, colour, logo (its sha256), contact email, phone and address")
    reply = c.get(f"/public/counties/{slug}/permit-types")
    types = reply.json()
    check(reply.status_code == 200 and [t["key"] for t in types] == ["commercial_building", "house"],
          f"the list holds only the active permit types with a published version, by name (not the draft-only or the switched-off one): {[t['key'] for t in types]}")
    check(all(set(t) == PUBLIC_TYPE_KEYS and all(set(s) == PUBLIC_SLOT_KEYS for s in t["slots"]) for t in types), "each item has exactly key, name, description, sections, slots; each slot exactly key, label, kind, help, requirement, reason")
    cb = types[0]
    check(cb["name"] == "Commercial building" and "commercial building" in cb["description"].lower(), "the description is the published version's settings.description")
    check(cb["sections"][:3] == ["Project", "Building", "Work included"], f"form section titles come from the published form: {cb['sections']}")
    by = {s["key"]: s for s in cb["slots"]}
    check(by["drawings"]["requirement"] == "required" and by["drawings"]["reason"] is None and by["drawings"]["label"] == "Drawing set" and by["drawings"]["help"],
          "an always-required slot: requirement required, no reason, with its label and help")
    check(by["geotech_report"]["requirement"] == "conditional" and by["geotech_report"]["reason"] == 'Needed if you answer yes to "New foundations"',
          f"a conditional slot says why in words: {by['geotech_report']['reason']!r}")
    check(by["other"]["requirement"] == "optional" and by["other"]["reason"] is None, "a slot that is never required is optional")
    check([s["key"] for s in cb["slots"]] == [s["key"] for s in w.admin.get("/permit-types/commercial_building").json()["current"]["content"]["slots"]],
          "the slots are in the published order")
    one = c.get(f"/public/counties/{slug}/permit-types/commercial_building")
    check(one.status_code == 200 and one.json() == cb, "GET .../permit-types/{key} returns the same item")
    for key in ("draft_only", "retired", "nope", "Commercial_Building"):
        check(c.get(f"/public/counties/{slug}/permit-types/{key}").status_code == 404, f"permit type {key!r}: 404 (draft only, switched off, unknown or wrong case)")

    # A draft is never shown; publishing it makes it show.
    detail = w.admin.get("/permit-types/commercial_building").json()
    draft = json.loads(json.dumps(detail["current"]["content"]))
    draft["slots"][0]["label"] = "DRAFT-ONLY LABEL"
    draft["settings"]["description"] = "DRAFT DESCRIPTION"
    assert w.admin.put("/permit-types/commercial_building/draft", json={"content": draft}).status_code == 200
    text_now = json.dumps(c.get(f"/public/counties/{slug}/permit-types").json())
    check("DRAFT-ONLY LABEL" not in text_now and "DRAFT DESCRIPTION" not in text_now, "an unpublished draft's label and description do not show")
    assert w.admin.post("/permit-types/commercial_building/publish").status_code == 200
    now = c.get(f"/public/counties/{slug}/permit-types/commercial_building").json()
    check(now["slots"][0]["label"] == "DRAFT-ONLY LABEL" and now["description"] == "DRAFT DESCRIPTION", "after publishing, the new version shows")
    # Switch a type off and on.
    assert w.admin.patch("/permit-types/house", json={"active": False}).status_code == 200
    check([t["key"] for t in c.get(f"/public/counties/{slug}/permit-types").json()] == ["commercial_building"] and c.get(f"/public/counties/{slug}/permit-types/house").status_code == 404,
          "a permit type that is switched off disappears from the list and by key")
    assert w.admin.patch("/permit-types/house", json={"active": True}).status_code == 200
    check([t["key"] for t in c.get(f"/public/counties/{slug}/permit-types").json()] == ["commercial_building", "house"], "...and comes back when switched on")
    # A description is optional.
    house = c.get(f"/public/counties/{slug}/permit-types/house").json()
    check(isinstance(house["description"], str) and any(s["requirement"] == "conditional" for s in house["slots"]), "house: a description and conditional slots too")
    bad = json.loads(json.dumps(draft))
    bad["settings"]["description"] = "x" * 301
    r = w.admin.put("/permit-types/commercial_building/draft", json={"content": bad})
    check(r.status_code == 422 and any("description" in e["path"] for e in r.json()["detail"]["errors"]), "a description over 300 characters is refused when the draft is saved")
    w.admin.delete("/permit-types/commercial_building/draft")
    # The same data with a session of another county's user (or none): no difference, no county header needed.
    other = w.admin_c.get(f"/public/counties/{slug}")
    check(other.status_code == 200 and other.json()["slug"] == slug, "public data does not depend on who asks (a county C admin sees county A's public page like anyone)")


# ---------- 2. nothing else ----------

def no_leak(w):
    print("no application, member or answer data")
    c, slug = anon(), w.slug["a"]
    pages = [c.get(p).text for p in (f"/public/counties/{slug}", f"/public/counties/{slug}/permit-types", f"/public/counties/{slug}/permit-types/commercial_building",
                                     f"/public/counties/{slug}/permit-types/house")]
    blob = " ".join(pages)
    private = list(w.secret.values()) + [w.record_number, w.pid, w.u["admin"].email, w.u["admin"].id, w.u["multi"].email, "Name admin", w.id["a"]]
    found = [p for p in private if p and p in blob]
    check(not found, f"no application name, address, scope, record number, id, member email or name, or county id appears on a public page ({found})")
    check(not re.search(r'"(owner|owner_user_id|project|projects|answers|members|users|email|record_number|config_version_id|content_sha256|id)"\s*:', blob.replace(w.branding["contact_email"], "")),
          "no key named like an application, user or internal id is in the public JSON")
    check(all(r.headers.get("set-cookie") is None for r in [c.get(f"/public/counties/{slug}")]), "no cookie is set")
    check(c.post(f"/public/counties/{slug}", json={}).status_code == 405 and c.put(f"/public/counties/{slug}/permit-types", json={}).status_code == 405
          and c.delete(f"/public/counties/{slug}/permit-types/house").status_code == 405, "the public routes are read only (POST, PUT, DELETE: 405)")
    check(c.get(f"/public/counties/{slug}/projects").status_code == 404 and c.get(f"/public/counties/{slug}/members").status_code == 404, "there is no public route for applications or members")


# ---------- 3. not open ----------

def not_open(w):
    print("not open")
    c = anon()
    paths = lambda s: [f"/public/counties/{s}", f"/public/counties/{s}/permit-types", f"/public/counties/{s}/permit-types/commercial_building", f"/public/counties/{s}/logo"]
    unknown = [c.get(p) for p in paths("p40-no-such-county")]
    check(all(r.status_code == 404 for r in unknown), "an unknown county: 404 on every endpoint")
    body = unknown[0].json()
    # B has branding and a logo-less setup but no permit type; C's only permit type is a draft.
    assert w.admin_c.put("/settings", json={"content": {"branding": {"display_name": "C Division"}}}).status_code == 200
    for k in ("b", "c"):
        got = [c.get(p) for p in paths(w.slug[k])]
        check(all(r.status_code == 404 and r.json() == body for r in got), f"county {k.upper()} (no open permit type): the same 404 as an unknown county on every endpoint")
    for odd in ("A_B", "UPPER", "a" * 80, "-x-", "x", "..%2F..", "a%00b", "a b"):
        r = c.get(f"/public/counties/{odd}")
        check(r.status_code == 404, f"a malformed short name {odd[:12]!r}: 404")
    # An open county stops being open when its last type is switched off; and is open again after.
    assert w.admin_c.post("/permit-types/house/publish").status_code == 200
    check(c.get(f"/public/counties/{w.slug['c']}").status_code == 200 and c.get(f"/public/counties/{w.slug['c']}/permit-types").json()[0]["key"] == "house",
          "county C opens when its permit type is published")
    assert w.admin_c.patch("/permit-types/house", json={"active": False}).status_code == 200
    check(c.get(f"/public/counties/{w.slug['c']}").status_code == 404, "...and closes again when it is switched off")
    assert w.admin_c.patch("/permit-types/house", json={"active": True}).status_code == 200
    assert w.admin_c.patch("/permit-types/house", json={"active": False}).status_code == 200


# ---------- 4. the logo ----------

def logo(w):
    print("logo")
    c, slug = anon(), w.slug["a"]
    r = c.get(f"/public/counties/{slug}/logo")
    check(r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff" and r.content[:8] == b"\x89PNG\r\n\x1a\n",
          "the logo is served to anyone: image/png, nosniff, a real PNG")
    check(r.content == storage.get(f"logos/{w.id['a']}/{w.logo_sha}") and "public" in r.headers.get("cache-control", ""), "it is the stored logo of county A, cacheable")
    check(w.admin.get("/settings/logo").status_code == 200, "the signed-in route still works for staff")
    # County C: open (publish its type for a moment), no logo -> 404.
    assert w.admin_c.patch("/permit-types/house", json={"active": True}).status_code == 200
    check(c.get(f"/public/counties/{w.slug['c']}/logo").status_code == 404, "an open county with no logo: 404")
    assert w.admin_c.patch("/permit-types/house", json={"active": False}).status_code == 200


# ---------- 5. rate limit ----------

def rate_limit(w):
    print("rate limit")
    slug = w.slug["a"]
    reset_rate()
    old = config.PUBLIC_RATE_PER_MINUTE
    config.PUBLIC_RATE_PER_MINUTE = 5
    try:
        c = TestClient(app, client=("203.0.113.7", 50000))
        got = [c.get(f"/public/counties/{slug}").status_code for _ in range(7)]
        check(got == [200] * 5 + [429] * 2, f"5 requests a minute from one address, then 429: {got}")
        r = c.get(f"/public/counties/{slug}/permit-types")
        check(r.status_code == 429 and 1 <= int(r.headers["retry-after"]) <= 60 and "Too many" in r.json()["detail"], "429 carries Retry-After (seconds) and a plain message; every public endpoint shares the count")
        check(c.get(f"/public/counties/{slug}/logo").status_code == 429 and c.get("/public/counties/nope").status_code == 429, "the logo and unknown counties count and are limited too")
        other = TestClient(app, client=("203.0.113.8", 50000))
        check(other.get(f"/public/counties/{slug}").status_code == 200, "another address is not affected")
        check(auth.redis().ttl("public_rate:ip:203.0.113.7") in range(1, 61), "the window is one minute (the counter expires)")
        check(c.get("/health").status_code == 200 and w.admin.get("/me/access").status_code == 200, "other routes are not counted")
        auth.redis().delete("public_rate:ip:203.0.113.7")
        check(c.get(f"/public/counties/{slug}").status_code == 200, "after the window passes (counter gone) requests work again")
    finally:
        config.PUBLIC_RATE_PER_MINUTE = old
        reset_rate()


# ---------- 6. /me/counties ----------

def my_counties(w):
    print("/me/counties")
    a, c_ = w.slug["a"], w.slug["c"]
    check(anon().get("/me/counties").status_code == 401, "no session: 401")

    def get(user, **kw):
        r = user.client(a, **kw).get("/me/counties")
        return r

    r = get(w.u["multi"])
    got = {x["slug"]: x for x in r.json()}
    check(r.status_code == 200 and set(got) == {a, c_} and got[a]["role"] == "reviewer" and got[c_]["role"] == "review_lead", "a user with roles in two counties lists both, with each role")
    check(set(got[a]) == {"id", "slug", "name", "role", "grant_active", "grant_until"} and got[a]["id"] == w.id["a"] and got[a]["name"] == "Portal A County" and got[a]["grant_active"] is False,
          "each entry: id, slug, name, role, grant_active, grant_until")
    check([x["name"] for x in r.json()] == sorted(x["name"] for x in r.json()), "sorted by name")
    check({x["slug"]: x["role"] for x in get(w.u["admin"]).json()} == {a: "county_admin"}, "a county admin of one county lists only it")
    check({x["slug"]: x["role"] for x in get(w.u["applicant"]).json()} == {c_: "applicant"}, "an applicant (owns an application, no membership) lists the county as role applicant")
    check({x["slug"]: x["role"] for x in get(w.u["dual"]).json()} == {a: "reviewer", c_: "applicant"}, "staff in one county and applicant in another: both, with the right role each")
    check(get(w.u["nobody"]).json() == [], "a user with no role anywhere: an empty list")
    check(get(w.u["ended"]).json() == [] and get(w.u["expired"]).json() == [], "an ended membership and an expired one are not listed")
    check(w.u["multi"].client(c_).get("/me/counties").json() == w.u["multi"].client(a).get("/me/counties").json(), "the X-Jurisdiction header makes no difference")
    check(TestClient(app, headers={"Origin": ORIGIN}).get("/me/counties").status_code == 401, "no cookie, no header: 401")
    # A platform root: every county, role platform; the grant shows.
    root = w.u["root"].client(a)
    r = root.get("/me/counties")
    mine = {x["slug"]: x for x in r.json()}
    check(r.status_code == 200 and {a, w.slug["b"], c_} <= set(mine) and all(x["role"] == "platform" for x in r.json()) and not any(x["grant_active"] for x in r.json()),
          f"a platform root lists every county ({len(r.json())}) as platform, with no grant yet")
    gr = w.admin.post("/support/grants", json={"grantee_email": w.u["root"].email, "hours": 2, "reason": "portal test"})
    assert gr.status_code in (200, 201), gr.text
    mine = {x["slug"]: x for x in root.get("/me/counties").json()}
    check(mine[a]["grant_active"] is True and mine[a]["grant_until"] and mine[c_]["grant_active"] is False, "an active support grant shows in its county only (grant_active, grant_until)")
    check(root.get("/projects").status_code == 200 and w.u["root"].client(c_).get("/projects").status_code == 404,
          "(for reference) applications open for the root only where there is a grant; elsewhere 404")
    cfg = root.get(f"/platform/counties/{w.id['b']}/permit-types")
    check(cfg.status_code == 200, "the root can read a county's permit types with no grant (configuration)")
    unverified = w.u["root"].client(a, verified=False)
    check(unverified.get("/me/counties").status_code == 403 and unverified.get("/me/counties").json()["detail"] in ("mfa_required", "mfa_setup_required"),
          "a root that has not passed the second factor: 403 mfa_*")
    # A normal user cannot ask on behalf of another, and gets nothing about counties it has no role in.
    check(all(x["slug"] != w.slug["b"] for x in get(w.u["multi"]).json()), "a county the user has no role in is not listed")


# ---------- 7. sign-up ----------

def eml_text(path):
    message = message_from_bytes(path.read_bytes(), policy=email_policy.default)
    return "\n".join(f"{k}: {v}" for k, v in message.items()) + "\n\n" + message.get_body(("plain",)).get_content()


def signup(w):
    print("sign-up")
    reset_rate()
    mail_dir = config.MAIL_DIR
    a = f"p40-signup-{uuid.uuid4().hex[:8]}@{authkit.DOMAIN}"
    b = f"p40-signup-{uuid.uuid4().hex[:8]}@{authkit.DOMAIN}"
    w.signup_emails = [a, b]
    c = TestClient(app, headers={"Origin": ORIGIN})
    r = c.post("/auth/signup", json={"email": a, "name": "New Applicant", "password": PASSWORD, "county": w.slug["a"]})
    check(r.status_code == 202, "sign-up from a county page: 202")
    uid = scalar("select id from users where email = :e", e=a)
    check(uid is not None and scalar("select count(*) from memberships where user_id = :u", u=uid) == 0, "the new account has no membership in any county")
    check(scalar("select count(*) from projects where owner_user_id = :u", u=uid) == 0 and not scalar("select is_platform_root from users where id = :u", u=uid), "...owns no application and is not a root")
    login = c.post("/auth/login", json={"email": a, "password": PASSWORD})
    check(login.status_code == 200 and login.json()["is_platform_root"] is False, "the new account logs in (the email need not be verified first)")
    check(c.get("/me/counties").json() == [], "/me/counties of the new account: empty")
    for path in ("/me/access", "/projects", "/permit-types", "/settings", "/members"):
        check(c.get(path, headers={"X-Jurisdiction": w.slug["a"]}).status_code == 404, f"GET {path} in county A: 404 (no role)")
    check(c.post("/projects", json={"name": "x", "jurisdiction": "x"}, headers={"X-Jurisdiction": w.slug["a"]}).status_code == 404, "creating an application in county A: 404 (applications come with the wizard, T3.3)")
    check(c.get("/platform/counties").status_code == 404, "the platform pages: 404")
    # Live mail: the verification link carries the county.
    def mail_for(to, template, seconds=60):
        end = time.time() + seconds
        while time.time() < end:
            found = scalar("select id from outbox where payload->>'to' = :t and payload->>'template' = :k and status = 'sent' order by created_at desc", t=to, k=template)
            if found and (mail_dir / f"{found}.eml").exists():
                return found
            time.sleep(0.5)
        return None
    mid = mail_for(a, "verify_email")
    check(mid is not None, "the verification mail was sent by the worker")
    w.mail_ids = getattr(w, "mail_ids", []) + [mid]
    eml = eml_text(mail_dir / f"{mid}.eml")
    check(re.search(rf"verify-email\?token=[\w-]+&county={re.escape(w.slug['a'])}", eml) is not None, "its link is /verify-email?token=...&county=<the portal's short name>")
    token = re.search(r"verify-email\?token=([\w-]+)", eml).group(1)
    check(c.post("/auth/verify", json={"token": token}).status_code == 200 and scalar("select email_verified_at is not null from users where id = :u", u=uid), "the link verifies the email")
    check(scalar("select count(*) from memberships where user_id = :u", u=uid) == 0, "verifying grants no role either")
    # Forgot password with a county, and with a bad hint.
    check(c.post("/auth/password/forgot", json={"email": a, "county": w.slug["a"]}).status_code == 202, "forgot-password from a county page: 202")
    rid = mail_for(a, "password_reset")
    w.mail_ids.append(rid)
    check(rid is not None and f"&county={w.slug['a']}" in eml_text(mail_dir / f"{rid}.eml"), "the reset link carries the county too")
    r = c.post("/auth/signup", json={"email": b, "name": "Second", "password": PASSWORD, "county": "../../evil?x=1&y"})
    check(r.status_code == 202 and auth.county_slug("../../evil?x=1&y") is None and auth.county_link("A B") == "" and auth.county_link("Demo") == "&county=demo" and auth.county_slug(None) is None,
          "a county hint that is not a short name is ignored (never put in a link)")
    mid = mail_for(b, "verify_email")
    w.mail_ids.append(mid)
    check(mid is not None and "county=" not in eml_text(mail_dir / f"{mid}.eml"), "...so that mail's link has no county")
    # Signing up again with an existing email (even a staff member's) grants and reveals nothing.
    r = c.post("/auth/signup", json={"email": w.u["admin"].email, "name": "Someone", "password": PASSWORD, "county": w.slug["c"]})
    check(r.status_code == 202 and r.json() == {"ok": True}, "sign-up with an existing (staff) email: the same 202")
    check(scalar("select count(*) from memberships where user_id = :u", u=w.u["admin"].id) == 1, "...and changes nothing about that account's roles")
    # A reserved short name cannot be a county.
    root = w.u["root"].client(w.slug["a"])
    for name in ("login", "settings", "projects", "platform", "public"):
        r = root.post("/platform/counties", json={"slug": name, "name": "Reserved"})
        check(r.status_code == 422 and "reserved" in r.json()["detail"], f"the short name {name!r} is reserved for the site (422)")
    check(scalar("select count(*) from jurisdictions where slug in ('login', 'settings', 'projects', 'platform', 'public')") == 0, "...and no such county exists")


# ---------- clean-up ----------

def cleanup(w):
    with owner.begin() as c:
        ids = [r[0] for r in c.execute(text("select id from outbox where payload->>'to' like :p"), {"p": "%@" + authkit.DOMAIN})]
        c.execute(text("delete from outbox where payload->>'to' like :p"), {"p": "%@" + authkit.DOMAIN})
        authkit.purge_events_of_users(c, "%@" + authkit.DOMAIN)
    for mail_id in set(ids) | set(getattr(w, "mail_ids", [])):
        if mail_id:
            (config.MAIL_DIR / f"{mail_id}.eml").unlink(missing_ok=True)
    authkit.remove_users(owner)
    for j in w.id.values():
        try:
            storage.delete_prefix(f"logos/{j}/")
        except Exception:
            pass
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        for j in w.id.values():
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            c.execute(text("delete from outbox where jurisdiction_id = :j"), {"j": j})
            for t in ("support_grants", "invitations", "memberships"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters", "jurisdiction_settings"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
        c.execute(text("select set_config('app.purge_platform_events', 'on', true)"))
        c.execute(text("delete from platform_events where target = any(:t)"), {"t": [f"jurisdiction:{j}" for j in w.id.values()]})
    reset_rate()


def main():
    w = World()
    w.id = {f"old{i}": r["id"] for i, r in enumerate(rows("select id from jurisdictions where slug like 'p40-%'"))}     # left by a run that crashed
    cleanup(w)
    suffix = uuid.uuid4().hex[:6]
    w = make_world(suffix)
    try:
        build(w, suffix)
        config.PUBLIC_RATE_PER_MINUTE = 1000       # the checks below make many requests from one address; the limit has its own section
        public_data(w)
        no_leak(w)
        not_open(w)
        logo(w)
        config.PUBLIC_RATE_PER_MINUTE = int(__import__("os").environ.get("PUBLIC_RATE_PER_MINUTE", "120"))
        rate_limit(w)
        my_counties(w)
        signup(w)
    finally:
        cleanup(w)
    left = scalar("select count(*) from jurisdictions where slug like 'p40-%'") + scalar("select count(*) from users where email like '%@authkit.invalid'")
    left += scalar("select count(*) from outbox where payload->>'to' like '%@authkit.invalid'")
    check(left == 0, "cleanup: the test counties, users and mails are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
