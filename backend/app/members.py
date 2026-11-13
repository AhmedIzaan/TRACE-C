"""Members and staff invitations (T1.6; C3, C4, C8, A11): what a county admin (`member.manage`) does. Accepting an invitation
is in `app/auth.py` (`/auth/invite/accept`): the person has no county context yet.

An invitation is a row in `invitations` (a county table) with the sha256 of a random token, valid 7 days, single use. It is
sent through the outbox (template `invite`; the payload is `secret`, so the link is removed once sent). Inviting an email
that has a pending invitation replaces it. A membership is ended, never deleted (`ended_at`); sessions stay but the access
check (`main.access`) finds no active membership. An outside reviewer needs `limits` ({applications: [project ids in this
county], disciplines: [...]}) and may have an end date (`expires_at`); no other role has either.

Finished invitations (accepted, revoked, or past `valid_until`) are deleted by the scheduler once they are INVITATION_KEEP_DAYS (30) old
(`purge_old_invitations`, T1.8). `fyp_app` has no DELETE on `invitations`; the database function `purge_invitations` (SECURITY DEFINER) does it
for every county, and only for rows that old.

Every function here runs in the admin's request (the county is the request's) and leaves the commit to the caller.
"""
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select, text

from . import activity, audit, auth, config, outbox
from .db import Session
from .models import Invitation, Jurisdiction, Membership, Project, User, now

log = logging.getLogger("members")

INVITE_TTL = timedelta(days=7)
INVITE_LIMIT = 50                 # invitations (new or resent) per county per hour
INVITE_WINDOW = 60 * 60
ROLES = ("county_admin", "review_lead", "reviewer", "outside_reviewer")
ROLE_LABELS = {"county_admin": "county admin", "review_lead": "review lead", "reviewer": "reviewer", "outside_reviewer": "outside reviewer"}
LIMIT_KEYS = {"applications", "disciplines"}
MAX_APPLICATIONS = 200
MAX_DISCIPLINES = 30

# A membership that gives access now: not ended and not past its end date. (The admin's list also shows an expired one, to extend or end it.)
ACTIVE = and_(Membership.ended_at.is_(None), or_(Membership.expires_at.is_(None), Membership.expires_at > func.now()))


class InviteIn(BaseModel):
    email: str
    role: str
    limits: dict | None = None
    expires_at: datetime | None = None


class MemberPatch(BaseModel):
    """Only the fields sent change. Moving to another role clears `limits` and `expires_at` unless the new role is outside_reviewer."""
    role: str | None = None
    limits: dict | None = None
    expires_at: datetime | None = None


# ---------- checks ----------

def _aware(value):
    return None if value is None else (value if value.tzinfo else value.replace(tzinfo=timezone.utc))


def clean_limits(session, role, limits, expires_at):
    """(limits, expires_at) for a membership of `role`, or 422 with the reason."""
    if role not in ROLES:
        raise HTTPException(422, f"Role must be one of: {', '.join(ROLES)}.")
    expires_at = _aware(expires_at)
    if role != "outside_reviewer":
        if limits or expires_at is not None:
            raise HTTPException(422, "Limits and an end date are for outside reviewers only.")
        return {}, None
    limits = limits or {}
    if set(limits) - LIMIT_KEYS:
        raise HTTPException(422, f"Limits may only name: {', '.join(sorted(LIMIT_KEYS))}.")
    apps, disciplines = limits.get("applications"), limits.get("disciplines")
    if not (isinstance(apps, list) and apps and all(isinstance(a, str) for a in apps) and len(apps) <= MAX_APPLICATIONS):
        raise HTTPException(422, "An outside reviewer needs at least one application.")
    if not (isinstance(disciplines, list) and disciplines and all(isinstance(d, str) and d.strip() for d in disciplines)
            and len(disciplines) <= MAX_DISCIPLINES):
        raise HTTPException(422, "An outside reviewer needs at least one discipline.")
    apps = list(dict.fromkeys(apps))
    disciplines = list(dict.fromkeys(d.strip().lower()[:40] for d in disciplines))
    if session.scalar(select(func.count(Project.id)).where(Project.id.in_(apps))) != len(apps):      # row-level security: this county's only
        raise HTTPException(422, "An application in the limits does not exist in this county.")
    if expires_at is not None and expires_at <= now():
        raise HTTPException(422, "The end date must be in the future.")
    return {"applications": apps, "disciplines": disciplines}, expires_at


