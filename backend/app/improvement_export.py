"""Collect the examples counties allowed us to keep, to improve our checks (B6, T10.7). An operator tool, run by us with the database owner's URL: no web route, so nothing over HTTP can reach it.

    python -m app.improvement_export export             # reconcile every county whose switch is on into the set
    python -m app.improvement_export status             # what the set holds, per county, and who has the switch on
    python -m app.improvement_export remove <slug>      # take one county's examples out of the set (withdrawal)

The set is `examples.jsonl` in `IMPROVEMENT_DIR` (default `cache/improvement`, which is not in git): one line per finding a county's staff decided, with the finding's kind, severity and discipline,
the decision, and the sentence, reason and edited wording with identifying text removed (`app/improvement.py: scrub`). No project, application, person or record id; the county's slug (`source`) so a
withdrawal can be honoured; a stable `key` per finding and a `ref` to the decision it shows.

What the county agreed to, and what the tool does about it:
- **Only while the switch is on.** A county with the switch off is skipped; what it already gave stays until `remove` (the terms say nothing new is copied, and that copies already used in a published result
  leave the next release).
- **Never retroactive.** Only decisions made on or after the date of the written agreement (`data_use.agreed_on`, from the start of that day, UTC).
- **One example per finding, the latest decision.** Each run rebuilds the county's lines from the county's own records: a changed decision replaces the old line, a finding that was reopened leaves the
  set, a second run changes nothing. Other counties' lines are never touched.
- **Logged.** Every run writes `data_use.exported` (and `remove` writes `data_use.removed`) to the platform audit log with the county's slug and counts only.
"""
import argparse
import json
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from . import config, county_settings, improvement, settingscontent
from .db import Session, use_jurisdiction

FILE = "examples.jsonl"


def directory(folder=None):
    return Path(folder or config.IMPROVEMENT_DIR)


def read(folder=None):
    path = directory(folder) / FILE
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write(rows, folder=None):
    folder = directory(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (FILE + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(folder / FILE)                              # a half-written file never replaces the set


def owner():
    return create_engine(config.MIGRATION_DATABASE_URL)


def log(conn, event, slug, jid, payload):
    conn.execute(text("insert into platform_events (id, event, target, payload, created_at) values (:i, :e, :t, cast(:p as jsonb), now())"),
                 {"i": str(uuid.uuid4()), "e": event, "t": f"jurisdiction:{jid}", "p": json.dumps({"slug": slug, **payload})})


def agreed_since(content):
    d = settingscontent.parse_date((content.get("data_use") or {}).get("agreed_on"))
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc) if d else None


def export(folder=None):
    """Reconcile every county that has the switch on. Returns `{slug: {"examples": n, "added": a, "removed": r}}` for the counties looked at."""
    engine = owner()
    with engine.connect() as conn:
        counties = conn.execute(text("select id, slug from jurisdictions order by slug")).all()
    rows = read(folder)
    report = {}
    pending = []
    for jid, slug in counties:
        with use_jurisdiction(jid), Session() as session:
            content = county_settings.content_now(session)
            if not settingscontent.improve_checks_allowed(content):
                continue
            since = agreed_since(content)
            if since is None:
                continue                                    # on without a date cannot happen through the API; if it did, nothing is taken
            wanted = {e["key"]: {**e, "source": slug} for e in improvement.examples(session, since=since, keyed=True)}
        mine = {r["key"]: r for r in rows if r["source"] == slug}
        added = sum(1 for k, e in wanted.items() if k not in mine)
        changed = sum(1 for k, e in wanted.items() if k in mine and mine[k] != e)
        removed = sum(1 for k in mine if k not in wanted)
        rows = [r for r in rows if r["source"] != slug] + [wanted[k] for k in sorted(wanted)]
        report[slug] = {"examples": len(wanted), "added": added, "changed": changed, "removed": removed}
        pending.append((jid, slug, report[slug]))
    rows.sort(key=lambda r: (r["source"], r["key"]))
    write(rows, folder)
    with engine.begin() as conn:
        for jid, slug, counts in pending:
            log(conn, "data_use.exported", slug, jid, counts)
    return report


def status(folder=None):
    engine = owner()
    rows = read(folder)
    held = Counter(r["source"] for r in rows)
    out = {}
    with engine.connect() as conn:
        counties = conn.execute(text("select id, slug from jurisdictions order by slug")).all()
    for jid, slug in counties:
        with use_jurisdiction(jid), Session() as session:
            content = county_settings.content_now(session)
        use = content.get("data_use") or {}
        if use.get("improve_checks") or held[slug]:
            out[slug] = {"switch_on": bool(use.get("improve_checks")), "agreed_on": use.get("agreed_on"), "examples_held": held[slug]}
    return out


def remove(slug, folder=None):
    """Take a county's examples out of the set (the county withdrew, or asked). Returns how many were removed."""
    engine = owner()
    with engine.connect() as conn:
        row = conn.execute(text("select id from jurisdictions where slug = :s"), {"s": slug}).first()
    rows = read(folder)
    kept = [r for r in rows if r["source"] != slug]
    n = len(rows) - len(kept)
    write(kept, folder)
    with engine.begin() as conn:
        log(conn, "data_use.removed", slug, row[0] if row else "unknown", {"removed": n})
    return n


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m app.improvement_export")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("export")
    sub.add_parser("status")
    sub.add_parser("remove").add_argument("slug")
    args = p.parse_args(argv)
    if args.cmd == "export":
        print(json.dumps(export(), indent=2))
    elif args.cmd == "status":
        print(json.dumps(status(), indent=2))
    else:
        print(f"removed {remove(args.slug)} examples of {args.slug}")


if __name__ == "__main__":
    sys.exit(main())
