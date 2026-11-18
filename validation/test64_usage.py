"""T10.1 checks: AI usage for a county (`GET /usage`, `app/usage.py`). No Gemini calls: the call records are written directly.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test64_usage.py

1. Calls, API calls (not from the cache), cache hits and the cache share; tokens counted for API calls only (a cache hit costs nothing); failed calls; by day, by step and by model.
2. Money: no price configured means `cost_usd` is null (never invented); with a price for every model used it is tokens times price; a model without a price keeps the total null.
3. The window; only a county admin reads it (a lead and a reviewer cannot); it shows only this county's calls.
"""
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
from app import usage  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    saved = usage.prices
    try:
        admin, alice = w.admin, w.alice
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)
        pid = admin.post("/projects", json={"name": "Usage house", "jurisdiction": "x"}).json()["id"]
        v = t.scalar("select id from versions where project_id = :p", p=pid)
        now = datetime.now(timezone.utc)

        def call(step, model, hit, ti, to, age=0, error=None, secs=1.0):
            with t.owner.begin() as c:
                c.execute(text("insert into llm_calls (id, jurisdiction_id, project_id, version_id, step, label, model, cache_hit, tokens_in, tokens_out, seconds, error, created_at) "
                               "values (:i, :j, :p, :v, :s, 'x', :m, :h, :ti, :to, :sec, :e, :at)"),
                          {"i": str(uuid.uuid4()), "j": w.id, "p": pid, "v": v, "s": step, "m": model, "h": hit, "ti": ti, "to": to, "sec": secs, "e": error, "at": now - timedelta(days=age)})

        call("sheets", "model-a", False, 1000, 100)
        call("sheets", "model-a", False, 2000, 200)
        call("sheets", "model-a", True, 5000, 500)          # from the cache: no tokens counted
        call("facts", "model-a", False, 500, 50, error="boom")
        call("facts", "model-b", False, 1000, 10, age=3)
        call("sheets", "model-a", False, 9999, 999, age=100)   # outside the window

        print("the numbers")
        usage.prices = lambda: {}
        r = admin.get("/usage")
        j = r.json()
        tot = j["total"]
        check(r.status_code == 200 and j["days"] == 30, "a county admin reads it (30 days)")
        check(tot["calls"] == 5 and tot["api_calls"] == 4 and tot["cache_hits"] == 1 and tot["failed"] == 1 and tot["cache_share"] == 0.2, f"five calls: four to the API, one from the cache, one failed ({tot})")
        check(tot["tokens_in"] == 4500 and tot["tokens_out"] == 360, "tokens are counted for the API calls only")
        steps = {s["step"]: s for s in j["by_step"]}
        check(steps["sheets"]["calls"] == 3 and steps["sheets"]["api_calls"] == 2 and steps["facts"]["api_calls"] == 2, "by step")
        check({m["model"] for m in j["by_model"]} == {"model-a", "model-b"} and len(j["by_day"]) == 2 and j["by_day"][-1]["calls"] == 4, "by model and by day")
        check(tot["cost_usd"] is None and tot["cost_known_for"] == {"priced_calls": 0, "unpriced_calls": 4}, "no price configured: the cost is null, not invented")

        print("money")
        usage.prices = lambda: {"model-a": {"in": 1.0, "out": 2.0}}
        check(admin.get("/usage").json()["total"]["cost_usd"] is None, "a price for one model of two: the total stays null")
        usage.prices = lambda: {"model-a": {"in": 1.0, "out": 2.0}, "model-b": {"in": 3.0, "out": 4.0}}
        tot = admin.get("/usage").json()["total"]
        check(tot["cost_usd"] == round((3500 * 1.0 + 350 * 2.0 + 1000 * 3.0 + 10 * 4.0) / 1e6, 4) and tot["cost_known_for"]["unpriced_calls"] == 0, "with every model priced: tokens times price")
        check(usage.cost("model-a", 1000, 1000, {"model-a": {"in": None, "out": 1}}) is None, "a price with a missing side is no price")

        print("window and who")
        check(admin.get("/usage", params={"days": 1}).json()["total"]["calls"] == 4, "a one-day window")
        check(admin.get("/usage", params={"days": 365}).json()["total"]["calls"] == 6, "a year takes in the old call")
        check(admin.get("/usage", params={"days": 0}).status_code == 422, "days must be 1 or more: 422")
        check(lead.get("/usage").status_code == 403 and rev.get("/usage").status_code == 403, "a lead and a reviewer cannot")
        check(alice.get("/usage").status_code in (403, 404), "nor the applicant")
    finally:
        usage.prices = saved
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
