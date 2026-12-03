"""The demo's sample shortcut (T10.8): an application whose files are exactly a set of sample files gets the stored results of an earlier
extraction of those same files instead of running steps 1-5 again. The inputs are identical byte for byte, so the results are the ones
the pipeline would make; only the time is saved (the model answers were already cached, but drawing 44 large sheets as images for OCR,
previews and the cache keys took minutes). The checks (step 6) still run as usual on the copied results.

    python -m app.demo_replay save <project id>     # keep that project's newest finished extraction as a snapshot (owner database URL)
    python -m app.demo_replay list                  # the snapshots kept

Snapshots live in `config.DEMO_SAMPLES_DIR / "replay.json.gz"` (git-ignored `cache/`, carried by the demo bundle), one per set of
(sample file SHA-256, document slot). Every file of a snapshot must be a sample (`manifest.json`). A version whose stored files do not
match a snapshot exactly runs the normal pipeline. Page previews are not copied: they are filed by content (`previews/<sha256>/`) and
already exist for the sample files. Make the snapshot again after a change to steps 1-5, or the copy shows the old results.
"""
import gzip
import json
import sys
from datetime import datetime

from sqlalchemy import DateTime, create_engine, delete, insert, select, text

from . import config, demo_samples
from .models import Block, DocTable, Document, Fact, Link, Page, Region, Section, Sheet, Statement, SubmittedFile, new_id

# In insert order: each table's references point to tables before it (sections to themselves: parents first).
TABLES = [Document, Page, Block, Section, DocTable, Sheet, Region, Statement, Link, Fact]
STEPS = ["pages", "documents", "sheets", "reports", "facts"]          # the extraction steps whose results a snapshot holds
OWN = {"jurisdiction_id", "project_id", "version_id"}


def path():
    return config.DEMO_SAMPLES_DIR / "replay.json.gz"


def load():
    p = path()
    if not p.is_file():
        return []
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        return json.load(fh)["snapshots"]


def _key(pairs):
    return sorted([sha, slot] for sha, slot in pairs)


def find(files):
    """The snapshot for exactly these stored files (by content and slot), or None. Only sample files can match."""
    if not files or not all(demo_samples.is_sample(f.sha256) for f in files):
        return None
    want = _key((f.sha256, f.slot) for f in files)
    return next((s for s in load() if _key((f["sha256"], f["slot"]) for f in s["files"]) == want), None)


def _columns(model):
    return [c for c in model.__table__.columns if c.computed is None and c.name not in OWN]


def _remap(value, ids):
    if isinstance(value, str):
        return ids.get(value, value)
    if isinstance(value, list):
        return [_remap(v, ids) for v in value]
    if isinstance(value, dict):
        return {k: _remap(v, ids) for k, v in value.items()}
    return value


def replay(session, job, project, files, snap):
    """Put the snapshot's rows into this version (new ids, every reference and every id inside JSON mapped to them) and the files'
    bookmark outlines on the files. Replaces the version's earlier rows of those tables. Returns the snapshot's step summaries."""
    by_content = {(f.sha256, f.slot): f for f in files}
    ids = {snap["project_id"]: project.id, snap["version_id"]: job.version_id}
    for source in snap["files"]:
        target = by_content[(source["sha256"], source["slot"])]
        ids[source["id"]] = target.id
        target.info = {**(target.info or {}), "outline": source["outline"]}
    for model in reversed(TABLES):
        session.execute(delete(model).where(model.version_id == job.version_id))
    for rows in snap["rows"].values():
        for row in rows:
            ids[row["id"]] = new_id()
    own = {"jurisdiction_id": job.jurisdiction_id, "project_id": project.id, "version_id": job.version_id}
    for model in TABLES:
        times = {c.name for c in _columns(model) if isinstance(c.type, DateTime)}
        rows = snap["rows"].get(model.__tablename__, [])
        if model is Section:
            rows = sorted(rows, key=lambda r: (r["document_id"], r["order"]))
        out = []
        for row in rows:
            new = {k: (datetime.fromisoformat(v) if k in times and v else _remap(v, ids)) for k, v in row.items()}
            new["id"] = ids[row["id"]]
            out.append({**new, **own})
        for start in range(0, len(out), 500):
            session.execute(insert(model), out[start:start + 500])
    session.flush()
    return {k: {**snap["summary"][k], "replayed": True} for k in STEPS if k in snap["summary"]}


# ---------- making snapshots (operator tool, owner database URL) ----------

def _plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


def save(project_id):
    owner = create_engine(config.MIGRATION_DATABASE_URL)
    with owner.connect() as conn:
        job = conn.execute(text("select id, version_id, project_id, summary from jobs where project_id = :p and kind = 'extraction' and status = 'done' "
                                "order by finished_at desc limit 1"), {"p": project_id}).mappings().first()
        if job is None:
            sys.exit("That project has no finished extraction.")
        missing = [k for k in STEPS if k not in (job["summary"] or {})]
        if missing:
            sys.exit(f"Its newest extraction did not run every step (missing {missing}); run a full extraction first.")
        files = conn.execute(select(SubmittedFile.id, SubmittedFile.sha256, SubmittedFile.slot, SubmittedFile.info)
                             .where(SubmittedFile.version_id == job["version_id"], SubmittedFile.object_key.is_not(None),
                                    SubmittedFile.status != "blocked")).mappings().all()
        not_samples = [f["sha256"][:10] for f in files if not demo_samples.is_sample(f["sha256"])]
        if not files or not_samples:
            sys.exit(f"Every file must be a sample file (manifest.json); these are not: {not_samples or 'no files'}")
        rows = {}
        for model in TABLES:
            cols = _columns(model)
            rows[model.__tablename__] = [{c.name: _plain(r[c.name]) for c in cols}
                                         for r in conn.execute(select(*cols).where(model.version_id == job["version_id"])).mappings()]
    snap = {"project_id": job["project_id"], "version_id": job["version_id"], "made": datetime.now().isoformat(timespec="seconds"),
            "files": [{"id": f["id"], "sha256": f["sha256"], "slot": f["slot"], "outline": (f["info"] or {}).get("outline", [])} for f in files],
            "summary": {k: job["summary"][k] for k in STEPS}, "rows": rows}
    key = _key((f["sha256"], f["slot"]) for f in snap["files"])
    kept = [s for s in load() if _key((f["sha256"], f["slot"]) for f in s["files"]) != key] + [snap]
    path().parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path(), "wt", encoding="utf-8") as fh:
        json.dump({"snapshots": kept}, fh)
    print(f"snapshot saved ({len(files)} files, " + ", ".join(f"{k} {len(v)}" for k, v in rows.items()) + f") -> {path()}")


def listing():
    for s in load():
        names = {x["sha256"]: x["file"] for x in demo_samples.samples()}
        print(s["made"], "; ".join(f"{names.get(f['sha256'], f['sha256'][:10])} as {f['slot']}" for f in s["files"]),
              "|", ", ".join(f"{k} {len(v)}" for k, v in s["rows"].items()))


if __name__ == "__main__":
    mode, *rest = sys.argv[1:] or ["list"]
    if mode == "save" and rest:
        save(rest[0])
    elif mode == "list":
        listing()
    else:
        sys.exit(__doc__)
