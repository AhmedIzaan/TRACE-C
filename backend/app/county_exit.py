"""When a county leaves (M7, T10.7): give all its data back, then delete it, with a written record.

An operator tool, run by us with the database owner's URL (`MIGRATION_DATABASE_URL`); there is no web route for it, so no one can reach it over HTTP. Three steps, each its own command:

    python -m app.county_exit export <slug> <folder>          # 1. everything the county owns, as files
    python -m app.county_exit plan   <slug>                    # 2. what a deletion would remove (counts per table, files), changing nothing
    python -m app.county_exit delete <slug> --confirm <slug> --returned "<who received the data, and when>"     # 3. delete it, and write the certificate

**Export** writes, into `<folder>`: `applications.csv`, `comments.csv`, `timings.csv` (the same files as the county's "Your data" page, T10.3), `applications/<record number or id>.zip` (an application's
files, comments and activity), `settings.json` (the county's current settings), `members.csv` (name, email and role of its staff), and `README.txt` with the counts. It reads nothing but the county's rows.

**Delete** refuses unless `--confirm` repeats the slug and `--returned` says who received the export and when (the county's written confirmation is kept by us; this records that it was asked for).
All rows of the county go in one transaction: every table that has a `jurisdiction_id` column is found in the database itself (a table added later is included without changing this file), deleted
children first; if a row cannot be removed the whole deletion is rolled back and nothing is lost. After that, the county's files in storage go (originals only when no other county holds the same content:
uploads are stored once per content), then the county itself. It then checks that no table still holds a row of the county, writes `platform_events` (`county.exited`: slug, name, counts, who it was returned
to; no county data) and prints the certificate text. The user accounts stay: an account belongs to the person, not the county, and one person may have applied in several counties; their memberships in this
county go. Backups still hold the county until they age out of their cycle (M7 says: within the backup cycle); the certificate says so.
"""
import argparse
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from . import config, storage
from .db import Session, use_jurisdiction
from .models import Project

GUCS = ("app.purge_activity", "app.purge_config", "app.purge_decisions", "app.purge_settings", "app.purge_platform_events")
CYCLES = (("projects", "permit_type_id"), ("projects", "config_version_id"), ("permit_types", "current_version_id"))   # foreign keys that point back: cleared first


def owner():
    return create_engine(config.MIGRATION_DATABASE_URL)


def county(conn, slug):
    row = conn.execute(text("select id, name from jurisdictions where slug = :s"), {"s": slug}).first()
    if row is None:
        sys.exit(f"No county with the slug {slug!r}.")
    return row.id, row.name


def tenant_tables(conn):
    """Every table with a `jurisdiction_id` column: found in the database, so a table added later is covered."""
    return [r[0] for r in conn.execute(text(
        "select c.table_name from information_schema.columns c join information_schema.tables t on t.table_schema = c.table_schema and t.table_name = c.table_name "
        "where c.table_schema = 'public' and c.column_name = 'jurisdiction_id' and t.table_type = 'BASE TABLE' and c.table_name <> 'jurisdictions' order by 1"))]


def counts(conn, jid):
    return {t: n for t in tenant_tables(conn) if (n := conn.execute(text(f'select count(*) from "{t}" where jurisdiction_id = :j'), {"j": jid}).scalar())}


def storage_keys(conn, jid):
    """The objects the county owns: its original uploads (`files/<sha>`) and their page previews, the reports and stamped copies of its applications, its logo."""
    originals = {r[0] for r in conn.execute(text("select object_key from files where jurisdiction_id = :j and object_key is not null"), {"j": jid})}
    projects = [r[0] for r in conn.execute(text("select id from projects where jurisdiction_id = :j"), {"j": jid})]
    prefixes = [f"reports/{p}/" for p in projects] + [f"stamped/{p}/" for p in projects] + [f"logos/{jid}/"]
    prefixes += [f"previews/{k[6:]}/" for k in originals if k.startswith("files/")]
    return originals, prefixes


# ---------- export ----------

