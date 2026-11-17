"""T1.1 checks: jurisdictions and row-level security. No Gemini calls. Creates two throwaway jurisdictions and a project
in each, and removes them at the end (also when a check fails), as the owner.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test26_isolation.py

Runs inside the api container (needs the database; DATABASE_URL = fyp_app, MIGRATION_DATABASE_URL = owner).
1. Catalog: every table with `jurisdiction_id` has row security enabled and forced and a policy using `app.jurisdiction`;
   every table of the schema except `jurisdictions` and `alembic_version` has the column; `fyp_app` is not a superuser,
   has no BYPASSRLS, owns no table and cannot write `jurisdictions`.
2. Database: with no variable the app role sees no row of any table; with the variable set to A it sees only A's rows;
   it cannot insert, move or delete a row of B; the variable does not outlive the transaction on a reused connection;
   the ORM sets the jurisdiction on new rows from the context.
3. API (the real app through TestClient, logged in as a county admin of both A and B): header A lists only A's projects and gets
   404 for B's project, versions, findings, pages, jobs...; unknown jurisdiction is 404, no header is 400 (there is no dev default).
"""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

from app import config  # noqa: E402
from app.db import Base, Session, engine as app_engine, use_jurisdiction  # noqa: E402
import authkit  # noqa: E402
from app.models import Job, Project, SubmittedFile, Tenant, Version  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
# Platform tables: not tenant-secured (outbox has a nullable jurisdiction_id for reporting only, see test27; users, sessions and
# auth_tokens are accounts, see test28; platform_events is the platform audit log, see test32; code_sections is the code library, global reference data the app role can only read, see test38).
GLOBAL = {"jurisdictions", "alembic_version", "outbox", "users", "sessions", "auth_tokens", "platform_events", "user_mfa", "mfa_recovery_codes", "code_sections"}      # memberships are per county (tenant)
TENANT = sorted(m.local_table.name for m in Base.registry.mappers if issubclass(m.class_, Tenant))
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(engine, sql, **params):
    with engine.connect() as c:
        return c.execute(text(sql), params).scalar()


def rows(engine, sql, **params):
    with engine.connect() as c:
        return c.execute(text(sql), params).all()


def refused_by_rls(run):
    """True when `run()` fails with a row-level security error."""
    try:
        run()
    except DBAPIError as e:
        return "row-level security" in str(e)
    return False


def catalog():
    print("catalog")
    with_column = sorted(r[0] for r in rows(owner, "select table_name from information_schema.columns "
                                                    "where table_schema='public' and column_name='jurisdiction_id' and table_name <> 'outbox'"))
    check(with_column == TENANT and len(TENANT) == 28, f"the {len(TENANT)} tenant tables of the models are exactly the tables with jurisdiction_id")
    every = {r[0] for r in rows(owner, "select tablename from pg_tables where schemaname='public'")}
    check(every - GLOBAL == set(with_column), f"every table except {sorted(GLOBAL)} has jurisdiction_id (none missed)")
    for table in with_column:
        on, forced = rows(owner, "select relrowsecurity, relforcerowsecurity from pg_class where oid = ('public.' || :t)::regclass", t=table)[0]
        pol = rows(owner, "select qual, with_check from pg_policies where schemaname='public' and tablename=:t", t=table)
        ok = on and forced and len(pol) == 1 and all("app.jurisdiction" in (q or "") and "app.jurisdiction" in (w or "") for q, w in pol)
        check(ok, f"{table}: row security enabled + forced, one policy on app.jurisdiction (using and with check)")
    sup, bypass = rows(owner, "select rolsuper, rolbypassrls from pg_roles where rolname='fyp_app'")[0]
    check(not sup and not bypass, "fyp_app is not a superuser and has no BYPASSRLS")
    check(scalar(owner, "select count(*) from pg_tables where schemaname='public' and tableowner='fyp_app'") == 0, "fyp_app owns no table")
    check(scalar(app_engine, "select current_user") == "fyp_app", "the app connects as fyp_app")
    writes = scalar(owner, "select has_table_privilege('fyp_app','jurisdictions','INSERT') or has_table_privilege('fyp_app','jurisdictions','UPDATE') "
                           "or has_table_privilege('fyp_app','jurisdictions','DELETE')")
    check(not writes and scalar(owner, "select has_table_privilege('fyp_app','jurisdictions','SELECT')"), "fyp_app can read jurisdictions but not write it")
    check(scalar(owner, "select has_table_privilege('fyp_app','code_sections','SELECT')") and not scalar(owner, "select has_table_privilege('fyp_app','code_sections','INSERT') or has_table_privilege('fyp_app','code_sections','UPDATE') or has_table_privilege('fyp_app','code_sections','DELETE')"),
          "fyp_app can read the code library (global, no jurisdiction_id) but not write it")
    check(not scalar(owner, "select has_table_privilege('fyp_app','jurisdiction_settings','UPDATE') or has_table_privilege('fyp_app','jurisdiction_settings','DELETE')")
          and not scalar(owner, "select has_table_privilege('fyp_app','record_counters','DELETE')"),
          "fyp_app cannot UPDATE or DELETE settings history rows and cannot DELETE record counters (T2.7)")
    check(scalar(owner, "select count(*) from jurisdictions where slug='demo'") == 1, "the demo jurisdiction exists")
    check(scalar(owner, "select count(*) from projects where jurisdiction_id is null") == 0, "no project without a jurisdiction")


