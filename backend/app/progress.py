"""Live progress (T4.1, K8): server-sent events for what the system is doing with an application.

    GET /projects/{id}/progress                    staff: every job of the application
    GET /portal/{county}/applications/{id}/progress  the applicant: one line (where it is, and how far)

Each connection starts with the current state, then sends a new one only when it changes, and ends (`event: end`) when
nothing is running any more, so the browser closes it. A reconnect just starts again from the current state, so nothing
needs replaying. The stream checks the database once a second; a comment line every 15 quiet seconds keeps proxies from
closing it and shows a gone client. It ends by itself after `LIMIT` seconds (the browser reconnects if work is still running).
"""
import json
import time

from sqlalchemy import select

from .db import Session, use_jurisdiction
from .models import Job, Project

POLL = 1.0
LIMIT = 30 * 60
HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}
WAITING = ("submitted", "processing")          # states in which the system, not a person, has the move
ACTIVE = ("queued", "running")


def _jobs(session, project_id):
    return session.scalars(select(Job).where(Job.project_id == project_id).order_by(Job.created_at.desc()).limit(5)).all()


def staff(session, project_id):
    """Every recent job with its step and progress, and whether any is still going."""
    project = session.get(Project, project_id)
    jobs = _jobs(session, project_id)
    busy = any(j.status in ACTIVE for j in jobs)
    return {"state": project.state if project else None, "busy": busy, "done": not busy,
            "jobs": [{"id": j.id, "kind": j.kind, "status": j.status, "step": j.step, "progress": round(j.progress or 0.0, 3), "error": j.error}
                     for j in jobs]}


def applicant(session, project_id):
    """One line for the applicant: where the application is and how far the checks are. No step names, no errors."""
    project = session.get(Project, project_id)
    jobs = [j for j in _jobs(session, project_id) if j.kind == "extraction"]
    latest = jobs[0] if jobs else None
    waiting = project is not None and project.state in WAITING
    working = waiting and latest is not None and latest.status in ACTIVE      # a state the worker has not moved on, with no job running, would never end
    failed = bool(waiting and latest and latest.status == "failed")
    return {"state": project.state if project else None, "progress": round(latest.progress or 0.0, 3) if working else None,
            "failed": failed, "done": not working}


def stream(jurisdiction_id, project_id, shape, *, poll=POLL, limit=LIMIT, sleep=time.sleep):
    """The event stream (an iterator of text). `shape` is `staff` or `applicant`."""
    yield "retry: 3000\n\n"
    last, quiet, started = None, 0, time.monotonic()
    while time.monotonic() - started < limit:
        with use_jurisdiction(jurisdiction_id), Session() as session:
            now = shape(session, project_id)
        if now != last:
            last, quiet = now, 0
            yield f"event: progress\ndata: {json.dumps(now, default=str)}\n\n"
        else:
            quiet += 1
            if quiet % 15 == 0:
                yield ": keep-alive\n\n"
        if now["done"]:
            yield "event: end\ndata: {}\n\n"
            return
        sleep(poll)
