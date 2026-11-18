"""The platform root (T1.4; P6, B4): our own staff account. It creates counties and each county's first admin and sees usage
(counts, never content). It has no role in any county: it opens a county's data only inside a support grant that the county
admin gave it (`app/support.py`, role `support`, read only, every request logged in the county's activity).

A root is a user with `users.is_platform_root`, set only by `scripts/make_root.py` as the database owner (the app role has no
privilege on that column). The routes under `/platform` use `need_root()`: no session is 401, a logged-in user who is not a root
gets 404 (as if the page did not exist), and a root whose session has not passed the second factor (T1.8, `app/mfa.py`) gets 403
`mfa_required` / `mfa_setup_required`. Every write goes to the platform audit log (`app/audit.py`).

The app role cannot write `jurisdictions` or read across counties, so three `SECURITY DEFINER` database functions do the two
cross-county things: `platform_usage` (counts per county), `platform_create_jurisdiction` and `platform_update_jurisdiction`.

A root may invite a county admin at any time (founders' decision, T2.1; it was "only the first admin" in T1.4). It cannot add itself or
another root: an invitation to a root's email is refused (409), and a root has no county role anyway. The invitation is logged in the
county's activity (`member.invited`, actor_kind `platform`) and in the platform audit log (`admin.invited`).
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from datetime import timedelta

from . import activity, audit, auth, authz, budget, members, portal, support
from .db import Session, use_jurisdiction
from .models import Jurisdiction, PlatformEvent, User, now

router = APIRouter(prefix="/platform", tags=["platform"])

SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,58}[a-z0-9])?")
STATE = re.compile(r"[A-Z]{2}")
USAGE_FIELDS = ("members", "admins", "projects", "versions", "files", "pages", "findings", "llm_calls", "llm_tokens_in", "llm_tokens_out",
                "active_grants")


def need_root():
    """A dependency that allows the route only for a logged-in platform root that passed the second factor in this session (401
    without a session, 404 for anyone else, 403 `mfa_required` / `mfa_setup_required` before the second factor)."""
    def check(request: Request, session=Depends(auth.db)):
        user, row = auth.session_user(session, request.cookies.get(auth.COOKIE))
        if user is None:
            raise HTTPException(401, "Not logged in")
        if not user.is_platform_root:
            raise HTTPException(404, "Not found")
        auth.need_mfa(auth.mfa_status(session, user, row))
        return user
    check.platform_root = True
    return check


class CountyIn(BaseModel):
    slug: str
    name: str
    state: str | None = None


class CountyPatch(BaseModel):
    name: str | None = None
    state: str | None = None


class AdminIn(BaseModel):
    email: str


def _name(value):
    value = (value or "").strip()
    if not 0 < len(value) <= 200:
        raise HTTPException(422, "Enter the county's name (up to 200 characters).")
    return value


def _state(value):
    value = (value or "").strip().upper() or None
    if value is not None and not STATE.fullmatch(value):
        raise HTTPException(422, "The state is two letters, e.g. TX.")
    return value


def _county(session, county_id):
    county = session.get(Jurisdiction, county_id)
    if county is None:
        raise HTTPException(404, "County not found")
    return county


def usage_out(row):
    return {"id": row.county_id, "slug": row.slug, "name": row.name, "state": row.state, "created_at": row.created_at,
            "last_activity": row.last_activity, "my_grant_until": row.my_grant_until, **{k: int(getattr(row, k)) for k in USAGE_FIELDS}}


@router.get("/counties")
def list_counties(root=Depends(need_root()), session=Depends(auth.db)):
    """Every county with its usage: counts only (members, admins, applications, versions, files, pages, findings, Gemini calls and
    tokens, active support grants), the last activity time, and until when this root has a grant there. No content."""
    return [usage_out(r) for r in session.execute(text("SELECT * FROM platform_usage(:u)"), {"u": root.id})]


@router.get("/usage")
def ai_usage(days: int = Query(30, ge=1, le=365), root=Depends(need_root()), session=Depends(auth.db)):
    """AI usage of every county for the last `days` days (T10.1): per county the model calls sent, calls answered from the cache, failed calls, tokens and this month's budget; per day and
    per step across all counties. Counts only, no content (`platform_ai_usage`, a SECURITY DEFINER function)."""
    since = now() - timedelta(days=days)
    rows = session.execute(text("SELECT * FROM platform_ai_usage(:s)"), {"s": since}).all()
    month = budget.month_start()
    counties, by_day, by_step = {}, {}, {}
    for r in rows:
        c = counties.setdefault(r.slug, {"slug": r.slug, "api_calls": 0, "cache_hits": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0, "month_calls": 0})
        for k, v in (("api_calls", r.api_calls), ("cache_hits", r.cache_hits), ("failed", r.failed), ("tokens_in", r.tokens_in), ("tokens_out", r.tokens_out)):
            c[k] += int(v)
            d = by_day.setdefault(r.day.isoformat(), {"day": r.day.isoformat(), "api_calls": 0, "cache_hits": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0})
            d[k] += int(v)
            s = by_step.setdefault(r.step, {"step": r.step, "api_calls": 0, "cache_hits": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0})
            s[k] += int(v)
        if r.day >= month.date():
            c["month_calls"] += int(r.api_calls)
    names = {x.slug: (x.id, x.name, x.settings or {}) for x in session.execute(select(Jurisdiction.id, Jurisdiction.slug, Jurisdiction.name, Jurisdiction.settings)).all()}
    for x in session.execute(select(Jurisdiction.slug)).scalars():     # a county with no calls yet still shows, so its budget can be set
        counties.setdefault(x, {"slug": x, "api_calls": 0, "cache_hits": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0, "month_calls": 0})
    out = []
    for slug, c in sorted(counties.items(), key=lambda kv: (-kv[1]["api_calls"], kv[0])):
        cid, name, platform = names.get(slug, (None, slug, {}))
        lim = budget.limits_for(slug, platform)
        limit = lim["monthly"]
        out.append({**c, "id": cid, "name": name, "limit": limit, "day_limit": lim["daily"], "source": lim["source"], "share": round(c["month_calls"] / limit, 3) if limit else None,
                    "reached": bool(limit) and c["month_calls"] >= limit})
    total = {k: sum(c[k] for c in out) for k in ("api_calls", "cache_hits", "failed", "tokens_in", "tokens_out")}
    return {"days": days, "month": month.strftime("%Y-%m"), "total": total, "counties": out, "by_day": sorted(by_day.values(), key=lambda x: x["day"]),
            "by_step": sorted(by_step.values(), key=lambda x: -x["api_calls"])}


class BudgetIn(BaseModel):
    calls_per_month: int | None = None        # 0: no limit; null: back to the file's number
    calls_per_day: int | None = None          # 0 or null: no daily cap


@router.put("/counties/{county_id}/budget")
def set_budget(county_id: str, body: BudgetIn, request: Request, root=Depends(need_root()), session=Depends(auth.db)):
    """Set a county's AI budget (T10.1, G3): calls per month and per day; both replace what was there (null monthly = the file's number again, null or 0 daily = no cap). Logged in the platform
    audit log and in the county's activity. A county cannot do this itself."""
    county = _county(session, county_id)
    for name, value, top in (("calls_per_month", body.calls_per_month, 10_000_000), ("calls_per_day", body.calls_per_day, 1_000_000)):
        if value is not None and not 0 <= value <= top:
            raise HTTPException(422, f"{name} is a number from 0 to {top:,}.")
    daily = body.calls_per_day or None
    if daily and body.calls_per_month and daily > body.calls_per_month:
        raise HTTPException(422, "The daily number cannot be larger than the monthly one.")
    before = budget.limits_for(county.slug, county.settings or {})
    session.execute(text("SELECT platform_set_budget(:c, :m, :d)"), {"c": county_id, "m": body.calls_per_month, "d": daily})
    payload = {"calls_per_month": body.calls_per_month, "calls_per_day": daily, "was_monthly": before["monthly"], "was_daily": before["daily"]}
    audit.record(session, "budget.updated", actor=root.id, target=("jurisdiction", county_id), ip=auth.client_ip(request), payload=payload)
    session.commit()
    with use_jurisdiction(county_id), Session() as s:
        activity.record(s, authz.Access(user=root, jurisdiction_id=county_id, role="county_admin"), "budget.changed", target=("jurisdiction", county_id), payload=payload, actor_kind="platform")
        s.commit()
    session.refresh(county)
    return {"slug": county.slug, **budget.limits_for(county.slug, county.settings or {})}


