"""The AI budget of a county (G3, T10.1): model calls per calendar month (UTC), and optionally per day, counted from `llm_calls` (answers from the cache are free and not counted).

**Where the numbers come from**, first one found: the county's own number set by the platform root (`jurisdictions.settings.ai_calls_per_month` / `ai_calls_per_day`, written through the SECURITY DEFINER
function `platform_set_budget`, `PUT /platform/counties/{id}/budget`); the file `config/budgets.yaml` (`counties: {slug: calls}`, then `default_calls_per_month`, `default_calls_per_day`); 0 means no limit.
A county cannot change its own budget. The file also holds `warn_at` and the rough `calls_per_page` of the estimate.

**What happens**
- **before a run**: `estimate(session, version_id)` is the pages of the version times `calls_per_page`, shown next to the Re-run buttons (`GET /projects/{id}/budget`);
- **warning**: from `warn_at` of the month's budget the AI usage page and the setup page say so, and the county's admins get one email per month (`notify_counties`, a scheduler task);
- **at the limit** (the month's, or the day's when a daily cap is set): an extraction run of a model step does not start (`BudgetReached`: a failed job with a plain message and an activity event);
  nothing already done is lost; raising the number and pressing Re-run continues, and a daily cap lifts itself at midnight UTC. The county's admins get an email once for the month's limit and once for each day's.
  A run that uses only the cache (GEMINI_OFFLINE=1) or no model is never held.
- **notices** are recorded as county activity events (`budget.warned`, `budget.reached`, `budget.day_reached`, with the month or day), which is also how a notice is never sent twice.
"""
from datetime import datetime, timezone

import yaml
from sqlalchemy import select, text

from . import activity, config, outbox

DEFAULTS = {"default_calls_per_month": 5000, "default_calls_per_day": 0, "warn_at": 0.8, "calls_per_page": 1.0, "counties": {}}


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


def day_start(now=None):
    n = now or datetime.now(timezone.utc)
    return n.replace(hour=0, minute=0, second=0, microsecond=0)


def limits_for(slug, platform=None):
    """`{monthly, daily, source}` for a county: the platform root's numbers (`platform`: the county's `jurisdictions.settings`), else the file's. 0 means no limit."""
    s, platform = settings(), platform or {}
    monthly = platform.get("ai_calls_per_month")
    daily = platform.get("ai_calls_per_day")
    from_platform = monthly is not None or daily is not None
    if monthly is None:
        monthly = (s.get("counties") or {}).get(slug, s.get("default_calls_per_month", 5000))
    if daily is None:
        daily = s.get("default_calls_per_day", 0)
    return {"monthly": int(monthly), "daily": int(daily or 0), "source": "platform" if from_platform else "file" if slug in (s.get("counties") or {}) else "default"}


def limit_for(slug, platform=None):
    return limits_for(slug, platform)["monthly"]


def _county(session):
    row = session.execute(text("select slug, settings from jurisdictions where id = current_setting('app.jurisdiction', true)")).first()
    return (row.slug, row.settings or {}) if row else (None, {})


def _used(session, since):
    return int(session.execute(text("select count(*) from llm_calls where not cache_hit and error is null and created_at >= :s"), {"s": since}).scalar() or 0)


def status(session, now=None):
    """The request's county: `{month, limit, used, remaining, share, warn, reached, day, day_limit, day_used, day_reached, blocked, source}`; a limit of 0 means no limit."""
    slug, platform = _county(session)
    lim = limits_for(slug, platform)
    limit, day_limit = lim["monthly"], lim["daily"]
    used, day_used = _used(session, month_start(now)), _used(session, day_start(now))
    warn_at = float(settings()["warn_at"])
    reached = bool(limit) and used >= limit
    day_reached = bool(day_limit) and day_used >= day_limit
    return {"month": month_start(now).strftime("%Y-%m"), "limit": limit, "used": used, "remaining": max(limit - used, 0) if limit else None,
            "share": round(used / limit, 3) if limit else None, "warn": bool(limit) and used >= warn_at * limit, "reached": reached,
            "day": day_start(now).strftime("%Y-%m-%d"), "day_limit": day_limit, "day_used": day_used, "day_reached": day_reached,
            "blocked": reached or day_reached, "source": lim["source"]}


def estimate(session, version_id):
    pages = int(session.execute(text("select count(*) from pages where version_id = :v"), {"v": version_id}).scalar() or 0)
    return {"pages": pages, "calls": int(round(pages * float(settings()["calls_per_page"])))}


def check_before_run(session):
    """Raise `BudgetReached` when the county has used its calls for the month, or for the day when a daily cap is set."""
    s = status(session)
    if s["reached"]:
        raise BudgetReached(f"The county's AI budget for {s['month']} is used ({s['used']} of {s['limit']} model calls). Nothing was lost: ask us to raise it, then press Re-run.")
    if s["day_reached"]:
        raise BudgetReached(f"The county's AI limit for today is used ({s['day_used']} of {s['day_limit']} model calls). Nothing was lost: press Re-run tomorrow, or ask us to raise it.")


# ---------- telling the county ----------

NOTICES = (("budget.reached", "reached", "month"), ("budget.day_reached", "day_reached", "day"), ("budget.warned", "warn", "month"))


def _already(session, event, period_key, period):
    return session.execute(text("select 1 from activity where event = :e and payload ->> :k = :p limit 1"), {"e": event, "k": period_key, "p": period}).first() is not None


def notify_county(session, now=None):
    """Queue the emails this county's state calls for and record them (in the caller's transaction). Returns the events recorded. One notice per period: a month for the warning and the monthly
    limit, a day for the daily one. Reaching the limit makes the warning redundant, so it is recorded as sent without a second email."""
    from . import members
    from .models import Jurisdiction, Membership, User
    s = status(session, now)
    county_id = session.execute(text("select current_setting('app.jurisdiction', true)")).scalar()
    county = session.get(Jurisdiction, county_id)
    sent = []
    for event, flag, period_key in NOTICES:
        if not s[flag]:
            continue
        period = s["month"] if period_key == "month" else s["day"]
        if _already(session, event, period_key, period):
            continue
        monthly = period_key == "month"
        used, limit = (s["used"], s["limit"]) if monthly else (s["day_used"], s["day_limit"])
        activity.record(session, None, event, payload={period_key: period, "used": used, "limit": limit})
        if not (event == "budget.warned" and s["reached"]):          # the limit email says it all
            admins = session.execute(select(User.name, User.email).join(Membership, Membership.user_id == User.id)
                                     .where(Membership.role == "county_admin", members.ACTIVE, User.disabled_at.is_(None)).order_by(User.email)).all()
            template = "budget_warning" if event == "budget.warned" else "budget_reached"
            for admin in admins:
                outbox.add(session, "email", {"to": admin.email, "template": template, "context": {
                    "name": admin.name, "county": county.name, "link": f"{config.APP_URL}/usage", "period": s["month"] if monthly else "today", "used": used, "limit": limit}})
        sent.append(event)
    return sent


def notify_counties():
    """Scheduler task: for every county, send the notices its budget calls for (`notify_county`)."""
    from .db import Session, use_jurisdiction
    from .models import Jurisdiction
    with Session() as session:
        ids = session.scalars(select(Jurisdiction.id)).all()
    for county_id in ids:
        with use_jurisdiction(county_id), Session() as session:
            if notify_county(session):
                session.commit()
