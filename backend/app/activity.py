"""The activity log (T1.7, J3, I10, M4): who did what, when, on which application. One table, `activity`, append-only.

    activity.record(session, who, "file.uploaded", project_id=..., version_id=..., target=("file", file.id), payload={...})
    session.commit()

`record` only adds the row to the caller's session, so it is saved or lost together with the change it describes: write
it next to the change, before the commit. `who` is the logged-in `authz.Access`, or None for the system (the worker, the
scheduler). The row's jurisdiction is the request's or job's (like every county row), never a parameter.

Rules for events: the name is `<thing>.<past tense>` (a dotted word pair); the payload is a small dict of facts (names,
counts, field names, old and new short values), never a secret, a token, a password or the contents of a file; a payload
over `MAX_PAYLOAD` characters is a bug and raises. Every endpoint that changes data writes one (test30 checks).
"""
import json

from .models import Activity

MAX_PAYLOAD = 2000


def clip(value, n=200):
    """A value for a payload: text cut to `n` characters."""
    return value[:n] if isinstance(value, str) else value


def record(session, who, event, *, project_id=None, version_id=None, target=None, payload=None, actor_kind=None):
    """Add one activity row to `session`. `target`: (type, id) of the thing the event is about. `actor_kind`: "support" for a
    platform user acting under a county's grant (T1.4); otherwise "user" when `who` is given, else "system"."""
    payload = payload or {}
    if len(json.dumps(payload, default=str)) > MAX_PAYLOAD:
        raise ValueError(f"Activity payload of {event} is over {MAX_PAYLOAD} characters: keep it small")
    kind = actor_kind or ("user" if who is not None else "system")
    row = Activity(project_id=project_id, version_id=version_id, actor_user_id=who.user.id if who is not None else None,
                   actor_kind=kind, event=event, target_type=target[0] if target else None, target_id=target[1] if target else None,
                   payload=payload)
    session.add(row)
    return row