def export(slug, folder):
    from . import data_export
    folder = Path(folder)
    with owner().connect() as conn:
        jid, name = county(conn, slug)
        members = conn.execute(text("select u.name, u.email, m.role from memberships m join users u on u.id = m.user_id where m.jurisdiction_id = :j and m.ended_at is null order by 1"), {"j": jid}).all()
        settings = conn.execute(text("select content from jurisdiction_settings where jurisdiction_id = :j order by number desc limit 1"), {"j": jid}).scalar()
        total = counts(conn, jid)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "applications").mkdir(exist_ok=True)
    written = 0
    with use_jurisdiction(jid), Session() as session:
        for fname, header, rows in (("applications.csv", *data_export.applications_rows(session)), ("comments.csv", *data_export.comments_rows(session)), ("timings.csv", *data_export.timings_rows(session))):
            (folder / fname).write_text(data_export.to_csv(header, rows), encoding="utf-8", newline="")
        for project in session.query(Project).order_by(Project.created_at):
            stem = re.sub(r"[^A-Za-z0-9._-]+", "_", project.record_number or project.id)
            (folder / "applications" / f"{stem}.zip").write_bytes(data_export.project_zip(session, project))
            written += 1
    (folder / "settings.json").write_text(json.dumps(settings or {}, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / "members.csv").write_text(data_export.to_csv(["name", "email", "role"], [list(m) for m in members]), encoding="utf-8", newline="")
    (folder / "README.txt").write_text(
        f"Data of {name} ({slug}), exported {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC.\n\napplications.csv, comments.csv, timings.csv: one row per application, comment, and review round.\n"
        f"applications/: {written} ZIP files, one per application (its files, comments and activity).\nsettings.json: the county's settings. members.csv: its staff.\n\nRows by table:\n"
        + "".join(f"  {t}: {n}\n" for t, n in sorted(total.items())), encoding="utf-8")
    return {"applications": written, "folder": str(folder)}


# ---------- delete ----------

def plan(slug):
    with owner().connect() as conn:
        jid, name = county(conn, slug)
        originals, prefixes = storage_keys(conn, jid)
        return {"slug": slug, "name": name, "tables": counts(conn, jid), "original_files": len(originals), "storage_prefixes": len(prefixes)}


def delete(slug, confirm, returned):
    if confirm != slug:
        sys.exit("Refused: --confirm must repeat the county's slug exactly.")
    if not (returned or "").strip() or len(returned.strip()) < 8:
        sys.exit("Refused: --returned must say who received the export and when (at least a few words).")
    engine = owner()
    with engine.connect() as conn:
        jid, name = county(conn, slug)
        originals, prefixes = storage_keys(conn, jid)
        before = counts(conn, jid)
    with engine.begin() as conn:
        for guc in GUCS:
            conn.execute(text("select set_config(:g, 'on', true)"), {"g": guc})
        for table, column in CYCLES:
            conn.execute(text(f'update "{table}" set "{column}" = null where jurisdiction_id = :j'), {"j": jid})
        pending = tenant_tables(conn)
        while pending:                                          # children first: a table whose rows another table still points at waits for the next pass
            stuck = []
            for table in pending:
                conn.execute(text("savepoint s"))
                try:
                    conn.execute(text(f'delete from "{table}" where jurisdiction_id = :j'), {"j": jid})
                    conn.execute(text("release savepoint s"))
                except Exception as e:
                    conn.execute(text("rollback to savepoint s"))
                    if "foreign key" not in str(e).lower():
                        raise
                    stuck.append(table)
            if len(stuck) == len(pending):
                raise RuntimeError(f"Could not delete {stuck}: rows elsewhere still point at them. Nothing was changed.")
            pending = stuck
        conn.execute(text("delete from jurisdictions where id = :j"), {"j": jid})
        left = {t: n for t in tenant_tables(conn) if (n := conn.execute(text(f'select count(*) from "{t}" where jurisdiction_id = :j'), {"j": jid}).scalar())}
        if left:
            raise RuntimeError(f"Rows of the county remain in {left}. Nothing was changed.")
        payload = {"slug": slug, "name": name, "rows": sum(before.values()), "returned": returned.strip()[:200]}        # in this transaction: the log and the deletion stand or fall together
        conn.execute(text("insert into platform_events (id, event, target, payload, created_at) values (:i, 'county.exited', :t, cast(:p as jsonb), now())"),
                     {"i": str(uuid.uuid4()), "t": f"jurisdiction:{jid}", "p": json.dumps(payload)})
    removed = 0
    with engine.connect() as conn:
        for key in originals:
            if not conn.execute(text("select count(*) from files where object_key = :k"), {"k": key}).scalar():       # uploads are stored once per content: another county may hold this one
                storage.delete(key)
                removed += 1
    for prefix in prefixes:
        if prefix.startswith("previews/"):
            sha = prefix[len("previews/"):-1]
            with engine.connect() as conn:
                if conn.execute(text("select count(*) from files where object_key = :k"), {"k": f"files/{sha}"}).scalar():
                    continue
        storage.delete_prefix(prefix)
    return certificate(slug, name, returned, before, removed)


def certificate(slug, name, returned, before, removed):
    when = datetime.now(timezone.utc)
    lines = [f"Deletion of the data of {name} ({slug})", f"Done {when:%Y-%m-%d %H:%M} UTC.", f"Export returned to: {returned.strip()}", "",
             f"Rows deleted: {sum(before.values())} in {len(before)} tables.", f"Original files deleted from storage: {removed} (a file another county also holds is kept for that county).",
             "Also deleted: page previews, corrections reports, stamped copies, the county's logo, its settings, its activity log and its staff memberships.",
             "Not deleted: people's accounts (an account belongs to the person, who may have applied in other counties); the platform's audit record that this county left (no county data).",
             "Backups: copies in our backups are removed when they age out of the backup cycle."]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m app.county_exit")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("slug"); e.add_argument("folder")
    sub.add_parser("plan").add_argument("slug")
    d = sub.add_parser("delete"); d.add_argument("slug"); d.add_argument("--confirm", required=True); d.add_argument("--returned", required=True)
    args = p.parse_args(argv)
    if args.cmd == "export":
        print(json.dumps(export(args.slug, args.folder), indent=2))
    elif args.cmd == "plan":
        print(json.dumps(plan(args.slug), indent=2))
    else:
        print(delete(args.slug, args.confirm, args.returned))


if __name__ == "__main__":
    main()
