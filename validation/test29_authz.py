"""T1.3 checks: memberships, roles and the authorization function (backend/app/authz.py, main.need). No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test29_authz.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates two
throwaway counties (A and B), users `*@authkit.invalid` and projects in them, and removes them all at the end (also when a
check fails).
1. The table: `authz.PERMISSIONS` equals the role x action table written out below (five roles from memberships and the `support`
   role of a platform root under a support grant, T1.4); memberships constraints (roles, limits,
   one active membership per user and county).
2. Role x action matrix through HTTP: for every role and every action with an endpoint, the endpoint is allowed exactly when the
   table says (403 otherwise). (The member endpoints themselves are checked in test31.)
3. Scopes: an outside reviewer sees only its applications and, in them, only the disciplines it was given; an applicant only
   projects it owns; both get 404 (not 403) for other projects.
4. Counties: a user of A has a valid session but gets 404 for B (the county, its projects and every id in it); a user with no
   membership or an ended one gets 404; an unknown county looks the same.
5. No session (or logged out, or disabled): 401 on every route but /health and /auth/*; no X-Jurisdiction header: 400.
6. Every route: the app's routes are listed and each one but /health, /auth/* and /platform/* has a `need(<known action>)`
   dependency; each /platform/* route has `need_root()` (401 without a session, 404 for a user who is not a root; test32 does the rest).
"""
import json
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

import authkit  # noqa: E402
from app import applications, auth, authz, config, platform_root, portal  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Correction, Document, Finding, Job, Page, SubmittedFile, Version  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


# The role x action table, written out. Changing a permission means changing it here too, on purpose.
STAFF = {"access.read", "slots.read", "project.create", "project.list", "project.read", "project.update", "version.read", "version.create",
         "file.upload", "file.delete", "extract.run", "extraction.read", "job.read", "finding.read", "correction.read",
         "correction.create", "correction.withdraw", "activity.read", "config.read", "code.read", "settings.read", "intake.decide", "workflow.read", "workflow.run", "task.read", "task.claim", "finding.decide", "comment.read", "comment.write", "application.code_edition", "template.read"}
EXPECTED = {
    "county_admin": STAFF | {"member.manage", "support.manage", "config.manage", "settings.manage", "task.assign", "queue.manage", "round.release", "application.approve", "template.manage", "report.read", "export.read", "usage.read"},
    "review_lead": STAFF | {"task.assign", "queue.manage", "round.release", "application.approve", "template.manage", "report.read", "export.read"},
    "reviewer": STAFF,
    "outside_reviewer": {"access.read", "slots.read", "project.list", "project.read", "version.read", "extraction.read", "job.read", "finding.read",
                         "correction.read", "code.read"},
    "applicant": {"access.read", "slots.read", "project.list", "project.read", "project.update", "version.read", "version.create", "file.upload",
                  "file.delete", "job.read"},
    # A platform root under a county's support grant (T1.4): everything to read, nothing to write, no member.manage, no support.manage.
    "support": {"access.read", "slots.read", "project.list", "project.read", "version.read", "extraction.read", "job.read", "finding.read",
                "correction.read", "activity.read", "config.read", "code.read", "settings.read", "workflow.read", "comment.read"},
}
ROLES = list(EXPECTED)
DENIED_404 = ("Not found", "Unknown jurisdiction")


def denied(reply):
    """True when the app refused: 401/403, or a 404 from the access check (not a 404 the endpoint itself found)."""
    if reply.status_code in (401, 403):
        return True
    return reply.status_code == 404 and reply.json().get("detail") in DENIED_404


