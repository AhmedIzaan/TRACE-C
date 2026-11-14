"""The outbox (T1.5): side effects (emails now; server-sent events and webhooks later) are written as rows in the same
transaction as the change that causes them, and sent afterwards by the `send_outbox` job. A rolled-back change leaves no
row, so nothing is sent for it. `outbox` is a platform table: no row-level security (`jurisdiction_id` is for reporting).

Row life: `pending` -> `sending` (claimed) -> `sent`. A failed send goes back to `pending` with a later
`next_attempt_at` (backoff), and after MAX_ATTEMPTS to `failed`. A row stuck in `sending` for STALE_AFTER (the worker
died) goes back to `pending`. The row id is the idempotency key given to the mailer, so a send repeated after a crash
is not a second email.
"""
import logging
import traceback
from datetime import datetime, timedelta, timezone

from redis import Redis
from rq import Queue
from sqlalchemy import event, text
from sqlalchemy.orm import Session as OrmSession

from . import config, mailer
from .db import Session, current_jurisdiction
from .models import Outbox, new_id

log = logging.getLogger("outbox")

MAX_ATTEMPTS = 8
BACKOFF = [timedelta(minutes=m) for m in (1, 5, 30, 120, 360, 720, 1440)]   # wait after failed attempt 1, 2, ...
STALE_AFTER = timedelta(minutes=10)
BATCH = 20
HANDLERS = {"email": mailer.send_email}          # kind -> function(payload, key); later: sse, webhook
QUEUE = "outbox"


def add(session, kind, payload):
    """Add an outbox row to the caller's transaction. Never commits: if the caller rolls back, there is no row. An email of a template a county
    may reword (`mailer.OVERRIDABLE`), made inside a county, carries that county's override of its subject and intro (T2.7)."""
    if kind == "email" and payload.get("template") in mailer.OVERRIDABLE and current_jurisdiction.get() is not None:
        from . import county_settings           # here, not at the top: county_settings imports modules that import this one
        override = county_settings.email_override(session, payload["template"])
        if override:
            payload = {**payload, "override": override}
    row = Outbox(id=new_id(), kind=kind, payload=payload, jurisdiction_id=current_jurisdiction.get())   # id now, so the caller can read it
    session.add(row)
    session.info["outbox_added"] = True
    return row


def trigger():
    """Ask a worker to run `send_outbox`, unless one is already waiting (it will take every due row). If Redis is down
    the scheduler still enqueues it, so rows are never stuck."""
    try:
        queue = Queue(QUEUE, connection=Redis.from_url(config.REDIS_URL))
        if queue.count == 0:
            queue.enqueue("app.outbox.send_outbox", job_timeout=600)
    except Exception:
        log.warning("could not enqueue send_outbox", exc_info=True)


@event.listens_for(OrmSession, "after_commit")
def _after_commit(session):
    if session.info.pop("outbox_added", False):
        trigger()


@event.listens_for(OrmSession, "after_rollback")
def _after_rollback(session):
    session.info.pop("outbox_added", None)


def _now():
    return datetime.now(timezone.utc)


def recover_stale(session):
    """Rows stuck in `sending` (the worker died between claim and mark) go back to `pending`, or to `failed` when out of attempts."""
    cutoff = _now() - STALE_AFTER
    session.execute(text("UPDATE outbox SET status = CASE WHEN attempts >= :m THEN 'failed' ELSE 'pending' END, "
                         "last_error = 'worker died while sending', next_attempt_at = now() "
                         "WHERE status = 'sending' AND claimed_at < :cutoff"), {"m": MAX_ATTEMPTS, "cutoff": cutoff})
    session.commit()


def claim(session, limit=BATCH):
    """Take due `pending` rows (several workers never get the same row) and mark them `sending`. Commits."""
    rows = session.execute(text(
        "UPDATE outbox SET status = 'sending', attempts = attempts + 1, claimed_at = now() "
        "WHERE id IN (SELECT id FROM outbox WHERE status = 'pending' AND next_attempt_at <= now() "
        "ORDER BY next_attempt_at, created_at LIMIT :n FOR UPDATE SKIP LOCKED) RETURNING id, kind, payload, attempts"),
        {"n": limit}).all()
    session.commit()
    return rows


def mark_sent(session, row_id):
    # A payload marked "secret" (reset and verification links) loses its context once sent, so the token does not stay in the table.
    session.execute(text("UPDATE outbox SET status = 'sent', sent_at = now(), last_error = NULL, "
                         "payload = CASE WHEN payload->>'secret' = 'true' THEN payload - 'context' ELSE payload END "
                         "WHERE id = :id AND status = 'sending'"), {"id": row_id})
    session.commit()


def mark_failed_attempt(session, row_id, attempts, error):
    """Back off (1, 5, 30 min ...) or give up after MAX_ATTEMPTS."""
    if attempts >= MAX_ATTEMPTS:
        status, wait = "failed", timedelta(0)
    else:
        status, wait = "pending", BACKOFF[min(attempts, len(BACKOFF)) - 1]
    session.execute(text("UPDATE outbox SET status = :s, last_error = :e, next_attempt_at = :t WHERE id = :id AND status = 'sending'"),
                    {"s": status, "e": error[:2000], "t": _now() + wait, "id": row_id})
    session.commit()


def send_one(row):
    """Send one claimed row. Raises on failure."""
    handler = HANDLERS.get(row.kind)
    if handler is None:
        raise ValueError(f"no handler for outbox kind {row.kind!r}")
    handler(row.payload, row.id)


def run_once():
    """One pass: recover stale rows, claim due rows, send each. Returns the number sent."""
    sent = 0
    with Session() as session:
        recover_stale(session)
        while True:
            rows = claim(session)
            for row in rows:
                try:
                    send_one(row)
                except Exception as error:
                    log.warning("outbox %s failed (attempt %s): %s", row.id, row.attempts, error)
                    mark_failed_attempt(session, row.id, row.attempts, "".join(traceback.format_exception_only(error)).strip())
                else:
                    mark_sent(session, row.id)
                    sent += 1
            if len(rows) < BATCH:
                return sent


def send_outbox():
    """The RQ job."""
    return run_once()
