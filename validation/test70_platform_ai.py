"""T10.1 checks: AI usage across all counties for the platform root (`GET /platform/usage`, `platform_ai_usage`). No Gemini calls: the call records are written directly.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test70_platform_ai.py

1. A root sees each county's model calls, cache answers, failures and tokens, this month's calls against its budget, and totals by day and by step across counties; counts only.
2. Another county's rows are separate; last month's calls count in the window but not in "this month".
3. Only a platform root: a county admin gets 404, no session 401.
"""
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import budget  # noqa: E402
from app.main import app  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    a, b = t.build(), t.build()
    saved = budget.settings
    try:
        budget.settings = lambda: {"default_calls_per_month": 10, "warn_at": 0.8, "calls_per_page": 1.0, "counties": {b.slug: 0}}
        root_u = authkit.new_user(t.owner, "root", root=True)
        root = root_u.client()
        now = datetime.now(timezone.utc)
        month_day = now.replace(day=1, hour=12)

        def call(w, pid, version, step, hit=False, error=None, when=None, ti=100, to=10):
            with t.owner.begin() as c:
                c.execute(text("insert into llm_calls (id, jurisdiction_id, project_id, version_id, step, label, model, cache_hit, tokens_in, tokens_out, seconds, error, created_at) "
                               "values (:i, :j, :p, :v, :s, 'x', 'm', :h, :ti, :to, 1, :e, :at)"),
                          {"i": str(uuid.uuid4()), "j": w.id, "p": pid, "v": version, "s": step, "h": hit, "e": error, "at": when or now, "ti": ti, "to": to})

        ids = {}
        for w in (a, b):
            pid = w.admin.post("/projects", json={"name": "AI house", "jurisdiction": "x"}).json()["id"]
            ids[w.slug] = (pid, t.scalar("select id from versions where project_id = :p", p=pid))
        pa, va = ids[a.slug]
        pb, vb = ids[b.slug]
        for _ in range(4):
            call(a, pa, va, "sheets", when=month_day)
        call(a, pa, va, "facts", when=month_day)
        call(a, pa, va, "sheets", hit=True, when=month_day)
        call(a, pa, va, "sheets", error="boom", when=month_day)
        call(a, pa, va, "sheets", when=now - timedelta(days=45))            # last month: outside the window of 30 days
        for _ in range(3):
            call(b, pb, vb, "sheets", when=month_day)

        print("the view")
        r = root.get("/platform/usage?days=365")
        check(r.status_code == 200, f"a root reads it ({r.status_code})")
        j = r.json()
        ca, cb = ({c["slug"]: c for c in j["counties"]}[w.slug] for w in (a, b))
        check(ca["api_calls"] == 6 and ca["cache_hits"] == 1 and ca["failed"] == 1 and ca["tokens_in"] == 700, f"county A: calls, cache, failed, tokens ({ca})")
        check(cb["api_calls"] == 3 and cb["limit"] == 0 and cb["share"] is None and not cb["reached"], "county B: its own number (0: no limit)")
        check(ca["limit"] == 10 and ca["month_calls"] >= 5 and ca["share"] is not None, "A: the default budget and this month's calls")
        check(j["total"]["api_calls"] >= 9 and any(s["step"] == "facts" for s in j["by_step"]) and any(d["api_calls"] >= 8 for d in j["by_day"]), "totals by day and by step across counties")
        check(not any(k in str(j) for k in ("project", "AI house", "version")), "counts only: no project or application name")
        r30 = root.get("/platform/usage?days=30").json()
        c30 = {c["slug"]: c for c in r30["counties"]}[a.slug]
        check(c30["api_calls"] == 5, f"a 30-day window leaves out the old call ({c30['api_calls']})")
        check(root.get("/platform/usage?days=0").status_code == 422, "days must be 1 or more: 422")

        print("who")
        check(a.admin.get("/platform/usage").status_code == 404, "a county admin: 404")
        check(TestClient(app).get("/platform/usage").status_code == 401, "no session: 401")
    finally:
        budget.settings = saved
        t.cleanup([a.id, b.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test counties are gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
