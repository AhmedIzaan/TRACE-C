"""Support grants (T1.4; C11, P6): the county gives a platform root time-limited, read-only access to its data. No access by
default; every request made under a grant is written to the county's activity log.

A grant is a row in `support_grants` (a county table, row-level secured): `grantee_user_id` (a platform root, checked by a
trigger too), `granted_by` (the county admin), `reason`, `starts_at`, `ends_at` (at most 72 hours later; a database constraint)
and `revoked_at`. It is active from `starts_at` to `ends_at` unless revoked. The county admin (`support.manage`) creates, lists and
revokes grants; revoking ends access at the next request.

Under an active grant a root has the role `support` in that county (`authz.PERMISSIONS`): read only. `main.access` finds the grant
and calls `record_access`, which writes the activity row `support.accessed` (actor_kind `support`) for EVERY request, GET included, in
its own transaction, so the visit is logged even when the endpoint then refuses or fails. The row carries the method, the path
(never the query string, which can hold search terms) and the grant id, and the application's id when the path names one.

Functions here run in the request's county (row-level security) and leave the commit to the caller, except `record_access`.
"""
from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, literal_column, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import aliased

from . import activity, auth
from .models import Activity, Project, SupportGrant, User, now

MAX_HOURS = 72
MAX_REASON = 500
NOT_ROOT = "That email is not a platform support account."


class GrantIn(BaseModel):
    grantee_email: str
    hours: int
    reason: str


def active_where():
    """A criterion on `SupportGrant` for the grants that give access now."""
    return (SupportGrant.revoked_at.is_(None), SupportGrant.starts_at <= func.now(), SupportGrant.ends_at > func.now())


def active_grant(session, user_id):
    """The grant that gives this user (a platform root) access to the current county now, or None."""
    return session.scalars(select(SupportGrant).where(SupportGrant.grantee_user_id == user_id, *active_where())
                           .order_by(SupportGrant.ends_at.desc())).first()


def record_access(session, request, who, grant, resources):
    """Write `support.accessed` for this request, in the county's activity, and commit it. `resources` maps a path parameter to
    its model (`main.RESOURCES`): the application the path names, if any, is recorded so the project's own activity shows it."""
    project_id = None
    for name, model in resources.items():
        if name in request.path_params:
            row = session.get(model, request.path_params[name])
            project_id = None if row is None else (row.id if model is Project else row.project_id)
            break
    activity.record(session, who, "support.accessed", project_id=project_id, target=("grant", grant.id), actor_kind="support",
                    payload={"method": request.method, "path": activity.clip(request.url.path, 300), "grant": grant.id})
    session.commit()


# ---------- the county admin's side ----------

def status(grant):
    if grant.revoked_at is not None:
        return "revoked"
    return "active" if grant.starts_at <= now() < grant.ends_at else "expired"


def grant_out(grant, grantee, by, uses=0, last_used=None):
    return {"id": grant.id, "grantee_name": grantee.name, "grantee_email": grantee.email, "granted_by": by, "reason": grant.reason,
            "starts_at": grant.starts_at, "ends_at": grant.ends_at, "revoked_at": grant.revoked_at, "created_at": grant.created_at,
            "status": status(grant), "uses": uses, "last_used_at": last_used}


def listing(session):
    """The county's grants, newest first, with how often each was used (support.accessed rows) and when last."""
    granter = aliased(User)
    rows = session.execute(select(SupportGrant, User, granter.name).join(User, User.id == SupportGrant.grantee_user_id)
                           .outerjoin(granter, granter.id == SupportGrant.granted_by)
                           .order_by(SupportGrant.created_at.desc())).all()
    key = Activity.payload.op("->>")(literal_column("'grant'"))          # a literal, not a bind parameter, so GROUP BY matches the select
    used = {r.grant: (r.n, r.last) for r in session.execute(
        select(key.label("grant"), func.count(Activity.id).label("n"), func.max(Activity.created_at).label("last"))
        .where(Activity.event == "support.accessed").group_by(key))}
    return [grant_out(g, u, by, *used.get(g.id, (0, None))) for g, u, by in rows]


def create(session, who, body):
    """A new grant to a platform root, active now. The caller commits."""
    email = auth.clean_email(body.grantee_email)
    reason = body.reason.strip()
    if not 1 <= body.hours <= MAX_HOURS:
        raise HTTPException(422, f"Choose between 1 and {MAX_HOURS} hours.")
    if not 0 < len(reason) <= MAX_REASON:
        raise HTTPException(422, f"Give a reason (up to {MAX_REASON} characters).")
    grantee = session.scalar(select(User).where(User.email == email)) if email else None
    if grantee is None or not grantee.is_platform_root or grantee.disabled_at is not None:
        raise HTTPException(422, NOT_ROOT)
    if active_grant(session, grantee.id) is not None:
        raise HTTPException(409, f"{grantee.email} already has support access. Revoke it first to start a new one.")
    grant = SupportGrant(grantee_user_id=grantee.id, granted_by=who.user.id, reason=reason, starts_at=func.now(),
                         ends_at=func.now() + timedelta(hours=body.hours))      # both from the database clock, in one transaction
    session.add(grant)
    try:
        session.flush()
    except DBAPIError:                      # the database refused (not a root, or a window over 72 hours)
        raise HTTPException(422, NOT_ROOT)
    session.refresh(grant)
    activity.record(session, who, "support.granted", target=("grant", grant.id),
                    payload={"grantee": activity.clip(grantee.email), "hours": body.hours, "reason": activity.clip(reason, 300),
                             "ends": grant.ends_at.strftime("%Y-%m-%d %H:%M UTC")})
    return grant_out(grant, grantee, who.user.name)


def revoke(session, who, grant_id):
    """End a grant now. The caller commits."""
    grant = session.scalar(select(SupportGrant).where(SupportGrant.id == grant_id).with_for_update())
    if grant is None:
        raise HTTPException(404, "Grant not found")
    if status(grant) != "active":
        raise HTTPException(409, f"This grant has already {'been revoked' if grant.revoked_at else 'ended'}.")
    grant.revoked_at = now()
    grantee = session.get(User, grant.grantee_user_id)
    activity.record(session, who, "support.revoked", target=("grant", grant.id), payload={"grantee": activity.clip(grantee.email)})
    return grant_out(grant, grantee, who.user.name)


def access_log(session, limit, offset):
    """The county-wide list of support visits and grants, newest first (support.accessed, support.granted, support.revoked)."""
    where = Activity.event.in_(("support.accessed", "support.granted", "support.revoked"))
    rows = session.execute(select(Activity, User.name).outerjoin(User, User.id == Activity.actor_user_id).where(where)
                           .order_by(Activity.created_at.desc(), Activity.id.desc()).limit(limit).offset(offset)).all()
    items = [{**{c.name: getattr(a, c.name) for c in Activity.__table__.columns}, "actor_name": name} for a, name in rows]
    return {"items": items, "total": session.scalar(select(func.count(Activity.id)).where(where)), "limit": limit, "offset": offset}
