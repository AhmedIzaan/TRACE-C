"""T10.1 / G3 checks, second part: budgets the platform root can set, the daily cap, and the emails (`app/budget.py`, `PUT /platform/counties/{id}/budget`, scheduler task `notify_counties`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test73_budget_notices.py

1. The platform root sets a county's monthly and daily numbers: they take effect at once, win over the file, can be reset, are checked (range, daily not over monthly), and are logged twice (platform
   audit log, and the county's activity as a platform act). A county admin cannot (404); a county with no calls yet is listed so it can be set.
2. The daily cap: calls from yesterday do not count; at the cap a model step is held with its own message; the numbers show on the usage page.
3. The emails: one warning per month at 80%, to the county's admins only; reaching the limit sends one email (not two); a daily cap sends one per day; a second look sends nothing; each is an activity event.
4. The notice task is in the scheduler's list.
"""
import json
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
from app import budget, jobs, scheduler  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    saved, env = budget.settings, {k: os.environ.get(k) for k in ("GEMINI_VISION", "GEMINI_OFFLINE")}
    try:
        base = {"default_calls_per_month": 10, "default_calls_per_day": 0, "warn_at": 0.8, "calls_per_page": 1.0, "counties": {}}
        budget.settings = lambda: dict(base)
        root_u = authkit.new_user(t.owner, "root", root=True)
        root = root_u.client()
        admin2_u, rev_u = authkit.new_user(t.owner, "admin2"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, admin2_u, w.id, "county_admin")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        pid = w.admin.post("/projects", json={"name": "Budget house", "jurisdiction": "x"}).json()["id"]
        version = t.scalar("select id from versions where project_id = :p", p=pid)
        now = datetime.now(timezone.utc)

        def call(age_days=0, n=1):
            with t.owner.begin() as c:
                for _ in range(n):
                    c.execute(text("insert into llm_calls (id, jurisdiction_id, project_id, version_id, step, label, model, cache_hit, tokens_in, tokens_out, seconds, error, created_at) "
                                   "values (:i, :j, :p, :v, 'sheets', 'x', 'm', false, 1, 1, 1, null, :at)"),
                              {"i": str(uuid.uuid4()), "j": w.id, "p": pid, "v": version, "at": now - timedelta(days=age_days) - timedelta(seconds=1)})

        status = lambda: w.admin.get("/usage").json()["budget"]
        put = lambda body, client=root: client.put(f"/platform/counties/{w.id}/budget", json=body)

        print("the platform sets it")
        s = status()
        check(s["limit"] == 10 and s["source"] == "default" and s["day_limit"] == 0, "before: the file's number")
        check(put({"calls_per_month": 50, "calls_per_day": 20}).status_code == 200, "the platform root sets 50 a month and 20 a day")
        s = status()
        check(s["limit"] == 50 and s["day_limit"] == 20 and s["source"] == "platform", "it takes effect at once and says where it came from")
        check(put({"calls_per_month": -1}).status_code == 422 and put({"calls_per_month": 10, "calls_per_day": 20}).status_code == 422, "a negative number, or a daily number over the monthly one: 422")
        check(put({"calls_per_month": 20_000_000}).status_code == 422, "an absurd number: 422")
        check(put({"calls_per_month": 0}).json()["monthly"] == 0 and status()["limit"] == 0 and not status()["warn"], "0: no limit")
        check(put({"calls_per_month": None}).json()["source"] == "default" and status()["limit"] == 10, "null: back to the file's number")
        check(w.admin.put(f"/platform/counties/{w.id}/budget", json={"calls_per_month": 99}).status_code == 404, "a county admin cannot set it: 404")
        check(status()["limit"] == 10, "and nothing changed")
        ev = t.owner.connect().execute(text("select event, payload from platform_events where target = :t and event = 'budget.updated' order by created_at"), {"t": f"jurisdiction:{w.id}"}).all()
        check(len(ev) == 3 and ev[0].payload["calls_per_month"] == 50 and ev[0].payload["was_monthly"] == 10, f"each change is in the platform audit log with what it replaced ({len(ev)})")
        ac = t.owner.connect().execute(text("select actor_kind, payload from activity where jurisdiction_id = :j and event = 'budget.changed' order by created_at"), {"j": w.id}).all()
        check(len(ac) == 3 and all(a.actor_kind == "platform" for a in ac), "and in the county's activity, as a platform act")
        listed = {c["slug"]: c for c in root.get("/platform/usage").json()["counties"]}
        check(w.slug in listed and listed[w.slug]["id"] == w.id and listed[w.slug]["limit"] == 10 and listed[w.slug]["api_calls"] == 0, "a county with no calls yet is listed, so its budget can be set")

        print("the daily cap")
        put({"calls_per_month": 100, "calls_per_day": 5})
        call(age_days=1, n=6)
        s = status()
        check(s["day_used"] == 0 and not s["day_reached"] and s["used"] == 6, "calls from yesterday count for the month, not the day")
        os.environ["GEMINI_VISION"], os.environ["GEMINI_OFFLINE"] = "1", "0"
        call(n=5)
        s = status()
        check(s["day_reached"] and s["day_used"] == 5 and s["blocked"] and not s["reached"], "five today: the day's cap is reached, the month's is not")

        def run(steps):
            jid = str(uuid.uuid4())
            with t.owner.begin() as c:
                c.execute(text("insert into jobs (id, jurisdiction_id, project_id, version_id, kind, status, progress, gemini_calls, created_at, steps, summary) "
                               "values (:i, :j, :p, :v, 'extraction', 'queued', 0, 0, now(), cast(:s as jsonb), '{}'::jsonb)"), {"i": jid, "j": w.id, "p": pid, "v": version, "s": json.dumps(steps)})
            try:
                jobs.run_extraction(jid, w.id)
            except Exception:
                pass
            return t.owner.connect().execute(text("select status, error from jobs where id = :i"), {"i": jid}).first()
        r = run(["sheets"])
        check(r.status == "failed" and "limit for today" in r.error and "tomorrow" in r.error, f"a model step is held, with the day's message ({(r.error or '')[:70]})")
        check(run(["documents"]).status == "done", "a step that uses no model still runs")
        put({"calls_per_month": 100, "calls_per_day": 50})
        check("limit for today" not in (run(["sheets"]).error or ""), "raising the daily number lets it run again")
        put({"calls_per_month": 100, "calls_per_day": 5})

        print("the emails")
        with t.owner.begin() as c:
            c.execute(text("delete from llm_calls where jurisdiction_id = :j"), {"j": w.id})
        put({"calls_per_month": 10, "calls_per_day": None})

        def notify():
            with use_jurisdiction(w.id), Session() as s_:
                sent = budget.notify_county(s_)
                s_.commit()
            return sent

        def mails(template):
            return sorted(r_[0] for r_ in t.owner.connect().execute(text("select payload->>'to' from outbox where jurisdiction_id = :j and payload->>'template' = :t"), {"j": w.id, "t": template}))
        check(notify() == [] and mails("budget_warning") == [], "below 80%: nothing")
        call(n=8)
        check(notify() == ["budget.warned"], "at 80%: a warning")
        both = sorted([w.u["admin"].email, admin2_u.email])
        check(mails("budget_warning") == both, "to the county's admins and no one else (not the reviewer)")
        check(notify() == [] and mails("budget_warning") == both, "looking again sends nothing")
        call(n=2)
        check(notify() == ["budget.reached"] and mails("budget_reached") == both and mails("budget_warning") == both, "at the limit: one email, not two")
        check(notify() == [], "and not again")
        events = t.owner.connect().execute(text("select event, payload from activity where jurisdiction_id = :j and event like 'budget.%' and event <> 'budget.changed' order by created_at"), {"j": w.id}).all()
        check([e.event for e in events] == ["budget.warned", "budget.reached"] and events[1].payload["month"] == status()["month"] and events[1].payload["limit"] == 10, "each notice is an activity event naming the month")
        put({"calls_per_month": 100, "calls_per_day": 5})
        check(notify() == ["budget.day_reached"] and len(mails("budget_reached")) == 4, "a daily cap reached: one more email, for the day")
        check(notify() == [], "once a day")
        bodies = t.owner.connect().execute(text("select payload from outbox where jurisdiction_id = :j and payload->>'template' = 'budget_reached' order by created_at"), {"j": w.id}).all()
        check(all(b[0]["context"]["county"] and b[0]["context"]["link"].endswith("/usage") for b in bodies) and bodies[-1][0]["context"]["period"] == "today", "the mail names the county and links to the usage page")

        print("the scheduler")
        check(budget.notify_counties in scheduler.TASKS, "the notice task is in the scheduler's list")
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