def database(a, b, pa, pb):
    print("database")
    check(scalar(owner, "select count(*) from projects") >= 3 and scalar(owner, "select count(*) from pages") > 0, "the database holds data (seen as owner)")
    for t in TENANT:
        check(scalar(app_engine, f"select count(*) from {t}") == 0, f"no variable: {t} returns no rows")
    with app_engine.connect() as c:
        c.execute(text("select set_config('app.jurisdiction', :j, true)"), {"j": a})
        check([r[0] for r in c.execute(text("select id from projects")).all()] == [pa], "variable = A: projects shows only A's project")
        check(c.execute(text("select count(*) from versions")).scalar() == 1, "variable = A: versions shows only A's version")
        check(c.execute(text("select count(*) from projects where id = :p"), {"p": pb}).scalar() == 0, "variable = A: B's project is not found by id")
        check(c.execute(text("update projects set name='x' where id = :p"), {"p": pb}).rowcount == 0, "variable = A: updating B's project changes nothing")
        check(c.execute(text("delete from projects where id = :p"), {"p": pb}).rowcount == 0, "variable = A: deleting B's project removes nothing")
        c.rollback()
    insert = ("insert into projects (id, name, jurisdiction, jurisdiction_id, permit_numbers, submission_type, cycle, new_foundations, "
              "structural_work, warnings_accepted, created_at) values (:i, 'x', 'x', :b, '[]', 'initial', 1, true, true, false, now())")
    for what, sql in (("insert a project for B", insert), ("move A's project to B", "update projects set jurisdiction_id = :b where id = :pa")):
        with app_engine.connect() as c:
            c.execute(text("select set_config('app.jurisdiction', :j, true)"), {"j": a})
            refused = refused_by_rls(lambda: c.execute(text(sql), {"i": str(uuid.uuid4()), "b": b, "pa": pa}))
            c.rollback()
        check(refused, f"variable = A: cannot {what} (row-level security error)")
    # T2.7: the settings history and the record counters are county tables like the rest (the loops above already cover them; here with rows)
    with owner.begin() as c:
        for j, n in ((a, "A"), (b, "B")):
            c.execute(text("insert into jurisdiction_settings (id, jurisdiction_id, number, content, content_sha256) values (gen_random_uuid()::text, :j, 1, cast(:c as jsonb), 'x')"),
                      {"j": j, "c": '{"branding": {"display_name": "%s"}}' % n})
            c.execute(text("insert into record_counters (id, jurisdiction_id, stem, last_value) values (gen_random_uuid()::text, :j, 'T-#', 5)"), {"j": j})
    with app_engine.connect() as c:
        c.execute(text("select set_config('app.jurisdiction', :j, true)"), {"j": a})
        check([r[0] for r in c.execute(text("select content->'branding'->>'display_name' from jurisdiction_settings"))] == ["A"]
              and c.execute(text("select count(*) from record_counters")).scalar() == 1, "variable = A: settings and counters show only A's row")
        check(c.execute(text("update record_counters set last_value = 99 where jurisdiction_id = :b"), {"b": b}).rowcount == 0, "variable = A: B's counter cannot be raised")
        c.rollback()
    single = create_engine(config.DATABASE_URL, pool_size=1, max_overflow=0)   # one connection, reused
    with single.connect() as c:
        c.execute(text("select set_config('app.jurisdiction', :j, true)"), {"j": a})
        check(c.execute(text("select count(*) from projects")).scalar() == 1, "reused connection: A set, 1 project")
        c.commit()
    with single.connect() as c:
        check(c.execute(text("select count(*) from projects")).scalar() == 0, "reused connection, next transaction: variable gone, 0 rows")
    single.dispose()
    # The ORM: the context decides the jurisdiction of new rows and what is read.
    with use_jurisdiction(a), Session() as s:
        s.add(Project(name="iso extra", jurisdiction="x"))
        s.flush()
        check(s.query(Project).filter_by(name="iso extra").one().jurisdiction_id == a, "ORM: a new project gets the context's jurisdiction")
        s.commit()   # the variable is set again for the next transaction
        check(sorted(p.name for p in s.query(Project).all()) == ["iso extra", "iso-A"], "ORM: after a commit the session still reads only A's rows")
    with use_jurisdiction(b), Session() as s:
        s.add(Project(name="sneaky", jurisdiction="x", jurisdiction_id=a))
        check(refused_by_rls(s.flush), "ORM: context B cannot write a row for A")
        s.rollback()
    with Session() as s:
        check(s.query(Project).count() == 0, "ORM: no context set reads no rows")
    try:
        with Session() as s:
            s.add(Project(name="orphan", jurisdiction="x"))
            s.flush()
        failed = False
    except Exception as e:   # SQLAlchemy wraps the RuntimeError of the column default
        failed = "No jurisdiction set" in str(e)
    check(failed, "ORM: writing with no context set is refused")
    # Stored files are shared by content hash across jurisdictions: the hash question sees every jurisdiction.
    with use_jurisdiction(a), Session() as s:
        v = s.query(Version).one()
        f = SubmittedFile(project_id=pa, version_id=v.id, slot="drawings", name="iso.pdf", sha256="ab" * 32, size=1)
        s.add(f)
        s.commit()
        fid = f.id
    with use_jurisdiction(b), Session() as s:
        check(s.query(SubmittedFile).count() == 0, "B cannot see A's file row")
        check(s.execute(text("select file_hash_in_use(:h, :i)"), {"h": "ab" * 32, "i": "none"}).scalar() is True, "file_hash_in_use sees A's file from B")
        check(s.execute(text("select file_hash_in_use(:h, :i)"), {"h": "ab" * 32, "i": fid}).scalar() is False, "file_hash_in_use ignores the file itself")