@router.post("/counties", status_code=201)
def create_county(body: CountyIn, request: Request, root=Depends(need_root()), session=Depends(auth.db)):
    slug = body.slug.strip().lower()
    if len(slug) < 2 or not SLUG.fullmatch(slug):
        raise HTTPException(422, "The short name is 2-60 letters, digits and dashes (it goes in the address).")
    if slug in portal.RESERVED_SLUGS:
        raise HTTPException(422, "That short name is reserved (it is a page of the site). Choose another.")
    name, state = _name(body.name), _state(body.state)
    try:
        county_id = session.execute(text("SELECT platform_create_jurisdiction(:s, :n, :t)"), {"s": slug, "n": name, "t": state}).scalar()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "A county with that short name exists.")
    audit.record(session, "jurisdiction.created", actor=root.id, target=("jurisdiction", county_id), ip=auth.client_ip(request),
                 payload={"slug": slug, "name": activity.clip(name), "state": state})
    session.commit()
    return {"id": county_id, "slug": slug, "name": name, "state": state}


@router.patch("/counties/{county_id}")
def update_county(county_id: str, body: CountyPatch, request: Request, root=Depends(need_root()), session=Depends(auth.db)):
    _county(session, county_id)
    changes = {}
    if "name" in body.model_fields_set:
        changes["name"] = _name(body.name)
    if "state" in body.model_fields_set:
        changes["state"] = _state(body.state)
        if changes["state"] is None:
            raise HTTPException(422, "The state is two letters, e.g. TX.")
    if not changes:
        raise HTTPException(422, "Nothing to change.")
    session.execute(text("SELECT platform_update_jurisdiction(:c, :n, :t)"), {"c": county_id, "n": changes.get("name"), "t": changes.get("state")})
    audit.record(session, "jurisdiction.updated", actor=root.id, target=("jurisdiction", county_id), ip=auth.client_ip(request),
                 payload={k: activity.clip(v) for k, v in changes.items()})
    session.commit()
    county = _county(session, county_id)
    return {"id": county.id, "slug": county.slug, "name": county.name, "state": county.state}


