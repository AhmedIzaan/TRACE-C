"""The applicant portal's server side (T3.1, T3.2): the public county pages' data and the caller's counties.

**Public data** (`/public/counties/{slug}...`): no login, GET only, nothing about any application. It answers from the county's
published, active configuration and its settings, nothing else:
- `GET /public/counties/{slug}`: name, state, branding and contact (display name, colour, logo, email, phone, address);
- `GET /public/counties/{slug}/permit-types` and `/{key}`: each ACTIVE permit type that has a PUBLISHED version: name, short description
  (`settings.description` of the published version), the titles of the form's sections and a summary of its document slots (label, help,
  `required` / `conditional` with the reason in words / `optional`, `slots.public_summary`). A draft is never shown, nor an inactive type;
- `GET /public/counties/{slug}/logo`: the logo image.
A county that does not exist and a county with no open permit type (nothing to apply for yet) answer the same 404, so the pages say
nothing about a county that is not open. Reads run as the county (row-level security), with no user.
Every call counts against a per-address limit (`config.PUBLIC_RATE_PER_MINUTE` per minute, 429 above it). If Redis is down the limit is
skipped (read-only public data; the login limits fail closed, this one does not).

**`GET /me/counties`** (login, no county header): the counties where the caller has a role, for the county switcher and for the
frontend to know where the caller works. `role` is the membership's role, `applicant` for a county where the caller owns an
application, and for a platform root every county with `role` `platform`, `grant_active` and `grant_until` (a support grant opens
applications; the county's configuration is open to the root without one). A root that has not passed the second factor gets 403 like
anywhere else. Memberships are county rows (row-level security), so this looks county by county; fine for tens of counties.

Short names that would collide with the frontend's own top-level pages are reserved (`RESERVED_SLUGS`, checked when a county is created).
"""
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, text

from . import auth, config, county_settings, members, slots, storage, support
from .db import Session, jurisdiction_id_for, use_jurisdiction
from .models import ConfigVersion, Jurisdiction, Membership, PermitType, Project

log = logging.getLogger("portal")

router = APIRouter(tags=["portal"])

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,58}[a-z0-9]")
# The frontend's top-level routes (frontend/app/(staff), (auth)) and the API's own prefixes: a county's address is /<short name>, so these
# cannot be county short names. Add a name here when a top-level page is added.
RESERVED_SLUGS = frozenset({"login", "reset-password", "verify-email", "accept-invite", "mfa", "platform", "projects", "members", "settings",
                            "api", "api-proxy", "public", "auth", "me", "health", "docs", "openapi", "static", "assets", "admin", "staff",
                            "counties", "county", "support", "apply", "account", "queue", "reports", "usage", "welcome"})
RATE_WINDOW = 60                     # seconds


# ---------- the per-address limit ----------

def public_guard(request: Request):
    """429 when this address has made more than `config.PUBLIC_RATE_PER_MINUTE` public requests in the last minute. Skipped (logged) when
    Redis is unavailable."""
    key = f"public_rate:ip:{auth.client_ip(request)}"
    try:
        pipe = auth.redis().pipeline()
        pipe.incr(key)
        pipe.expire(key, RATE_WINDOW, nx=True)
        pipe.ttl(key)
        count, _, ttl = pipe.execute()
    except Exception:
        log.exception("public limiter unavailable")
        return
    if count > config.PUBLIC_RATE_PER_MINUTE:
        raise HTTPException(429, "Too many requests. Try again in a minute.", headers={"Retry-After": str(max(int(ttl), 1))})


# ---------- the public pages ----------

def _not_open():
    return HTTPException(404, "This permit portal was not found.")


def _open_types(session):
    """[(PermitType, published current ConfigVersion)] of the county (the session's), active ones with a published version, by name."""
    rows = session.execute(select(PermitType, ConfigVersion).join(ConfigVersion, ConfigVersion.id == PermitType.current_version_id)
                           .where(PermitType.active.is_(True), ConfigVersion.state == "published")
                           .order_by(PermitType.name, PermitType.key)).all()
    return [(pt, version) for pt, version in rows]


