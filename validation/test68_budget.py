"""T10.1 / G3 checks: the county's monthly AI budget (`app/budget.py`, `config/budgets.yaml`). No Gemini calls: the model steps are held before any call, and the others are not model steps.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test68_budget.py

1. The count: model calls to the provider this month; answers from the cache, failed calls and last month's calls are not counted; the county's own number beats the default; 0 is no limit; warn and reached flags.
2. Reading it: GET /usage carries the budget; GET /projects/{id}/budget gives the estimate (pages x calls per page) and whether a full run would go over; only people who may run extraction read it.
3. The hold: at the limit an extraction run of a model step ends as a failed job with a plain message and an activity event, before any call; a step that uses no model, and a cache-only run, are not held;
   below the limit nothing is held; raising the number lets the same job run again.
"""
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import budget, jobs  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    saved, env = budget.settings, {k: os.environ.get(k) for k in ("GEMINI_VISION", "GEMINI_OFFLINE")}
    try:
        admin = w.admin
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        rev = rev_u.client(w.slug)
        pid = admin.post("/projects", json={"name": "Budget house", "jurisdiction": "x"}).json()["id"]
        version = t.scalar("select id from versions where project_id = :p", p=pid)
        now = datetime.now(timezone.utc)
        config = {"default_calls_per_month": 10, "warn_at": 0.8, "calls_per_page": 2.0, "counties": {}}
        budget.settings = lambda: dict(config)

        def call(hit=False, error=None, age_days=0):
            with t.owner.begin() as c:
                c.execute(text("insert into llm_calls (id, jurisdiction_id, project_id, version_id, step, label, model, cache_hit, tokens_in, tokens_out, seconds, error, created_at) "
                               "values (:i, :j, :p, :v, 'sheets', 'x', 'm', :h, 1, 1, 1, :e, :at)"),
                          {"i": str(uuid.uuid4()), "j": w.id, "p": pid, "v": version, "h": hit, "e": error, "at": now - timedelta(days=age_days)})

        def status():
            return admin.get("/usage").json()["budget"]

        print("counting")
        check(status()["used"] == 0 and status()["limit"] == 10 and not status()["warn"] and not status()["reached"], "nothing used: limit 10")
        for _ in range(6):
            call()
        call(hit=True)
        call(error="boom")
        call(age_days=40)
        s = status()
        check(s["used"] == 6 and s["remaining"] == 4 and s["share"] == 0.6 and not s["warn"], f"six counted; the cache hit, the failed call and last month's are not ({s})")
        for _ in range(2):
            call()
        s = status()
        check(s["used"] == 8 and s["warn"] and not s["reached"], "at 80%: a warning")
        config["counties"] = {w.slug: 100}
        check(status()["limit"] == 100 and not status()["warn"], "the county's own number beats the default")
        config["counties"] = {w.slug: 0}
        s = status()
        check(s["limit"] == 0 and s["share"] is None and s["remaining"] is None and not s["reached"], "0: no limit")
        config["counties"] = {}
        call(); call()
        check(status()["reached"] and status()["remaining"] == 0, "at the limit: reached")

        print("reading")
        e = admin.get(f"/projects/{pid}/budget").json()
        pages = t.scalar("select count(*) from pages where version_id = :v", v=version)
        check(e["pages"] == pages and e["calls"] == pages * 2 and e["budget"]["reached"] and e["would_exceed"] is True, f"the estimate is pages x 2 ({e['pages']} pages); a run would go over")
        config["default_calls_per_month"] = 100000
        check(admin.get(f"/projects/{pid}/budget").json()["would_exceed"] is False, "plenty left: would not exceed")
        config["default_calls_per_month"] = 10
        check(admin.get("/projects/nope/budget").status_code == 404, "an unknown application: 404")
        check(w.alice.get(f"/projects/{pid}/budget").status_code in (403, 404), "the applicant cannot read it")

        print("the hold")
        os.environ["GEMINI_VISION"], os.environ["GEMINI_OFFLINE"] = "1", "0"

        def job(steps):
            jid = str(uuid.uuid4())
            with t.owner.begin() as c:
                c.execute(text("insert into jobs (id, jurisdiction_id, project_id, version_id, kind, status, progress, gemini_calls, created_at, steps, summary) values (:i, :j, :p, :v, 'extraction', 'queued', 0, 0, now(), cast(:s as jsonb), '{}'::jsonb)"),
                          {"i": jid, "j": w.id, "p": pid, "v": version, "s": __import__("json").dumps(steps)})
            return jid

        def run(steps):
            jid = job(steps)
            try:
                jobs.run_extraction(jid, w.id)
            except Exception:
                pass
            return t.owner.connect().execute(text("select status, error, gemini_calls from jobs where id = :i"), {"i": jid}).first()

        r = run(["sheets"])
        check(r.status == "failed" and "AI budget" in r.error and "Re-run" in r.error and (r.gemini_calls or 0) == 0, f"at the limit a model step is held: {r.error[:90] if r.error else r}")
        check(t.scalar("select count(*) from activity where jurisdiction_id = :j and event = 'extraction.failed' and payload->>'error' like '%AI budget%'", j=w.id) >= 1, "and it is in the activity log")
        r = run(["facts"])
        check(r.status == "failed" and "AI budget" in r.error, "the other model step too")
        r = run(["documents"])
        check(r.status == "done", "a step that uses no model is not held")
        os.environ["GEMINI_OFFLINE"] = "1"
        r = run(["sheets"])
        check("AI budget" not in (r.error or ""), "a cache-only run is not held")
        os.environ["GEMINI_OFFLINE"] = "0"
        config["default_calls_per_month"] = 100000
        r = run(["sheets"])
        check("AI budget" not in (r.error or ""), "below the limit nothing is held (raising the number lets the job run)")
    finally:
        budget.settings = saved
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