def _summary(limits):
    """Short facts about limits for an activity payload."""
    return {"applications": len(limits.get("applications", [])), "disciplines": limits.get("disciplines", [])} if limits else {}


def invite_limited(jurisdiction_id):
    """429 when this county has sent INVITE_LIMIT invitations (new or resent) in the last hour. Redis down: 503."""
    key = f"invite_rate:{jurisdiction_id}"
    try:
        pipe = auth.redis().pipeline()
        pipe.incr(key)
        pipe.expire(key, INVITE_WINDOW, nx=True)
        count = pipe.execute()[0]
    except Exception:
        log.exception("invite limiter unavailable")
        raise HTTPException(503, "Invitations are temporarily unavailable.")
    if count > INVITE_LIMIT:
        raise HTTPException(429, f"Too many invitations this hour (limit {INVITE_LIMIT}). Try again later.")


# ---------- output ----------

def member_out(m, user):
    return {"id": m.id, "user_id": user.id, "name": user.name, "email": user.email, "role": m.role, "limits": m.limits,
            "expires_at": m.expires_at, "created_at": m.created_at,
            "expired": m.expires_at is not None and m.expires_at <= now()}


def invitation_out(inv, inviter=None):
    return {"id": inv.id, "email": inv.email, "role": inv.role, "limits": inv.limits, "expires_at": inv.expires_at,
            "created_at": inv.created_at, "valid_until": inv.valid_until, "expired": inv.valid_until <= now(),
            "invited_by": inviter}


def purge_old_invitations():
    """Scheduler task: delete the invitations that were accepted, revoked or expired more than INVITATION_KEEP_DAYS ago, in every county.
    Writes the platform event `invitations.purged` (a count, nothing else) when it deleted any."""
    with Session() as session:
        deleted = session.execute(text("SELECT purge_invitations(:d)"), {"d": config.INVITATION_KEEP_DAYS}).scalar()
        if deleted:
            audit.record(session, "invitations.purged", payload={"deleted": deleted, "keep_days": config.INVITATION_KEEP_DAYS})
            log.info("deleted %s old invitations", deleted)
        session.commit()
    return deleted


def pending(inv_id=None):
    where = [Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None)]
    return select(Invitation).where(*where, *([Invitation.id == inv_id] if inv_id else []))


def listing(session):
    members = session.execute(select(Membership, User).join(User, User.id == Membership.user_id).where(Membership.ended_at.is_(None))
                              .order_by(Membership.created_at)).all()
    invites = session.execute(pending().add_columns(User.name).outerjoin(User, User.id == Invitation.invited_by)
                              .order_by(Invitation.created_at.desc())).all()
    return {"members": [member_out(m, u) for m, u in members], "invitations": [invitation_out(i, by) for i, by in invites]}


# ---------- invitations ----------

