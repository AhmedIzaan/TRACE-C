"""T10.7 / M7 checks: when a county leaves (`app/county_exit.py`: export, plan, delete). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test67_county_exit.py

Two test counties hold an application each with the same drawing content (uploads are stored once per content). The first one leaves.
1. Export: the CSVs, one ZIP per application, settings, members and a README with the counts; it reads only that county.
2. Plan: counts per table, changes nothing.
3. Delete is refused without the slug repeated or without who received the export; nothing is removed by a refusal.
4. Delete: every row of the county in every table that has a jurisdiction_id column is gone, the county itself, its reports and previews; the shared original is kept for the other county;
   the other county has exactly the rows it had; people's accounts stay; the platform log has county.exited with no county data; the certificate says what was and was not removed.
"""
import json
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import county_exit, storage  # noqa: E402

check = t.check


def one_application(w):
    app = t.draft(w)
    t.documents(w, app)
    r = t.submit(w.alice, w, app["id"])
    assert r.status_code == 200, r.text
    return app["id"]


def refused(*args):
    try:
        county_exit.delete(*args)
    except SystemExit as e:
        return str(e)
    return None


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w, other = t.build(), t.build()
    try:
        pid, other_pid = one_application(w), one_application(other)
        w.admin.put("/settings", json={"content": {"branding": {"display_name": "Leaving County"}}})
        w.admin.post(f"/projects/{pid}/comments", json={"body": "Show the footing depth on S-1."})
        report_key = f"reports/{pid}/round-1.pdf"
        storage.put(report_key, b"%PDF-1.4 test report")
        with t.owner.begin() as c:       # the test PDFs differ by their ids: make one original really shared, as identical uploads are
            row = c.execute(text("select object_key, sha256 from files where jurisdiction_id = :j and object_key is not null limit 1"), {"j": w.id}).first()
            c.execute(text("update files set object_key = :k, sha256 = :s where id = (select id from files where jurisdiction_id = :j and object_key is not null limit 1)"), {"k": row.object_key, "s": row.sha256, "j": other.id})
        with t.owner.connect() as c:
            keys = {r[0] for r in c.execute(text("select object_key from files where jurisdiction_id = :j and object_key is not null"), {"j": w.id})}
            other_keys = {r[0] for r in c.execute(text("select object_key from files where jurisdiction_id = :j and object_key is not null"), {"j": other.id})}
        shared = keys & other_keys
        check(len(keys) >= 1 and shared, f"set-up: both counties hold the same original ({len(shared)} shared)")
        before_other = county_exit.plan(other.slug)["tables"]
        before_users = t.scalar("select count(*) from users")

        print("export")
        with tempfile.TemporaryDirectory() as folder:
            out = county_exit.export(w.slug, folder)
            names = {p.name for p in Path(folder).iterdir()}
            check({"applications.csv", "comments.csv", "timings.csv", "settings.json", "members.csv", "README.txt", "applications"} <= names, f"the files are there ({sorted(names)})")
            zips = list((Path(folder) / "applications").glob("*.zip"))
            check(out["applications"] == 1 and len(zips) == 1 and zipfile.ZipFile(zips[0]).namelist(), "one ZIP per application, not empty")
            check(json.loads((Path(folder) / "settings.json").read_text(encoding="utf-8"))["branding"]["display_name"] == "Leaving County", "the settings")
            members = (Path(folder) / "members.csv").read_text(encoding="utf-8-sig")
            check(w.u["admin"].email in members and other.u["admin"].email not in members, "the members of this county only")
            readme = (Path(folder) / "README.txt").read_text(encoding="utf-8")
            check("projects: 1" in readme and "Submit County" in readme, "the README counts rows")
            check(other.slug not in (Path(folder) / "applications.csv").read_text(encoding="utf-8-sig"), "nothing of the other county")

        print("plan")
        p = county_exit.plan(w.slug)
        check(p["tables"].get("projects") == 1 and p["original_files"] >= 1 and sum(p["tables"].values()) > 10, f"the plan counts ({sum(p['tables'].values())} rows in {len(p['tables'])} tables)")
        check(county_exit.plan(w.slug)["tables"] == p["tables"], "planning changes nothing")

        print("refusals")
        check("slug" in (refused(w.slug, "wrong", "Pat Clerk, 2026-11-20") or ""), "the slug not repeated: refused")
        check("--returned" in (refused(w.slug, w.slug, " ") or ""), "nobody named as receiving the export: refused")
        check(county_exit.plan(w.slug)["tables"] == p["tables"] and t.scalar("select count(*) from jurisdictions where id = :j", j=w.id) == 1, "a refusal removes nothing")
        try:
            county_exit.plan("no-such-county")
            check(False, "an unknown county")
        except SystemExit:
            check(True, "an unknown county: stops")

        print("delete")
        text_out = county_exit.delete(w.slug, w.slug, "Pat Clerk, Records Manager, 2026-11-20")
        check(t.scalar("select count(*) from jurisdictions where id = :j", j=w.id) == 0, "the county is gone")
        with t.owner.connect() as c:
            left = {tb: n for tb in county_exit.tenant_tables(c) if (n := c.execute(text(f'select count(*) from "{tb}" where jurisdiction_id = :j'), {"j": w.id}).scalar())}
        check(left == {}, f"no table holds a row of the county ({left})")
        check(not storage.exists(report_key), "its corrections report is gone from storage")
        check(all(storage.exists(k) for k in shared), "the original the other county also holds is kept")
        check(county_exit.plan(other.slug)["tables"] == before_other, "the other county has exactly the rows it had")
        check(t.scalar("select count(*) from users") == before_users, "people's accounts stay")
        ev = t.owner.connect().execute(text("select payload, target from platform_events where event = 'county.exited' and target = :t"), {"t": f"jurisdiction:{w.id}"}).first()
        check(ev is not None and ev.payload["slug"] == w.slug and ev.payload["returned"].startswith("Pat Clerk") and ev.payload["rows"] == sum(p["tables"].values()), "the platform log has county.exited with the counts")
        check("Not deleted: people's accounts" in text_out and "Backups" in text_out and str(sum(p["tables"].values())) in text_out, "the certificate says what was and was not removed")
        check(other_pid and t.scalar("select count(*) from projects where id = :p", p=other_pid) == 1, "the other county's application is untouched")
    finally:
        t.cleanup([w.id, other.id])
        with t.owner.begin() as c:
            c.execute(text("select set_config('app.purge_platform_events', 'on', true)"))
            c.execute(text("delete from platform_events where event = 'county.exited' and payload->>'slug' like 'p43-%'"))
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test counties are gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
