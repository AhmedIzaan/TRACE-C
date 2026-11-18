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

The county always knows (T1.8): every active county admin gets the mail `grant_created` when a grant is made, and the scheduler
(`notify_expiring`) sends `grant_expiring` once per grant (`support_grants.expiry_notice_sent_at`) when it has GRANT_NOTICE_HOURS (2) left,
or right after its start when it is shorter than that, so a 1-hour grant is announced at once and not only at the end.

Functions here run in the request's county (row-level security) and leave the commit to the caller, except `record_access`.
"""
from datetime import timedelta

import logging

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, literal_column, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import aliased

from . import activity, auth, config, members, outbox
from .db import Session, use_jurisdiction
from .models import Activity, Jurisdiction, Membership, Project, SupportGrant, User, now

log = logging.getLogger("support")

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


# ---------- mails to the county's admins (T1.8) ----------

def _ends(grant):
    return grant.ends_at.strftime("%Y-%m-%d %H:%M UTC")


def _left(grant):
    """Time left, as words: "3 hours", "45 minutes"."""
    minutes = max(int((grant.ends_at - now()).total_seconds() // 60), 1)
    if minutes >= 60:
        hours = minutes // 60
        return f"{hours} hour" + ("" if hours == 1 else "s")
    return f"{minutes} minute" + ("" if minutes == 1 else "s")


def mail_admins(session, template, grant, grantee, **extra):
    """Queue `template` to every active county admin of the grant's county (in the caller's transaction). Returns how many."""
    county = session.get(Jurisdiction, grant.jurisdiction_id)
    admins = session.execute(select(User.name, User.email).join(Membership, Membership.user_id == User.id)
                             .where(Membership.role == "county_admin", members.ACTIVE, User.disabled_at.is_(None))
                             .order_by(User.email)).all()
    for admin in admins:
        outbox.add(session, "email", {"to": admin.email, "template": template, "context": {
            "name": admin.name, "app_url": config.APP_URL, "link": f"{config.APP_URL}/members", "county": county.name,
            "grantee_name": grantee.name, "grantee_email": grantee.email, "reason": grant.reason, "ends": _ends(grant), **extra}})
    return len(admins)


def notify_expiring():
    """Scheduler task: for every county, queue `grant_expiring` for each active grant with at most GRANT_NOTICE_HOURS left that has
    not been announced, and set `expiry_notice_sent_at` in the same transaction (a failure leaves it unset, so the next tick retries;
    one UPDATE claims the grant, so two schedulers never send it twice). A grant made shorter than that is announced right away."""
    with Session() as session:
        county_ids = session.scalars(select(Jurisdiction.id)).all()
    for county_id in county_ids:
        with use_jurisdiction(county_id), Session() as session:
            ids = session.execute(text(
                "UPDATE support_grants SET expiry_notice_sent_at = now() WHERE expiry_notice_sent_at IS NULL AND revoked_at IS NULL "
                "AND starts_at <= now() AND ends_at > now() AND ends_at - now() <= make_interval(hours => :h) RETURNING id"),
                {"h": config.GRANT_NOTICE_HOURS}).scalars().all()
            for grant_id in ids:
                grant = session.get(SupportGrant, grant_id)
                mail_admins(session, "grant_expiring", grant, session.get(User, grant.grantee_user_id), left=_left(grant))
            session.commit()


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
    mail_admins(session, "grant_created", grant, grantee, granted_by=who.user.name, left=_left(grant))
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