def _send(session, who, inv, token):
    jurisdiction = session.get(Jurisdiction, inv.jurisdiction_id)
    outbox.add(session, "email", {"to": inv.email, "template": "invite", "secret": True, "context": {
        "app_url": config.APP_URL, "link": f"{config.APP_URL}/accept-invite?token={token}", "county": jurisdiction.name,
        "role": ROLE_LABELS[inv.role], "inviter": who.user.name, "days": int(INVITE_TTL.total_seconds() // 86400),
        "outside": inv.role == "outside_reviewer", "ends": inv.expires_at.strftime("%Y-%m-%d") if inv.expires_at else None}})


def invite(session, who, body, actor_kind=None):
    """A new invitation (replacing a pending one for the same email). The caller commits. `actor_kind="platform"`: the platform
    root inviting a county's first admin (T1.4); the activity row then says so."""
    email = auth.clean_email(body.email)
    if email is None:
        raise HTTPException(422, "Enter a valid email address.")
    limits, ends = clean_limits(session, body.role, body.limits, body.expires_at)
    user = session.scalar(select(User).where(User.email == email))
    if user is not None and user.is_platform_root:
        raise HTTPException(409, "A platform account cannot join a county. Use a support grant instead.")
    if user is not None and session.scalar(select(Membership.id).where(Membership.user_id == user.id, ACTIVE)):
        raise HTTPException(409, f"{email} is already a member of this county.")
    invite_limited(who.jurisdiction_id)
    replaced = session.scalar(pending().where(Invitation.email == email).with_for_update())
    if replaced is not None:
        replaced.revoked_at = now()
        session.flush()                      # the unique index allows one pending invitation per email
    token = auth.new_token()
    inv = Invitation(email=email, role=body.role, limits=limits, expires_at=ends, token_hash=auth.digest(token),
                     invited_by=who.user.id, valid_until=now() + INVITE_TTL)
    session.add(inv)
    session.flush()
    _send(session, who, inv, token)
    activity.record(session, who, "member.invited", target=("invitation", inv.id), actor_kind=actor_kind,
                    payload={"email": activity.clip(email), "role": inv.role, **_summary(limits), **({"replaced": True} if replaced else {})})
    return invitation_out(inv, who.user.name)


def _pending_or_404(session, invitation_id):
    inv = session.scalar(pending(invitation_id).with_for_update())
    if inv is None:
        raise HTTPException(404, "Invitation not found")
    return inv


def resend(session, who, invitation_id):
    """A new link for a pending invitation (the old link stops working; 7 days again). The caller commits."""
    inv = _pending_or_404(session, invitation_id)
    invite_limited(who.jurisdiction_id)
    token = auth.new_token()
    inv.token_hash = auth.digest(token)
    inv.valid_until = now() + INVITE_TTL
    _send(session, who, inv, token)
    activity.record(session, who, "member.invited", target=("invitation", inv.id),
                    payload={"email": activity.clip(inv.email), "role": inv.role, "resent": True})
    return invitation_out(inv, who.user.name)


def revoke(session, who, invitation_id):
    inv = _pending_or_404(session, invitation_id)
    inv.revoked_at = now()
    activity.record(session, who, "member.invite_revoked", target=("invitation", inv.id),
                    payload={"email": activity.clip(inv.email), "role": inv.role})


# ---------- members ----------

def _active_member_or_404(session, membership_id):
    row = session.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                          .where(Membership.id == membership_id, Membership.ended_at.is_(None)).with_for_update(of=Membership)).first()
    if row is None:
        raise HTTPException(404, "Member not found")
    return row


def _keep_an_admin(session, membership):
    """409 when `membership` is the county's last active admin. Locks the admin rows, so two admins cannot remove each other
    at the same moment."""
    admins = session.scalars(select(Membership.id).where(Membership.role == "county_admin", ACTIVE).with_for_update()).all()
    if not [a for a in admins if a != membership.id]:
        raise HTTPException(409, "This is the last county admin. Make someone else an admin first.")


def change(session, who, membership_id, body):
    """Change a member's role, limits or end date. The caller commits."""
    m, user = _active_member_or_404(session, membership_id)
    role = body.role or m.role
    fields = body.model_fields_set
    keeps_outside = role == "outside_reviewer" and m.role == "outside_reviewer"
    limits = body.limits if "limits" in fields else (m.limits if keeps_outside else None)
    ends = body.expires_at if "expires_at" in fields else (m.expires_at if keeps_outside else None)
    limits, ends = clean_limits(session, role, limits, ends)
    if (role, limits, ends) == (m.role, m.limits, m.expires_at):
        return member_out(m, user)
    if m.role == "county_admin" and role != "county_admin":
        _keep_an_admin(session, m)
    old = m.role
    m.role, m.limits, m.expires_at = role, limits, ends
    activity.record(session, who, "member.role_changed", target=("membership", m.id),
                    payload={"email": activity.clip(user.email), "from": old, "to": role, **_summary(limits),
                             **({"ends": ends.strftime("%Y-%m-%d")} if ends else {})})
    return member_out(m, user)


def end(session, who, membership_id):
    """End a membership: access stops at once (sessions stay, but the access check finds no membership). The caller commits."""
    m, user = _active_member_or_404(session, membership_id)
    if m.role == "county_admin":
        _keep_an_admin(session, m)
    m.ended_at = now()
    activity.record(session, who, "member.ended", target=("membership", m.id),
                    payload={"email": activity.clip(user.email), "role": m.role, "self": user.id == who.user.id})