@router.post("/counties/{county_id}/admins", status_code=201)
def invite_first_admin(county_id: str, body: AdminIn, request: Request, root=Depends(need_root()), session=Depends(auth.db)):
    """Invite a county admin (the T1.6 invitation: emailed link, 7 days, one use), at any time; inviting again before it is accepted
    replaces the pending invitation. A root's email is refused (409)."""
    county = _county(session, county_id)
    with use_jurisdiction(county.id), Session() as s:
        who = authz.Access(user=root, jurisdiction_id=county.id, role="county_admin")
        invitation = members.invite(s, who, members.InviteIn(email=body.email, role="county_admin"), actor_kind="platform")
        audit.record(s, "admin.invited", actor=root.id, target=("jurisdiction", county.id), ip=auth.client_ip(request),
                     payload={"email": activity.clip(invitation["email"])})
        s.commit()
        return invitation


@router.get("/counties/{county_id}/grants")
def county_grants(county_id: str, root=Depends(need_root()), session=Depends(auth.db)):
    """The support grants of one county (who, why, until when, how often used): metadata, not county data."""
    county = _county(session, county_id)
    with use_jurisdiction(county.id), Session() as s:
        return support.listing(s)


@router.get("/events")
def list_events(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), root=Depends(need_root()), session=Depends(auth.db)):
    """The platform audit log, newest first, with the actor's current name and email."""
    rows = session.execute(select(PlatformEvent, User.name, User.email).outerjoin(User, User.id == PlatformEvent.actor_user_id)
                           .order_by(PlatformEvent.created_at.desc(), PlatformEvent.id.desc()).limit(limit).offset(offset)).all()
    items = [{**{c.name: getattr(e, c.name) for c in PlatformEvent.__table__.columns}, "actor_name": name, "actor_email": email}
             for e, name, email in rows]
    return {"items": items, "total": session.scalar(select(func.count(PlatformEvent.id))), "limit": limit, "offset": offset}
