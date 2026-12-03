"""Smoke check of the demo (T10.8): the sample files are processed with no model call. Run where the demo is served:

    docker compose exec -T api python /code/scripts/demo_check.py          (needs the scripts folder in the container, see below)
    docker compose run --rm --no-deps -T -v "$PWD/scripts:/code/scripts" -v "$PWD/cache:/code/cache" -e DEMO_LOGIN=1 api python /code/scripts/demo_check.py

    ... demo_check.py --full     (also bypass the sample shortcut and run every step: proves the cache alone answers everything; minutes)

It logs in with the county admin's demo button, makes a project, uploads every sample file into its slot (the API checks each is a sample),
runs the extraction on the worker and waits for it. By default the run must take the sample shortcut (app/demo_replay.py: steps 1-5
copied from the snapshot, seconds). With --full every step runs; every model question must be answered from the cache
(`gemini_cache_misses` 0 in every step, no `llm_calls` row of the project that missed). Either way the checks must find something. The
project is removed again at the end. Exit status 0 when all is well.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, "/code/backend")
sys.path.insert(0, "/code")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import pymupdf  # noqa: E402

from app import config, demo_replay, demo_samples  # noqa: E402
from app.main import app  # noqa: E402

config.WRITES_PER_MINUTE = 0
ORIGIN = config.CORS_ORIGINS[0] if config.CORS_ORIGINS else "http://localhost:3000"


def fail(message):
    print("FAIL:", message)
    sys.exit(1)


def main():
    if os.environ.get("GEMINI_OFFLINE") != "1":
        fail("GEMINI_OFFLINE is not 1 here: a cache miss could become a model call. Run this where the demo runs.")
    full = "--full" in sys.argv
    samples = demo_samples.samples()
    if not samples:
        fail(f"no samples in {config.DEMO_SAMPLES_DIR} (scripts/make_demo_samples.py)")
    if not demo_replay.load():
        fail(f"no snapshot in {demo_replay.path()}: the shortcut is off (python -m app.demo_replay save <project>)")
    c = TestClient(app, headers={"Origin": ORIGIN, "X-Jurisdiction": config.DEMO_COUNTY})
    r = c.post("/auth/demo", json={"account": "admin"})
    if r.status_code != 200:
        fail(f"the county admin's demo login: {r.status_code} {r.text}")
    p = c.post("/projects", json={"name": "Demo smoke check (removed at the end)", "jurisdiction": config.DEMO_COUNTY})
    if p.status_code != 201:
        fail(f"new project: {p.status_code} {p.text}")
    pid = p.json()["id"]
    try:
        check(c, pid, samples, full)
    finally:
        remove(pid)


def check(c, pid, samples, full):
    slots = {f["sha256"]: f["slot"] for f in demo_replay.load()[-1]["files"]}
    for s in samples:
        data = (config.DEMO_SAMPLES_DIR / s["file"]).read_bytes()
        r = c.post(f"/projects/{pid}/files", data={"slot": slots.get(s["sha256"], s["slot"])}, files={"file": (s["file"], data, "application/pdf")})
        if r.status_code != 201 or r.json()["status"] == "blocked":
            fail(f"upload of {s['file']}: {r.status_code} {r.text[:300]}")
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Not one of the demo's sample files")
    rejected = c.post(f"/projects/{pid}/files", data={"slot": "other"}, files={"file": ("other.pdf", doc.tobytes(), "application/pdf")})
    if rejected.status_code != 201 or [x["code"] for x in rejected.json()["checks"] if x["level"] == "blocked"] != ["not_a_sample"]:
        fail(f"a file that is not a sample was not refused: {rejected.status_code} {rejected.text[:300]}")
    c.delete(f"/files/{rejected.json()['id']}")
    for _ in range(900):
        report = c.get(f"/projects/{pid}/intake").json()
        if report["status"] != "checking":
            break
        time.sleep(2)
    else:
        fail("the intake checks did not finish (is a worker running?)")
    c.patch(f"/projects/{pid}", json={"warnings_accepted": True})
    r = c.post(f"/projects/{pid}/extract", params={"steps": [k for k in ("pages", "documents", "sheets", "reports", "facts", "agents")]} if full else None)
    if r.status_code != 202:
        fail(f"extraction: {r.status_code} {r.text}")
    job_id, start = r.json()["id"], time.time()
    while (job := c.get(f"/jobs/{job_id}").json())["status"] not in ("done", "failed"):
        if time.time() - start > 3600:
            fail("the extraction did not finish within an hour")
        time.sleep(5)
    summary = job.get("summary") or {}
    misses = {k: v.get("gemini_cache_misses") for k, v in summary.items() if isinstance(v, dict) and v.get("gemini_cache_misses")}
    asks = sum(v.get("gemini_asks", 0) for v in summary.values() if isinstance(v, dict))
    findings = (summary.get("agents") or {}).get("findings", 0)
    with create_engine(config.MIGRATION_DATABASE_URL).connect() as conn:
        missed_rows = conn.execute(text("select count(*) from llm_calls where project_id = :p and not cache_hit"), {"p": pid}).scalar()
    replayed = all((summary.get(k) or {}).get("replayed") for k in demo_replay.STEPS)
    print(json.dumps({"status": job["status"], "seconds": round(time.time() - start), "shortcut": replayed, "model_questions": asks,
                      "cache_misses": misses, "missed_rows": missed_rows, "findings": findings}))
    if job["status"] != "done":
        fail(f"the extraction failed: {job.get('error')}")
    if replayed == full:
        fail("the run took the shortcut" if full else "the run did not take the sample shortcut (do the samples and slots match the snapshot?)")
    if misses or missed_rows:
        fail("some model questions were not in the cache (the cache or the samples do not match this code)")
    if not asks or not findings:
        fail("nothing was asked or found: is GEMINI_VISION=1 set?")
    print("OK: " + ("every step ran, all model answers from the cache" if full else "the samples took the shortcut, no model call"))


def remove(pid):
    """The smoke project and everything of it, as the owner (as validation/seed_demo.py reset does)."""
    owner = create_engine(config.MIGRATION_DATABASE_URL)
    with owner.begin() as conn:
        conn.execute(text("select set_config('app.purge_activity', 'on', true)"))
        conn.execute(text("select set_config('app.purge_decisions', 'on', true)"))
        conn.execute(text("delete from activity where project_id = :p"), {"p": pid})
        conn.execute(text("delete from projects where id = :p"), {"p": pid})
    # Stored files and page previews are kept: they are filed by content and shared with every upload of the same sample.


if __name__ == "__main__":
    main()