def _type_out(pt, version):
    content = version.content
    sections = [s["title"] for s in (content["form"].get("ui") or {}).get("sections") or [] if isinstance(s, dict) and s.get("title")]
    return {"key": pt.key, "name": pt.name, "description": (content.get("settings") or {}).get("description") or "",
            "sections": sections, "slots": slots.public_summary(content)}


def _county(slug):
    """The county id for a public request: 404 for a bad, unknown or not open short name."""
    county_id = jurisdiction_id_for(slug) if SLUG.fullmatch(slug or "") else None
    if county_id is None:
        raise _not_open()
    return county_id


@router.get("/public/counties/{slug}", dependencies=[Depends(public_guard)])
def public_county(slug: str):
    """The county's name, state, branding and contact details, for its landing page. 404 unless it has an open permit type."""
    county_id = _county(slug)
    with use_jurisdiction(county_id), Session() as session:
        if not _open_types(session):
            raise _not_open()
        county = session.get(Jurisdiction, county_id)
        return {"slug": county.slug, "name": county.name, "state": county.state, "branding": county_settings.branding_public(session)}


@router.get("/public/counties/{slug}/permit-types", dependencies=[Depends(public_guard)])
def public_permit_types(slug: str):
    """The county's open permit types (active, with a published version), each as in `/{key}`."""
    county_id = _county(slug)
    with use_jurisdiction(county_id), Session() as session:
        found = _open_types(session)
        if not found:
            raise _not_open()
        return [_type_out(pt, version) for pt, version in found]


@router.get("/public/counties/{slug}/permit-types/{key}", dependencies=[Depends(public_guard)])
def public_permit_type(slug: str, key: str):
    """One open permit type: `{key, name, description, sections, slots}`; 404 when it is inactive, unpublished or unknown."""
    county_id = _county(slug)
    with use_jurisdiction(county_id), Session() as session:
        found = _open_types(session)
        match = next(((pt, version) for pt, version in found if pt.key == key), None)
        if match is None:
            raise _not_open()
        return _type_out(*match)


@router.get("/public/counties/{slug}/logo", dependencies=[Depends(public_guard)])
def public_logo(slug: str):
    county_id = _county(slug)
    with use_jurisdiction(county_id), Session() as session:
        if not _open_types(session):
            raise _not_open()
        logo = (county_settings.content_now(session).get("branding") or {}).get("logo")
    if not logo:
        raise HTTPException(404, "No logo")
    return Response(storage.get(county_settings.logo_key(county_id, logo["sha256"])), media_type=logo["content_type"],
                    headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"})


# ---------- the caller's counties ----------

@router.get("/me/counties")
def my_counties(request: Request, session=Depends(auth.db)):
    """The counties where the caller has a role: `[{id, slug, name, role, grant_active, grant_until}]`, by name. `role` is the membership's
    role, or `applicant` (owns an application there), or `platform` for a root, which sees every county; `grant_*` only for a root: a support
    grant that opens the county's applications now."""
    user, row = auth.session_user(session, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Not logged in")
    auth.need_mfa(auth.mfa_status(session, user, row))
    counties = session.execute(text("SELECT id, slug, name FROM jurisdictions ORDER BY name, slug")).all()
    out = []
    for county in counties:
        with use_jurisdiction(county.id), Session() as s:
            entry = {"id": county.id, "slug": county.slug, "name": county.name}
            if user.is_platform_root:
                grant = support.active_grant(s, user.id)
                out.append({**entry, "role": "platform", "grant_active": grant is not None, "grant_until": grant.ends_at if grant else None})
                continue
            role = s.scalar(select(Membership.role).where(Membership.user_id == user.id, members.ACTIVE))
            if role is None and s.scalar(select(Project.id).where(Project.owner_user_id == user.id).limit(1)):
                role = "applicant"
            if role is not None:
                out.append({**entry, "role": role, "grant_active": False, "grant_until": None})
    return out
