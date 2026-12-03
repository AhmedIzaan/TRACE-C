"""The demo's sample shortcut (T10.8; app/demo_replay.py, hooked into jobs.run_extraction). No Gemini calls.

Needs the sample files and a snapshot (`cache/demo_samples/`: scripts/make_demo_samples.py, then `python -m app.demo_replay save <project>`),
a worker, and the source project of the snapshot still in the database (its results are the reference). Run in the container:

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test83_demo_replay.py

1. `find` matches only the exact set of (sample file, slot): not one file of the pair, not the pair in other slots, not other files.
2. A project with the two samples in their slots, under other file names, is extracted through the shortcut: every step 1-5 is marked replayed, it takes seconds,
   and no model call is logged.
3. The copy equals the source: the same number of rows in every table, every reference (columns and ids inside JSON) points into the
   new version and none to the source, the files carry the bookmark outline, and the checks on the documents found the same findings
   (fingerprints; `completeness` reads the application's answers, so it is left out).
4. Cleanup: the project is removed.
"""
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from types import SimpleNamespace  # noqa: E402

from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import config, demo_replay, demo_samples  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def q(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).all()


def main():
    samples = demo_samples.samples()
    snaps = demo_replay.load()
    assert samples and snaps, "no samples or no snapshot in cache/demo_samples (see the docstring)"
    snap = snaps[-1]
    print("1. which uploads match")
    files = [SimpleNamespace(sha256=f["sha256"], slot=f["slot"]) for f in snap["files"]]
    check(demo_replay.find(files) is snap or demo_replay.find(files)["made"] == snap["made"], "the snapshot's own files in their slots match")
    check(demo_replay.find(files[:1]) is None, "one file of the set does not")
    check(demo_replay.find([SimpleNamespace(sha256=f.sha256, slot="other") for f in files]) is None, "the files in other slots do not")
    check(demo_replay.find(files + [SimpleNamespace(sha256="0" * 64, slot="other")]) is None, "the set plus another file does not")

    print("2. a project of the samples goes through the shortcut")
    c = authkit.admin_client("demo")
    pid = c.post("/projects", json={"name": "t83 sample shortcut", "jurisdiction": "demo"}).json()["id"]
    try:
        by_sha = {s["sha256"]: s for s in samples}
        for n, f in enumerate(snap["files"]):           # under other names: only the content and the slot count
            s = by_sha[f["sha256"]]
            r = c.post(f"/projects/{pid}/files", data={"slot": f["slot"]},
                       files={"file": (f"renamed by the visitor {n}.pdf", (config.DEMO_SAMPLES_DIR / s["file"]).read_bytes(), "application/pdf")})
            assert r.status_code == 201, r.text
        while c.get(f"/projects/{pid}/intake").json()["status"] == "checking":
            time.sleep(1)
        c.patch(f"/projects/{pid}", json={"warnings_accepted": True})
        start = time.time()
        job_id = c.post(f"/projects/{pid}/extract").json()["id"]
        while (job := c.get(f"/jobs/{job_id}").json())["status"] not in ("done", "failed"):
            time.sleep(1)
        took = time.time() - start
        check(job["status"] == "done", f"the extraction finished ({job.get('error')})")
        summary = job["summary"]
        check(all(summary[k].get("replayed") for k in demo_replay.STEPS) and "replayed" not in summary["agents"],
              "steps 1-5 were copied, the checks ran")
        check(took < 60 + config.DEMO_PROCESSING_SECONDS, f"it took {took:.0f} s")
        check(q("select count(*) from llm_calls where project_id = :p", p=pid)[0][0] == 0, "no model call is logged")

        print("3. the copy equals the source")
        version = q("select version_id from jobs where id = :j", j=job_id)[0][0]
        for model in demo_replay.TABLES:
            t = model.__tablename__
            n = q(f"select count(*) from {t} where version_id = :v", v=version)[0][0]
            check(n == len(snap["rows"][t]), f"{t}: {n} rows, as in the snapshot")
        source_ids = {snap["version_id"], snap["project_id"]} | {f["id"] for f in snap["files"]} | {r["id"] for rows in snap["rows"].values() for r in rows}
        leaked = []
        for model in demo_replay.TABLES:
            for row in q(f"select row_to_json(x)::text from {model.__tablename__} x where version_id = :v", v=version):
                leaked += [i for i in source_ids if i in row[0]]
        check(not leaked, f"no reference to the source's rows is left ({len(leaked)})")
        dangling = q("""select count(*) from statements s left join pages p on p.id = s.page_id and p.version_id = s.version_id where s.version_id = :v and p.id is null""", v=version)[0][0] \
            + q("""select count(*) from links l left join pages p on p.id = l.to_page_id where l.version_id = :v and l.to_page_id is not null and p.version_id is distinct from l.version_id""", v=version)[0][0] \
            + q("""select count(*) from facts f left join documents d on d.id = f.document_id where f.version_id = :v and d.version_id is distinct from f.version_id""", v=version)[0][0]
        check(dangling == 0, "statements, links and facts point to pages and documents of the new version")
        outlines = [json.loads(r[0]) for r in q("select coalesce(info->'outline', 'null')::text from files where version_id = :v", v=version)]
        check(all(o is not None for o in outlines), "the files carry their bookmark outlines")
        # `completeness` reads the application's answers (which documents are required), not the documents: this project's answers are not
        # the source's, so it is left out; every other check reads only the extracted results.
        sql = "select fingerprint from findings where version_id = :v and agent <> 'completeness'"
        mine = {r[0] for r in q(sql, v=version)}
        source = {r[0] for r in q(sql, v=snap["version_id"])}
        check(mine and mine == source, f"the checks on the documents found the same {len(mine)} findings as on the source")
    finally:
        with owner.begin() as conn:
            conn.execute(text("select set_config('app.purge_activity', 'on', true)"))
            conn.execute(text("select set_config('app.purge_decisions', 'on', true)"))
            conn.execute(text("delete from activity where project_id = :p"), {"p": pid})
            conn.execute(text("delete from projects where id = :p"), {"p": pid})
    check(not q("select 1 from projects where id = :p", p=pid), "cleanup: the project is gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
