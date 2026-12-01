"""Workflow Notify blocks (T11.4, F3): structured emails queued via the transactional outbox."""
import re

from sqlalchemy import select

from . import config, outbox, reminders
from .models import Jurisdiction, PermitType, Project, QueueMember, User

TARGETS = ("applicant", "leads", "queue")
PLACEHOLDERS = ("county", "record_number", "permit_type", "project", "step", "name")
ID_RE = re.compile(r"notify_[a-f0-9]{32}")
QUEUE_RE = re.compile(r"[a-z0-9_]{1,60}")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
MAX_SUBJECT = 200
MAX_MESSAGE = 2000


def valid(node, queues=None):
    if not isinstance(node, dict):
        return False
    step_id = node.get("id")
    target = node.get("target")
    queue = node.get("queue")
    subject = node.get("subject")
    message = node.get("message")
    if not isinstance(step_id, str) or not ID_RE.fullmatch(step_id):
        return False
    if target not in TARGETS:
        return False
    if target == "queue":
        if not isinstance(queue, str) or not QUEUE_RE.fullmatch(queue):
            return False
        if queues is not None and queue not in queues:
            return False
    elif queue not in ("", None):
        return False
    return (isinstance(subject, str) and 1 <= len(subject.strip()) <= MAX_SUBJECT
            and isinstance(message, str) and 1 <= len(message.strip()) <= MAX_MESSAGE)


def _clean_line(value):
    return " ".join("".join(c if c.isprintable() else " " for c in str(value)).split())


def fill(text, context, *, multiline=False):
    """Replace offered `{placeholder}` tokens with printable values without template execution."""
    def one(match):
        key = match.group(1)
        if key in PLACEHOLDERS and key in context:
            return _clean_line(context[key])
        return match.group(0)

    if not multiline:
        return _clean_line(PLACEHOLDER.sub(one, text))
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cleaned = ["".join(c if c.isprintable() else " " for c in PLACEHOLDER.sub(one, line)).rstrip() for line in lines]
    return "\n".join(cleaned)


def recipients(session, project, node):
    """Resolve deduplicated `(name, email)` recipients for a Notify node."""
    target = node["target"]
    raw = []
    if target == "applicant":
        owner = session.get(User, project.owner_user_id) if project.owner_user_id else None
        if owner is not None and owner.disabled_at is None and owner.email:
            raw = [(owner.name or "there", owner.email)]
        elif owner is None and project.applicant_email:
            raw = [(project.applicant_name or "there", project.applicant_email)]
    elif target == "leads":
        raw = sorted(reminders._people(session, reminders.LEADS).values(), key=lambda pair: pair[1].lower())
    elif target == "queue":
        in_queue = {r.user_id for r in session.scalars(select(QueueMember).where(QueueMember.queue == node["queue"])).all()}
        people = reminders._people(session, reminders.STAFF, in_queue) if in_queue else reminders._people(session, reminders.LEADS)
        raw = sorted(people.values(), key=lambda pair: pair[1].lower())

    out, seen = [], set()
    for name, email in raw:
        clean = (email or "").strip()
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            out.append((name or "there", clean))
    return out


def emails(session, project, node, step_title):
    """The emails a Notify node sends on `project`: [(email, context)] with the subject and message filled. Sends nothing."""
    county = session.get(Jurisdiction, project.jurisdiction_id)
    permit = session.get(PermitType, project.permit_type_id) if project.permit_type_id else None
    record_number = project.record_number or project.name
    permit_type = permit.name if permit else project.name
    link = (f"{config.APP_URL}/{county.slug}/applications/{project.id}"
            if node["target"] == "applicant" else f"{config.APP_URL}/projects/{project.id}")
    out = []
    for name, email in recipients(session, project, node):
        ctx = {"name": name, "county": county.name, "record_number": record_number, "permit_type": permit_type,
               "project": project.name, "step": step_title}
        subject = fill(node["subject"], ctx, multiline=False).strip()[:MAX_SUBJECT] or step_title[:MAX_SUBJECT]
        message = fill(node["message"], ctx, multiline=True).strip()[:MAX_MESSAGE]
        out.append((email, {"name": name, "county": county.name, "record_number": record_number,
                            "subject": subject, "message": message, "link": link}))
    return out


def send(session, run, step, node):
    """Queue `workflow_notify` emails in the caller's transaction and return step result metadata."""
    project = session.get(Project, run.project_id)
    target = node["target"]
    people = emails(session, project, node, step.title or step.node_id)
    for email, context in people:
        outbox.add(session, "email", {"to": email, "template": "workflow_notify", "context": context})

    result = {"target": target, "queued": len(people)}
    if target == "queue":
        result["queue"] = node["queue"]
    if not people:
        result["reason"] = "no_recipients"
    return result
