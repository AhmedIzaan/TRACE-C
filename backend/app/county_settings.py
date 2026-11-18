"""County settings (T2.7; B3, H4, H7, D8, I9): what a county edits in the app about itself, and what the code reads back.

The content (what it may hold, how it is checked, the pure functions that read it) is `app/settingscontent.py`. This module stores it,
numbers applications and serves the routes.

- **Versions.** `jurisdiction_settings`: every save is a new row (`number` 1, 2, ...); the current settings are the highest number; a row never
  changes (the database refuses it). `GET /settings/history` lists them, `GET /settings/versions/{n}` shows one. Saving identical content is
  refused (409); `base_version` makes a save fail (409) when someone else saved since the page was loaded. One save at a time per county
  (an advisory lock), so numbers have no gaps and two saves never collide. A county with no row has empty settings: platform defaults apply.
- **Who.** `settings.read` (admin, review lead, reviewer, and the platform root under a support grant) and `settings.manage` (county admin). The
  platform root may read and write any county's settings at any time, like its permit-type configuration (founders' decision): the same routes
  under `/platform/counties/{county_id}/settings`; every write goes to the platform audit log and to the county's activity (`actor_kind`
  `platform`). The logo and display name are branding every role of the county sees (`GET /me/access`, `GET /settings/logo`).
- **Record numbers.** `next_record_number(session, county, permit_type)` is called by `POST /projects` when a permit type is pinned. The
  sequence is a row in `record_counters` per stem (the number with its sequence left out, `BLD-2026-#`), raised with one
  `INSERT ... ON CONFLICT DO UPDATE` in the transaction that creates the application: the row lock makes concurrent creates take turns, and a
  rolled-back create gives its number back, so numbers have no gaps. `projects.record_number` is unique in the county as a second guard.
- **Adopted codes.** `adopted_codes_for(session, on)` resolves the editions in force on a date (`ctx.application["adopted_codes"]`).
- **Emails.** `outbox.add` copies the county's override of a template's subject and intro into the mail (`email_override`).
"""
import hashlib
import re
from datetime import datetime, timezone

import pymupdf
from fastapi import Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import codelib, config, mailer, settingscontent, storage
from .models import JurisdictionSettings, PermitType, User, now
from .permit_config import _log, invalid

LOGO_TYPES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}
LOGO_MAX_BYTES = 500_000
LOGO_MIN_SIDE, LOGO_MAX_SIDE = 16, 4000


class SaveIn(BaseModel):
    content: dict
    base_version: int | None = None       # the version number the page was loaded with (0: none yet); a newer one makes the save fail (409)


# ---------- reading ----------

def current(session):
    """The newest settings row of the request's county, or None."""
    return session.scalar(select(JurisdictionSettings).order_by(JurisdictionSettings.number.desc()).limit(1))


def content_now(session):
    """The county's current settings content ({} when it never saved any)."""
    row = current(session)
    return row.content if row else {}


def adopted_codes_for(session, on):
    """`settingscontent.adopted_on` for the county's current settings: `{code: {edition, effective_from, ...}}` in force on `on`."""
    return settingscontent.adopted_on(content_now(session), on)


def email_override(session, template):
    return settingscontent.email_override(content_now(session), template)


def branding_public(session):
    """What every role of the county may see (the top bar, the logo): `{display_name, primary_color, logo (its sha256 or null), contact_email,
    contact_phone, address}`; keys the county did not set are null."""
    b = content_now(session).get("branding") or {}
    return {"display_name": b.get("display_name"), "primary_color": b.get("primary_color"), "logo": (b.get("logo") or {}).get("sha256"),
            "contact_email": b.get("contact_email"), "contact_phone": b.get("contact_phone"), "address": b.get("address")}