def table():
    print("the table")
    check(authz.PERMISSIONS == EXPECTED, "authz.PERMISSIONS is the role x action table of this test")
    check(set(authz.ACTIONS) == set().union(*EXPECTED.values()), "every action is granted to some role")
    probe = lambda role, project=None, limits=None: authz.Access(user=type("U", (), {"id": "u1"})(), jurisdiction_id="j", role=role, limits=limits or {})
    exact = all(authz.can(probe(role), action) == (action in EXPECTED[role]) for role in ROLES for action in authz.ACTIONS)
    check(exact, f"can(role, action) matches the table for all {len(ROLES) * len(authz.ACTIONS)} role x action pairs")
    check(not authz.can(probe("nobody"), "project.read") and not authz.can(probe(""), "slots.read"), "an unknown role may do nothing")
    check([r for r in ROLES if authz.can(probe(r), "member.manage")] == ["county_admin"], "member.manage: county admin only")
    check([r for r in ROLES if authz.can(probe(r), "support.manage")] == ["county_admin"], "support.manage: county admin only (support cannot grant itself access)")
    check([r for r in ROLES if authz.can(probe(r), "config.manage")] == ["county_admin"], "config.manage: county admin only")
    check([r for r in ROLES if authz.can(probe(r), "config.read")] == ["county_admin", "review_lead", "reviewer", "support"], "config.read: staff and support (read only)")
    check([r for r in ROLES if authz.can(probe(r), "code.read")] == ["county_admin", "review_lead", "reviewer", "outside_reviewer", "support"],
          "code.read (the code library, T2.6): every role but applicants")
    check([r for r in ROLES if authz.can(probe(r), "settings.manage")] == ["county_admin"], "settings.manage (the county's settings, T2.7): county admin only")
    check([r for r in ROLES if authz.can(probe(r), "settings.read")] == ["county_admin", "review_lead", "reviewer", "support"],
          "settings.read: staff and support (read only); outside reviewers and applicants see only the branding through access.read")
    writes = {a for a in authz.ACTIONS if not a.endswith((".read", ".list"))}
    check(not (writes & EXPECTED["support"]) and {a for a in EXPECTED["support"] if a.endswith((".read", ".list"))} == EXPECTED["support"],
          "support: read and list actions only, no write action")
    check(not authz.can(probe("reviewer"), "nonsense.action"), "an unknown action is refused")


def constraints(a, b, user):
    print("memberships table")
    def refused(**row):
        try:
            authkit.add_membership(owner, user, row.get("j", a), row["role"], row.get("limits"))
        except DBAPIError:
            return True
        return False
    check(refused(role="boss"), "a role outside the four is refused")
    check(refused(role="reviewer", limits={"applications": ["x"]}), "limits on a role other than outside_reviewer are refused")
    authkit.add_membership(owner, user, a, "reviewer")
    check(refused(role="county_admin"), "a second active membership for the same user and county is refused")
    check(not refused(role="reviewer", j=b), "the same user may have a membership in another county")
    with owner.begin() as c:
        c.execute(text("update memberships set ended_at = now() where user_id = :u and jurisdiction_id = :j"), {"u": user.id, "j": a})
    check(not refused(role="county_admin"), "after the first one ended, a new one is allowed")


class World:
    """Counties A and B, one user per role, and rows to point requests at."""