def api(client, a_slug, b_slug, pa, pb, jb):
    print("api")
    ha, hb = {"X-Jurisdiction": a_slug}, {"X-Jurisdiction": b_slug}
    got = client.get("/projects", headers=ha)
    check(got.status_code == 200 and {p["id"] for p in got.json()} >= {pa} and pb not in {p["id"] for p in got.json()}, "header A: GET /projects lists A's projects, not B's")
    check({p["id"] for p in client.get("/projects", headers=hb).json()} == {pb}, "header B: GET /projects lists only B's project")
    check(client.get(f"/projects/{pa}", headers=ha).status_code == 200, "header A: A's project opens")
    for path in ("", "/versions", "/findings", "/pages", "/documents", "/sheets", "/links", "/statements", "/regions", "/facts",
                 "/facts/compare", "/corrections", "/activity", "/intake", "/search?q=test"):
        check(client.get(f"/projects/{pb}{path}", headers=ha).status_code == 404, f"header A: GET /projects/<B>{path} is 404")
    check(client.patch(f"/projects/{pb}", json={"name": "hacked"}, headers=ha).status_code == 404, "header A: PATCH B's project is 404")
    check(client.post(f"/projects/{pb}/extract", headers=ha).status_code == 404, "header A: POST B's extract is 404")
    check(client.post(f"/projects/{pb}/versions", headers=ha).status_code == 404, "header A: POST B's versions is 404")
    body = {"target": "facts", "row_id": "x", "field": "value_text", "new_value": "1", "who": "t"}
    check(client.post(f"/projects/{pb}/corrections", json=body, headers=ha).status_code == 404, "header A: POST B's corrections is 404")
    check(client.get(f"/jobs/{jb}", headers=ha).status_code == 404, "header A: GET B's job is 404")
    check(client.get(f"/jobs/{jb}", headers=hb).status_code == 200, "header B: GET B's job is 200")
    check(client.get(f"/pages/{uuid.uuid4()}", headers=ha).status_code == 404, "header A: an unknown page is 404")
    check(client.delete(f"/files/{uuid.uuid4()}", headers=ha).status_code == 404, "header A: DELETE an unknown file is 404")
    check(client.get(f"/projects/{pb}", headers=hb).json()["name"] == "iso-B", "header B: B's project opens and is unchanged")
    check(client.get("/projects", headers={"X-Jurisdiction": "no-such-county"}).status_code == 404, "unknown jurisdiction: 404")
    created = client.post("/projects", json={"name": "made via api", "jurisdiction": "x"}, headers=ha)
    check(created.status_code == 201, "header A: POST /projects creates")
    new = created.json()["id"]
    check(client.get(f"/projects/{new}", headers=hb).status_code == 404, "header B: the project A made is 404")
    in_a = "select jurisdiction_id = (select id from jurisdictions where slug=:s) from {} where {}=:p"
    check(scalar(owner, in_a.format("projects", "id"), s=a_slug, p=new) and scalar(owner, in_a.format("versions", "project_id"), s=a_slug, p=new),
          "the new project and its version are stored in A")
    check(client.get("/health").status_code == 200, "/health needs no jurisdiction")
    check(client.get("/projects", headers={"X-Jurisdiction": ""}).status_code == 400, "no jurisdiction header: 400 (there is no dev default)")


