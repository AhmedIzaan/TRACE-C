"""The platform audit log (T1.4): who logged in, changed a password, accepted an invitation, and what the platform root did.
One global table, `platform_events`, append-only (like `activity`, but with no county, because a user has none when logging in).

    audit.record(session, "password.changed", actor=user.id, ip=ip)        # in the caller's transaction, before the commit
    audit.log("login.failed", ip=ip, payload={"email_hash": ...})           # its own transaction, for a request that then fails

Events: `login.ok`, `login.demo`, `login.failed`, `logout`, `signup`, `password.reset`, `password.changed`, `invite.accepted`,
`jurisdiction.created`, `jurisdiction.updated`, `admin.invited`, `root.promoted`/`root.removed` (by the owner script). A county's own
history (what its people and its support visitors did) is the `activity` log, not this one.

The payload is a small dict of facts. Never a password, token, link or file content; an email only as its sha256 (failed
logins) or, for a root's invitation, the invited address.
"""
import hashlib
import json

from .db import Session
from .models import PlatformEvent

MAX_PAYLOAD = 1000


def email_hash(email):
    return hashlib.sha256((email or "").encode()).hexdigest()


def _row(event, actor, target, payload, ip):
    payload = payload or {}
    if len(json.dumps(payload, default=str)) > MAX_PAYLOAD:
        raise ValueError(f"Platform event payload of {event} is over {MAX_PAYLOAD} characters: keep it small")
    return PlatformEvent(actor_user_id=actor, event=event, target=f"{target[0]}:{target[1]}" if target else None, payload=payload,
                         ip=ip[:45] if ip else None)


def record(session, event, *, actor=None, target=None, payload=None, ip=None):
    """Add one event to `session` (saved or lost with the caller's change). `target`: (type, id)."""
    row = _row(event, actor, target, payload, ip)
    session.add(row)
    return row


def log(event, *, actor=None, target=None, payload=None, ip=None):
    """Write one event in its own transaction, for a request that fails afterwards (a failed login)."""
    with Session() as session:
        session.add(_row(event, actor, target, payload, ip))
        session.commit()