def build(suffix):
    w = World()
    w.slug = {"a": f"az-a-{suffix}", "b": f"az-b-{suffix}"}
    w.id = {}
    with owner.begin() as c:
        for k, slug in w.slug.items():
            w.id[k] = str(uuid.uuid4())
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                      {"i": w.id[k], "n": f"Authz {slug}", "s": slug})
    mk = authkit.new_user
    w.u = {r: mk(owner, r.replace("_", "")) for r in ("county_admin", "review_lead", "reviewer", "outside_reviewer", "applicant")}
    w.u.update(b_admin=mk(owner, "badmin"), nobody=mk(owner, "nobody"), ended=mk(owner, "ended"), disabled=mk(owner, "disabled"),
               constraints=mk(owner, "constr"), support=mk(owner, "support", root=True))
    for role in ("county_admin", "review_lead", "reviewer"):
        authkit.add_membership(owner, w.u[role], w.id["a"], role)
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    authkit.add_membership(owner, w.u["ended"], w.id["a"], "reviewer")
    with owner.begin() as c:       # the platform root's support grant in A (a day): the role "support" in the matrix
        c.execute(text("insert into support_grants (id, jurisdiction_id, grantee_user_id, reason, ends_at) values (:i, :j, :u, 'test', now() + interval '1 day')"),
                  {"i": str(uuid.uuid4()), "j": w.id["a"], "u": w.u["support"].id})
    authkit.add_membership(owner, w.u["disabled"], w.id["a"], "reviewer")
    with owner.begin() as c:
        c.execute(text("update memberships set ended_at = now() - interval '1 day' where user_id = :u"), {"u": w.u["ended"].id})
        c.execute(text("update users set disabled_at = now() where id = :u"), {"u": w.u["disabled"].id})
    # Projects: pA1 (owned by the applicant, given to the outside reviewer), pA2 (neither), pB in county B.
    admin_a, admin_b = w.u["county_admin"].client(w.slug["a"]), w.u["b_admin"].client(w.slug["b"])
    make = lambda client, name: client.post("/projects", json={"name": name, "jurisdiction": "x"}).json()["id"]
    w.p1, w.p2, w.pb = make(admin_a, "az-1"), make(admin_a, "az-2"), make(admin_b, "az-B")
    authkit.add_membership(owner, w.u["outside_reviewer"], w.id["a"], "outside_reviewer",
                           {"applications": [w.p1], "disciplines": ["structural"]})
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u["applicant"].id, "p": w.p1})
    with use_jurisdiction(w.id["a"]), Session() as s:
        v = s.query(Version).filter_by(project_id=w.p1).one()
        f = SubmittedFile(project_id=w.p1, version_id=v.id, slot="drawings", name="x.pdf", sha256="c" * 64, size=1, status="blocked")
        s.add(f)
        s.flush()
        d = Document(project_id=w.p1, version_id=v.id, file_id=f.id, kind="drawing_set", first_page=1, last_page=1)
        s.add(d)
        s.flush()
        pg = Page(project_id=w.p1, version_id=v.id, file_id=f.id, document_id=d.id, number=1, width=100.0, height=100.0)
        job = Job(project_id=w.p1, version_id=v.id, kind="extraction", status="done")
        corr = Correction(project_id=w.p1, version_id=v.id, target="facts", row_id="r", match_key={}, field="value_text",
                          old_value="a", new_value="b", who="t")
        s.add_all([pg, job, corr])
        for disc in ("structural", "geotech"):
            s.add(Finding(project_id=w.p1, version_id=v.id, agent=f"ag-{disc}", agent_version="1", kind="t.k", severity="info",
                          discipline=disc, sentence=f"a {disc} finding", fingerprint=disc))
        s.commit()
        w.finding = s.scalar(select(Finding.id).where(Finding.project_id == w.p1, Finding.discipline == "structural"))
        w.file, w.page, w.doc, w.job, w.corr, w.version = f.id, pg.id, d.id, job.id, corr.id, v.id
    return w


def cases(w):
    """action -> (method, path, kwargs) for one request that exercises the action on project p1."""
    p = w.p1
    body = {"target": "facts", "row_id": "nope", "field": "value_text", "new_value": "1", "who": "t"}
    return {
        "slots.read": ("get", f"/projects/{p}/slots", {}),
        "project.create": ("post", "/projects", {"json": {"name": "az-new", "jurisdiction": "x"}}),
        "project.list": ("get", "/projects", {}),
        "project.read": ("get", f"/projects/{p}", {}),
        "project.update": ("patch", f"/projects/{p}", {"json": {"scope": "same"}}),
        "version.read": ("get", f"/projects/{p}/versions", {}),
        "version.create": ("post", f"/projects/{p}/versions", {}),
        "file.upload": ("post", f"/projects/{p}/files", {"data": {"slot": "drawings"}, "files": {"file": ("x.txt", b"not a pdf", "text/plain")}}),
        "file.delete": ("delete", f"/files/{{file}}", {}),
        "extract.run": ("post", f"/projects/{p}/extract", {}),
        "extraction.read": ("get", f"/projects/{p}/pages", {}),
        "job.read": ("get", f"/jobs/{w.job}", {}),
        "finding.read": ("get", f"/projects/{p}/findings", {}),
        "application.approve": ("post", f"/projects/{p}/approve", {}),               # allowed roles get 409 or 422: nothing is approved
        "round.release": ("post", f"/projects/{p}/rounds/release", {"json": {}}),         # allowed roles get 409 or 422: nothing is released
        "application.code_edition": ("put", f"/projects/{p}/code-editions/IBC", {"json": {"edition": "2018", "reason": "x"}}),      # allowed roles get 422: the reason is too short
        "usage.read": ("get", "/usage", {}),
        "export.read": ("get", "/export/timings.csv", {}),
        "report.read": ("get", "/reports/summary", {}),
        "template.read": ("get", "/comment-templates", {}),
        "template.manage": ("post", "/comment-templates", {"json": {"title": "", "body": ""}}),          # allowed roles get 422
        "comment.read": ("get", f"/projects/{p}/comments", {}),
        "comment.write": ("post", f"/projects/{p}/comments", {"json": {"kind": "note"}}),      # allowed roles get 422: nothing written
        "finding.decide": ("post", f"/findings/{w.finding}/decision", {"json": {"decision": "reopened"}}),     # allowed roles get 409: nobody has decided it yet
        "correction.read": ("get", f"/projects/{p}/corrections", {}),
        "correction.create": ("post", f"/projects/{p}/corrections", {"json": body}),
        "correction.withdraw": ("post", f"/corrections/{w.corr}/withdraw", {}),
        "activity.read": ("get", f"/projects/{p}/activity", {}),
        "intake.decide": ("post", f"/projects/{p}/intake/return", {"json": {"message": "x"}}),     # allowed roles get 409: the application is not at intake
        "workflow.read": ("get", f"/projects/{p}/workflow", {}),
        "workflow.run": ("post", f"/projects/{p}/workflow/steps/none/complete", {}),      # allowed roles get the endpoint's own 404 (no such step)
        "task.read": ("get", "/tasks", {}),
        "task.claim": ("post", "/tasks/none/claim", {}),                  # allowed roles get the endpoint's own 404 (no such task)
        "task.assign": ("post", "/tasks/none/assign", {"json": {"user_id": "x"}}),
        "queue.manage": ("put", "/queues/reviewer/members", {"json": {"user_ids": []}}),    # allowed roles: 200 (an empty set on an open queue)
        "access.read": ("get", "/me/access", {}),
        "member.manage": ("get", "/members", {}),
        "support.manage": ("get", "/support/grants", {}),
        "config.read": ("get", "/permit-types", {}),
        "config.manage": ("get", "/config-templates", {}),
        "code.read": ("get", "/code-library?code=IBC&edition=2021&prefix=1613", {}),
        "settings.read": ("get", "/settings", {}),
        "settings.manage": ("put", "/settings", {"json": {"content": {}, "base_version": 0}}),
    }