def main():
    suffix = uuid.uuid4().hex[:6]
    a_slug, b_slug = f"iso-a-{suffix}", f"iso-b-{suffix}"
    ids = {}
    try:
        with owner.begin() as c:
            for slug in (a_slug, b_slug):
                ids[slug] = str(uuid.uuid4())
                c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                          {"i": ids[slug], "n": f"Test {slug}", "s": slug})
        a, b = ids[a_slug], ids[b_slug]
        catalog()
        user = authkit.new_user(owner, "t26")
        for j in (a, b):
            authkit.add_membership(owner, user, j, "county_admin")
        client = user.client(a_slug)
        pa = client.post("/projects", json={"name": "iso-A", "jurisdiction": "A"}, headers={"X-Jurisdiction": a_slug}).json()["id"]
        pb = client.post("/projects", json={"name": "iso-B", "jurisdiction": "B"}, headers={"X-Jurisdiction": b_slug}).json()["id"]
        with use_jurisdiction(b), Session() as s:
            job = Job(project_id=pb, version_id=s.query(Version).one().id, kind="extraction")
            s.add(job)
            s.commit()
            jb = job.id
        database(a, b, pa, pb)
        api(client, a_slug, b_slug, pa, pb, jb)
    finally:
        authkit.remove_users(owner)
        with owner.begin() as c:
            c.execute(text("select set_config('app.purge_settings', 'on', true)"))
            for j in ids.values():
                authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
                c.execute(text("delete from jurisdiction_settings where jurisdiction_id = :j"), {"j": j})
                c.execute(text("delete from record_counters where jurisdiction_id = :j"), {"j": j})
                for t in ("support_grants", "invitations", "memberships", "corrections", "findings", "facts", "links", "statements", "tables", "sections", "regions", "sheets", "documents",
                          "blocks", "pages", "llm_calls", "jobs", "files", "versions", "projects"):
                    c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
                c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
    gone = scalar(owner, "select count(*) from jurisdictions where slug like 'iso-%'") == 0
    left = sum(scalar(owner, f"select count(*) from {t} where jurisdiction_id not in (select id from jurisdictions)") for t in TENANT)
    check(gone and left == 0, "cleanup: the test jurisdictions and all their rows are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
