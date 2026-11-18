"""The AI budget of a county (G3, T10.1): model calls per calendar month (UTC), counted from `llm_calls` (answers from the cache are free and not counted).

`config/budgets.yaml` holds the default, the warning share, the rough calls-per-page estimate and any county's own number (`counties: {slug: calls}`, 0 = no limit). The county cannot change it:
it is deployed with the app. What happens:
- **before a run**: `estimate(session, version_id)` is the pages of the version times `calls_per_page`: an upper-ish guess shown next to the Re-run buttons (`GET /projects/{id}/budget`);
- **warning**: from `warn_at` of the budget the AI usage page and the setup page say so;
- **at the limit**: an extraction run that would send model calls does not start (`BudgetReached`, a failed job with a plain message and an activity event); nothing already done is lost; raising the number
  in the file and pressing Re-run continues. A run that uses only the cache (GEMINI_OFFLINE=1) or no model is never held. Rule-based agents (no model) are never held.
"""
from datetime import datetime, timezone
from functools import lru_cache

import yaml
from sqlalchemy import text

from . import config

DEFAULTS = {"default_calls_per_month": 5000, "warn_at": 0.8, "calls_per_page": 1.0, "counties": {}}


class BudgetReached(Exception):
    pass


def settings():
    try:
        return {**DEFAULTS, **(yaml.safe_load((config.CONFIG_DIR / "budgets.yaml").read_text(encoding="utf-8")) or {})}
    except FileNotFoundError:
        return dict(DEFAULTS)


def month_start(now=None):
    n = now or datetime.now(timezone.utc)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def limit_for(slug):
    s = settings()
    value = (s.get("counties") or {}).get(slug, s["default_calls_per_month"])
    return int(value)


def status(session, now=None):
    """`{month, limit, used, remaining, share, warn, reached}` for the request's county; `limit` 0 means no limit."""
    slug = session.execute(text("select slug from jurisdictions where id = current_setting('app.jurisdiction', true)")).scalar()
    limit = limit_for(slug)
    used = int(session.execute(text("select count(*) from llm_calls where not cache_hit and error is null and created_at >= :s"), {"s": month_start(now)}).scalar() or 0)
    warn_at = float(settings()["warn_at"])
    share = round(used / limit, 3) if limit else None
    return {"month": month_start(now).strftime("%Y-%m"), "limit": limit, "used": used, "remaining": max(limit - used, 0) if limit else None, "share": share,
            "warn": bool(limit) and used >= warn_at * limit, "reached": bool(limit) and used >= limit}


def estimate(session, version_id):
    pages = int(session.execute(text("select count(*) from pages where version_id = :v"), {"v": version_id}).scalar() or 0)
    return {"pages": pages, "calls": int(round(pages * float(settings()["calls_per_page"])))}


def check_before_run(session):
    """Raise `BudgetReached` when the county has used its calls for the month."""
    s = status(session)
    if s["reached"]:
        raise BudgetReached(f"The county's AI budget for {s['month']} is used ({s['used']} of {s['limit']} model calls). Nothing was lost: ask us to raise it, then press Re-run.")