def fresh_file(w):
    with use_jurisdiction(w.id["a"]), Session() as s:
        f = SubmittedFile(project_id=w.p1, version_id=w.version, slot="drawings", name="del.pdf", sha256="d" * 64, size=1, status="blocked")
        s.add(f)
        s.commit()
        return f.id


def matrix(w):
    print("role x action through HTTP")
    reqs = cases(w)
    check(set(reqs) == set(authz.ACTIONS), "every action has a request here")
    check(w.u["county_admin"].client(w.slug["a"]).get(f"/projects/{w.p1}/intake").json()["can_extract"] is False,
          "set-up: project 1 cannot be extracted (the extract request below never queues a job)")
    wrong = []
    for role in ROLES:
        client = w.u[role].client(w.slug["a"])
        for action, (method, path, kw) in reqs.items():
            path = path.replace("{file}", fresh_file(w)) if "{file}" in path else path
            reply = getattr(client, method)(path, **kw)
            allowed = action in EXPECTED[role]
            if allowed == denied(reply) or (not allowed and reply.status_code != 403):
                wrong.append((role, action, reply.status_code, reply.text[:80]))
    check(not wrong, f"{len(ROLES)} roles x {len(reqs)} endpoint actions: allowed exactly as the table says, refusals are 403 ({wrong[:3]})")