def _names(session, ids):
    ids = {i for i in ids if i}
    return {u.id: u.name for u in session.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _summary(row, names):
    return {"number": row.number, "created_at": row.created_at, "created_by": names.get(row.created_by), "actor_kind": row.actor_kind,
            "changed": row.changed, "content_sha256": row.content_sha256}


def _keys(session):
    return {pt.key: pt.name for pt in session.scalars(select(PermitType).order_by(PermitType.name, PermitType.key))}


def _default_subject(name):
    first = (config.CONFIG_DIR / "email" / f"{name}.txt").read_text(encoding="utf-8").split("\n", 1)[0]
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", r"{\1}", first[len("Subject:"):].strip())      # {{ county }} shown as {county}, the form a county writes


def meta(session):
    """What the settings page needs besides the content: the county's permit types, the code library's editions, the email templates a county
    may reword (their default subjects and placeholders), the number tokens and the defaults."""
    return {
        "permit_types": [{"key": k, "name": n} for k, n in _keys(session).items()],
        "editions": [{"code": code, "label": info["label"], "editions": [{"edition": e, "seeded": bool(v.get("seeded"))} for e, v in info["editions"].items()]}
                     for code, info in codelib.editions().items()],
        "email_templates": [{"name": n, "placeholders": p, "default_subject": _default_subject(n)} for n, p in mailer.OVERRIDABLE.items()],
        "number_tokens": ["{type}", "{yyyy}", "{yy}", "{mm}", "{seq:5}"],
        "default_format": settingscontent.DEFAULT_FORMAT,
        "min_contrast": settingscontent.MIN_CONTRAST,
        "logo": {"types": sorted(LOGO_TYPES), "max_bytes": LOGO_MAX_BYTES},
    }


def read(ctx):
    """The current settings with their version, the warnings that apply to them and `meta`."""
    row = current(ctx.session)
    content = row.content if row else {}
    keys = _keys(ctx.session)
    _, warnings = settingscontent.check(content, set(keys), (content.get("branding") or {}).get("logo"))
    return {"version": _summary(row, _names(ctx.session, [row.created_by])) if row else None, "content": content, "warnings": warnings,
            "meta": meta(ctx.session)}


def history(ctx, limit):
    rows = ctx.session.scalars(select(JurisdictionSettings).order_by(JurisdictionSettings.number.desc()).limit(limit)).all()
    names = _names(ctx.session, [r.created_by for r in rows])
    return [_summary(r, names) for r in rows]


def read_version(ctx, number):
    row = ctx.session.scalar(select(JurisdictionSettings).where(JurisdictionSettings.number == number))
    if row is None:
        raise HTTPException(404, "Version not found")
    return {**_summary(row, _names(ctx.session, [row.created_by])), "content": row.content}


def adopted(ctx, on):
    """The editions in force on `on` (a date; today by default) by the current settings, as a list sorted by code, each with whether the code
    library holds entries for it."""
    day = settingscontent.parse_date(on) if on else datetime.now(timezone.utc).date()
    if day is None:
        raise HTTPException(422, "date is a real calendar date, YYYY-MM-DD.")
    row = current(ctx.session)
    found = settingscontent.adopted_on(row.content if row else {}, day)
    return {"date": day.isoformat(), "version": row.number if row else None,
            "codes": [{"code": code, **info, "seeded": bool((codelib.edition_info(code, info["edition"]) or {}).get("seeded"))} for code, info in found.items()]}


# ---------- record numbers (D8) ----------

def next_record_number(session, county, permit_type, on=None):
    """The county's next record number for a permit type, e.g. `BLD-2026-00007`. `county` is the jurisdiction (its id or the row; it must be the
    one the session works for: row-level security refuses another), `permit_type` the `PermitType` row or its key. Takes the counter's row lock
    until the caller's transaction ends, so call it inside the transaction that creates the application and commit soon after; a rollback gives
    the number back. `on`: the date (UTC today by default) that fills {yyyy}, {yy}, {mm}."""
    county_id = getattr(county, "id", county)
    key = getattr(permit_type, "key", permit_type)
    fmt, prefix = settingscontent.numbering_for(content_now(session), key)
    day = on or datetime.now(timezone.utc).date()
    stem = settingscontent.counter_key(fmt, prefix, day)
    value = session.execute(text(
        "INSERT INTO record_counters (id, jurisdiction_id, stem, last_value) VALUES (gen_random_uuid()::text, :j, :s, 1) "
        "ON CONFLICT (jurisdiction_id, stem) DO UPDATE SET last_value = record_counters.last_value + 1, updated_at = now() RETURNING last_value"),
        {"j": county_id, "s": stem}).scalar()
    return settingscontent.record_number(fmt, prefix, day, value)


def preview_number(ctx, permit_type, fmt, prefix):
    """The number the next application of `permit_type` would get now, without taking it. `fmt` and `prefix` (optional) try a format that is
    not saved yet."""
    keys = _keys(ctx.session)
    saved_fmt, saved_prefix = settingscontent.numbering_for(content_now(ctx.session), permit_type or "")
    fmt, prefix = fmt or saved_fmt, prefix or saved_prefix
    problem = settingscontent.parse_format(fmt)
    if problem:
        raise HTTPException(422, problem)
    if not re.fullmatch(r"[A-Z0-9]{1,12}", prefix):
        raise HTTPException(422, "The prefix is 1 to 12 capital letters or digits.")
    day = datetime.now(timezone.utc).date()
    stem = settingscontent.counter_key(fmt, prefix, day)
    last = ctx.session.scalar(text("SELECT last_value FROM record_counters WHERE stem = :s"), {"s": stem}) or 0
    return {"number": settingscontent.record_number(fmt, prefix, day, last + 1), "format": fmt, "prefix": prefix, "next": last + 1,
            "permit_type": permit_type if permit_type in keys else None}


# ---------- writing ----------

def _lock(session):
    """One settings save at a time in this county, until the transaction ends."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jurisdiction_settings:' || current_setting('app.jurisdiction', true), 0))"))


def save(ctx, content, base_version=None, new_logo=None, event="settings.saved"):
    """Check `content` and store it as the next version (the caller's request is the transaction; this commits). 422 lists every problem with its
    path; 409 when nothing changed or when `base_version` is not the current version any more. `new_logo` is the logo an upload just stored."""
    _lock(ctx.session)
    row = current(ctx.session)
    old = row.content if row else {}
    if base_version is not None and base_version != (row.number if row else 0):
        raise HTTPException(409, "These settings were changed by someone else since you opened them. Reload the page and make your change again.")
    logo = new_logo if new_logo is not None else (old.get("branding") or {}).get("logo")
    errors, warnings = settingscontent.check(content, set(_keys(ctx.session)), logo)
    if errors:
        raise invalid(errors, "The settings have errors.")
    sha = settingscontent.sha256(content)
    if row is not None and row.content_sha256 == sha:
        raise HTTPException(409, f"No changes: these are the same as version {row.number}.")
    changed = settingscontent.changed_sections(old, content)
    saved = JurisdictionSettings(number=(row.number if row else 0) + 1, content=content, content_sha256=sha, changed=changed,
                                 created_by=ctx.who.user.id, actor_kind="platform" if ctx.root else "user")
    ctx.session.add(saved)
    ctx.session.flush()
    _log(ctx, event, ("settings", saved.id), {"version": saved.number, "changed": changed, "sha": sha[:12]})
    try:
        ctx.session.commit()
    except IntegrityError:
        ctx.session.rollback()
        raise HTTPException(409, "These settings were changed by someone else just now. Reload the page and try again.")
    return read(ctx)


def logo_info(data):
    """(content type, width, height) of an uploaded logo, or an HTTPException: PNG or JPEG only (checked by its first bytes and by decoding it),
    at most LOGO_MAX_BYTES, sides between LOGO_MIN_SIDE and LOGO_MAX_SIDE pixels. No SVG: it can carry scripts."""
    if not 0 < len(data) <= LOGO_MAX_BYTES:
        raise HTTPException(422, f"The logo is a PNG or JPEG of at most {LOGO_MAX_BYTES // 1000} KB.")
    kind = next((t for t, magic in LOGO_TYPES.items() if data.startswith(magic)), None)
    if kind is None:
        raise HTTPException(422, "The logo must be a PNG or JPEG image.")
    try:
        pix = pymupdf.Pixmap(data)
        width, height = pix.width, pix.height
    except Exception:
        raise HTTPException(422, "The logo could not be read as an image.")
    if not (LOGO_MIN_SIDE <= width <= LOGO_MAX_SIDE and LOGO_MIN_SIDE <= height <= LOGO_MAX_SIDE):
        raise HTTPException(422, f"The logo is {width} x {height} pixels; each side must be between {LOGO_MIN_SIDE} and {LOGO_MAX_SIDE}.")
    return kind, width, height


def upload_logo(ctx, data, name):
    kind, width, height = logo_info(data)
    sha = hashlib.sha256(data).hexdigest()
    key = logo_key(ctx.who.jurisdiction_id, sha)
    if not storage.exists(key):
        storage.put(key, data, content_type=kind)
    _lock(ctx.session)                      # read the current content under the same lock `save` takes, so a parallel save is not overwritten
    content = {**content_now(ctx.session)}
    logo = {"sha256": sha, "content_type": kind, "size": len(data), "width": width, "height": height, "name": (name or "logo")[:200]}
    content["branding"] = {**(content.get("branding") or {}), "logo": logo}
    return save(ctx, content, new_logo=logo)


def logo_key(county_id, sha):
    """Logos are stored per county (`logos/<county id>/<sha256>`), never shared between counties."""
    return f"logos/{county_id}/{sha}"


def logo_response(ctx):
    row = current(ctx.session)
    logo = ((row.content if row else {}).get("branding") or {}).get("logo")
    if not logo:
        raise HTTPException(404, "No logo")
    return Response(storage.get(logo_key(ctx.who.jurisdiction_id, logo["sha256"])), media_type=logo["content_type"],
                    headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})


# ---------- routes ----------

def register(router, base, ctx_dep, **route_args):
    """Add the settings routes to `router` under `base` ("" for the county, "/platform/counties/{county_id}" for the platform root). `ctx_dep(action)`
    gives the dependency that returns a `Ctx` (and checks that the caller may do `action`)."""
    read_, manage, any_role = ctx_dep("settings.read"), ctx_dep("settings.manage"), ctx_dep("access.read")
    path = base + "/settings"

    @router.get(path, **route_args)
    def get_route(ctx=Depends(read_)):
        """The current settings: `{version, content, warnings, meta}`. `version` is null until the first save."""
        return read(ctx)

    @router.put(path, **route_args)
    def put_route(body: SaveIn, ctx=Depends(manage)):
        """Save the whole settings content as the next version. 422 lists every problem with its path; 409 when nothing changed or `base_version` is stale."""
        return save(ctx, body.content, body.base_version)

    @router.get(path + "/history", **route_args)
    def history_route(limit: int = Query(100, ge=1, le=500), ctx=Depends(read_)):
        """Every saved version, newest first: number, who, when, which parts changed."""
        return history(ctx, limit)

    @router.get(path + "/versions/{number}", **route_args)
    def version_route(number: int, ctx=Depends(read_)):
        return read_version(ctx, number)

    @router.get(path + "/adopted", **route_args)
    def adopted_route(date: str | None = Query(None, max_length=10), ctx=Depends(read_)):
        """Which edition of each code applies on `date` (today by default): `{date, version, codes: [{code, edition, effective_from, ...}]}`."""
        return adopted(ctx, date)

    @router.get(path + "/numbering/preview", **route_args)
    def preview_route(permit_type: str | None = Query(None, max_length=60), format: str | None = Query(None, max_length=60),
                      prefix: str | None = Query(None, max_length=12), ctx=Depends(read_)):
        """The number the next application of `permit_type` would get now; `format` and `prefix` try unsaved ones. Takes no number."""
        return preview_number(ctx, permit_type, format, prefix)

    @router.post(path + "/logo", **route_args)
    async def logo_upload_route(file: UploadFile = File(...), ctx=Depends(manage)):
        """Upload the county's logo (PNG or JPEG, up to 500 KB): saved as a new settings version."""
        data = await file.read(LOGO_MAX_BYTES + 1)
        return await run_in_threadpool(upload_logo, ctx, data, file.filename)

    @router.get(path + "/logo", **route_args)
    def logo_route(ctx=Depends(any_role)):
        """The logo image (any role of the county; an image tag passes `?jurisdiction=<slug>`)."""
        return logo_response(ctx)