def scopes(w):
    print("scopes: outside reviewer, applicant")
    ids = lambda r: sorted(p["id"] for p in r.json())
    staff = w.u["reviewer"].client(w.slug["a"])
    check({w.p1, w.p2} <= set(ids(staff.get("/projects"))), "reviewer: lists every project of the county")
    out = w.u["outside_reviewer"].client(w.slug["a"])
    check(ids(out.get("/projects")) == [w.p1], "outside reviewer: lists only the application it was given")
    check(out.get(f"/projects/{w.p1}").status_code == 200 and out.get(f"/projects/{w.p1}/pages").status_code == 200, "outside reviewer: opens the given application")
    seen = {f["discipline"] for f in out.get(f"/projects/{w.p1}/findings").json()}
    check(seen == {"structural"}, f"outside reviewer: sees only the findings of its disciplines ({seen}); staff see both")
    check({f["discipline"] for f in staff.get(f"/projects/{w.p1}/findings").json()} == {"structural", "geotech"}, "reviewer: sees the findings of every discipline")
    for path in ("", "/versions", "/findings", "/pages", "/documents", "/sheets", "/corrections", "/intake", "/search?q=x"):
        check(out.get(f"/projects/{w.p2}{path}").status_code == 404, f"outside reviewer: GET another application{path or ' (project)'}: 404, not 403")
    check(out.patch(f"/projects/{w.p2}", json={"scope": "x"}).status_code == 404 and out.post(f"/projects/{w.p2}/extract").status_code == 404,
          "outside reviewer: writing to another application: 404")
    check(out.patch(f"/projects/{w.p1}", json={"scope": "x"}).status_code == 403, "outside reviewer: writing to the given application: 403 (read only)")
    # no disciplines given -> no findings; limits missing -> sees no application
    with owner.begin() as c:
        c.execute(text("update memberships set limits = '{\"applications\": [\"%s\"]}' where user_id = :u" % w.p1), {"u": w.u["outside_reviewer"].id})
    check(w.u["outside_reviewer"].client(w.slug["a"]).get(f"/projects/{w.p1}/findings").json() == [], "outside reviewer with no disciplines listed: no findings (nothing is open by default)")
    with owner.begin() as c:
        c.execute(text("update memberships set limits = '{}' where user_id = :u"), {"u": w.u["outside_reviewer"].id})
    empty = w.u["outside_reviewer"].client(w.slug["a"])
    check(empty.get("/projects").json() == [] and empty.get(f"/projects/{w.p1}").status_code == 404, "outside reviewer with empty limits: sees no application")
    with owner.begin() as c:
        c.execute(text("update memberships set limits = cast(:l as jsonb) where user_id = :u"),
                  {"l": json.dumps({"applications": [w.p1], "disciplines": ["structural"]}), "u": w.u["outside_reviewer"].id})

    ap = w.u["applicant"].client(w.slug["a"])
    check(ids(ap.get("/projects")) == [w.p1], "applicant: lists only the project it owns")
    check(ap.get(f"/projects/{w.p1}").status_code == 200 and ap.get(f"/projects/{w.p1}/intake").status_code == 200, "applicant: opens its project")
    check(ap.patch(f"/projects/{w.p1}", json={"scope": "mine"}).status_code == 200, "applicant: edits the form of its project")
    for path in ("", "/versions", "/intake"):
        check(ap.get(f"/projects/{w.p2}{path}").status_code == 404, f"applicant: GET someone else's project{path or ''}: 404")
    check(ap.patch(f"/projects/{w.p2}", json={"scope": "x"}).status_code == 404 and ap.delete(f"/files/{fresh_file(w)}").status_code == 204,
          "applicant: someone else's project 404; its own file can be removed")
    for path in ("/findings", "/pages", "/corrections"):
        check(ap.get(f"/projects/{w.p1}{path}").status_code == 403, f"applicant: GET its project{path} (the review): 403")
    check(ap.post("/projects", json={"name": "x", "jurisdiction": "x"}).status_code == 403, "applicant: creating a project waits for the portal: 403")
    # owner removed -> the applicant is no longer a member of anything here
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = null where id = :p"), {"p": w.p1})
    check(ap.get("/projects").status_code == 404, "a user who owns nothing here and has no membership: the county is 404")
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u["applicant"].id, "p": w.p1})


def counties(w):
    print("counties")
    a_user, b_user = w.u["reviewer"], w.u["b_admin"]
    c = a_user.client(w.slug["b"])
    check(c.get("/auth/me").status_code == 200, "a user of A has a valid session")
    r = c.get("/projects")
    check(r.status_code == 404 and r.json() == {"detail": "Unknown jurisdiction"}, "user of A, header B: the county is 404")
    unknown = a_user.client("no-such-county-" + uuid.uuid4().hex[:6]).get("/projects")
    check(unknown.status_code == 404 and unknown.json() == r.json(), "an unknown county gives the same 404 (a county's existence is not shown)")
    check(a_user.client(w.slug["a"]).get(f"/projects/{w.pb}").status_code == 404, "user of A, header A: B's project is 404")
    for path in ("", "/versions", "/findings", "/pages", "/corrections"):
        check(c.get(f"/projects/{w.pb}{path}").status_code == 404, f"user of A, header B: B's project{path or ''} is 404")
    check(b_user.client(w.slug["a"]).get("/projects").status_code == 404, "admin of B, header A: 404")
    check(b_user.client(w.slug["b"]).get("/projects").status_code == 200, "admin of B, header B: 200")
    both = w.u["county_admin"]
    authkit.add_membership(owner, both, w.id["b"], "reviewer")
    k = both.client(w.slug["a"])
    check(k.get(f"/projects/{w.pb}").status_code == 404 and both.client(w.slug["b"]).get(f"/projects/{w.pb}").status_code == 200,
          "a user in both counties sees B's project only with header B (their role there is reviewer)")
    check(both.client(w.slug["b"]).get("/projects").json() == [p for p in both.client(w.slug["b"]).get("/projects").json() if p["id"] == w.pb],
          "...and lists only B's projects there")
    check(w.u["nobody"].client(w.slug["a"]).get("/projects").status_code == 404, "a user with no membership: 404")
    check(w.u["ended"].client(w.slug["a"]).get("/projects").status_code == 404, "a user whose membership ended: 404")
    # the role is per county: admin in A is not admin in B
    check(both.client(w.slug["b"]).post("/projects", json={"name": "x", "jurisdiction": "x"}).status_code == 201 and
          authz.PERMISSIONS["reviewer"] >= {"project.create"}, "the role is the one of the county in the header")
    # the header can also be a query parameter (an <img> cannot send headers)
    plain = TestClient(app, headers={"Origin": authkit.ORIGIN})
    plain.post("/auth/login", json={"email": a_user.email, "password": authkit.PASSWORD})
    check(plain.get("/projects").status_code == 400 and plain.get(f"/projects?jurisdiction={w.slug['a']}").status_code == 200,
          "no X-Jurisdiction header: 400 (no dev default); ?jurisdiction=<slug> works instead, with the same checks")
    check(plain.get(f"/projects?jurisdiction={w.slug['b']}").status_code == 404, "...and a county of the query string the user has no role in: 404")


def sessions(w):
    print("no session")
    anon = TestClient(app, headers={"X-Jurisdiction": w.slug["a"]})
    check(anon.get("/projects").status_code == 401, "no cookie: 401")
    check(anon.get("/projects", headers={"X-Jurisdiction": ""}).status_code == 401, "no cookie and no header: 401 first (the county is not asked about)")
    check(anon.get("/health").status_code == 200, "/health needs nothing")
    check(anon.get("/auth/me").status_code == 401, "/auth/me without a session: 401")
    check(TestClient(app, headers={"X-Jurisdiction": w.slug["a"]}, cookies={"session": "x" * 43}).get("/projects").status_code == 401, "a made-up cookie: 401")
    c = w.u["reviewer"].client(w.slug["a"])
    check(c.get("/projects").status_code == 200, "logged in: 200")
    check(c.post("/auth/logout").status_code == 204, "log out")
    check(c.get("/projects").status_code == 401, "after logout the old cookie is refused: 401")
    d = TestClient(app, headers={"X-Jurisdiction": w.slug["a"], "Origin": authkit.ORIGIN})
    e = w.u["reviewer"].client(w.slug["a"])
    with owner.begin() as conn:
        conn.execute(text("update users set disabled_at = now() where id = :u"), {"u": w.u["reviewer"].id})
    check(e.get("/projects").status_code == 401, "a user disabled after login: 401 at once")
    with owner.begin() as conn:
        conn.execute(text("update users set disabled_at = null where id = :u"), {"u": w.u["reviewer"].id})
    r = d.post("/auth/login", json={"email": w.u["disabled"].email, "password": authkit.PASSWORD})
    check(r.status_code == 401, "a disabled user cannot log in")


def route_params(route):
    path = route.path
    for name in route.param_convertors:
        path = path.replace("{" + name + "}", "x")
    return path


def authz_actions(route):
    """The `need` actions among the dependencies of a route (all levels)."""
    found, stack = [], list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if getattr(dep.call, "authz_action", None):
            found.append(dep.call.authz_action)
        stack.extend(dep.dependencies)
    return found


def every_route(w):
    print("every route")
    own = [r for r in app.routes if isinstance(r, APIRoute)]
    others = [r for r in app.routes if not isinstance(r, APIRoute) and getattr(r, "original_router", None) not in (auth.router, platform_root.router, portal.router, applications.router)
              and type(r).__name__ == "_IncludedRouter"]
    check(not others, "the only routers included in the app are /auth, /platform and the portal's (any other would have to be checked here)")
    portal_paths = {r.path for r in portal.router.routes if isinstance(r, APIRoute)}
    check(portal_paths and all(p.startswith("/public/") or p == "/me/counties" for p in portal_paths),
          "the portal router holds only /public/* (no login, read only: test40) and /me/counties (login, test40)")
    draft_paths = {r.path for r in applications.router.routes if isinstance(r, APIRoute)}
    check(draft_paths and all(p.startswith("/portal/") for p in draft_paths), "the drafts router holds only /portal/* (owner only: test41)")
    platform_routes = [r for r in platform_root.router.routes if isinstance(r, APIRoute)]
    open_routes = [r for r in own if r.path == "/health"] + [r for r in auth.router.routes if isinstance(r, APIRoute)]
    guarded = [r for r in own if r not in open_routes]
    routes = own + open_routes[1:] + platform_routes
    check(len(routes) >= 40 and len(open_routes) >= 9, f"the app has {len(routes)} routes, {len(open_routes)} of them open (/health, /auth/*) and {len(platform_routes)} for the platform root")
    root_guards = lambda r: [d.call for d in r.dependant.dependencies if getattr(d.call, "platform_root", False)]
    check(platform_routes and all(len(root_guards(r)) == 1 and not authz_actions(r) for r in platform_routes),
          f"all {len(platform_routes)} /platform/* routes have need_root() and no county action")
    anon_platform = TestClient(app)
    check(all(anon_platform.request(m, route_params(r), json={}).status_code == 401 for r in platform_routes for m in sorted(r.methods - {"HEAD", "OPTIONS"})),
          "no session: 401 on every /platform/* route")
    admin_a = w.u["county_admin"].client(w.slug["a"])
    check(all(admin_a.request(m, route_params(r), json={}).status_code == 404 for r in platform_routes for m in sorted(r.methods - {"HEAD", "OPTIONS"})),
          "a county admin (not a root): 404 on every /platform/* route")
    bad = [f"{sorted(r.methods)} {r.path}" for r in guarded if len(authz_actions(r)) != 1 or authz_actions(r)[0] not in authz.ACTIONS]
    check(not bad, f"all {len(guarded)} other routes have exactly one need(<known action>) dependency ({bad})")
    used = {authz_actions(r)[0] for r in guarded}
    check(used == set(authz.ACTIONS), "the routes use every action")
    anon = TestClient(app, headers={"X-Jurisdiction": w.slug["a"]})
    wrong = []
    for r in guarded:
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            reply = anon.request(method, route_params(r), json={}) if method != "GET" else anon.get(route_params(r))
            if reply.status_code != 401:
                wrong.append((method, r.path, reply.status_code))
    check(not wrong, f"no session: 401 on all {len(guarded)} routes ({wrong[:3]})")
    stranger = w.u["nobody"].client(w.slug["a"])
    wrong = []
    for r in guarded:
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            reply = stranger.request(method, route_params(r), json={}) if method != "GET" else stranger.get(route_params(r))
            if reply.status_code != 404:
                wrong.append((method, r.path, reply.status_code))
    check(not wrong, f"logged in with no role in the county: 404 on all {len(guarded)} routes ({wrong[:3]})")


def cleanup(w_ids):
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        c.execute(text("select set_config('app.purge_decisions', 'on', true)"))
        for j in w_ids:
            c.execute(text("delete from comment_revisions where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from comment_templates where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from finding_decisions where jurisdiction_id = :j"), {"j": j})
        for j in w_ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            for t in ("jurisdiction_settings", "record_counters"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            for t in ("support_grants", "invitations", "memberships", "corrections", "findings", "facts", "links", "statements", "tables", "sections", "regions", "sheets", "documents",
                      "blocks", "pages", "llm_calls", "jobs", "files", "versions", "projects"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})


def main():
    suffix = uuid.uuid4().hex[:6]
    world = None
    try:
        world = build(suffix)
        table()
        constraints(world.id["a"], world.id["b"], world.u["constraints"])
        matrix(world)
        scopes(world)
        counties(world)
        sessions(world)
        every_route(world)
    finally:
        cleanup(world.id.values() if world else [])
    gone = scalar("select count(*) from jurisdictions where slug like 'az-%'") == 0
    left = scalar("select count(*) from users where email like '%@authkit.invalid'") + scalar("select count(*) from memberships where jurisdiction_id not in (select id from jurisdictions)")
    check(gone and left == 0, "cleanup: the test counties, users, memberships and projects are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
