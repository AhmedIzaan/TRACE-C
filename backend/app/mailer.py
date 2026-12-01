"""Email: a mailer interface, the log mailer used in dev, and Jinja2 templates in `config/email/`.

A county may reword the subject and add an intro line to some templates (`OVERRIDABLE`, T2.7): `outbox.add` copies the county's override into the
payload and `render` applies it with safe placeholder substitution (`fill`).

`send(to, subject, text, html, key)`: `key` is the outbox id and the idempotency key. The log mailer writes one file per
key (`MAIL_DIR/<key>.eml`, overwritten on a resend), so a send repeated after a crash is not a second email. A real
provider's mailer passes `key` as its idempotency header. Templates: `config/email/<name>.txt` (first line
`Subject: ...`, then the text) and `<name>.html` (optional); both are rendered with the same context.
"""
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from . import config

log = logging.getLogger("mailer")

# Templates a county may reword (T2.7): the mails sent on a county's behalf, and the {placeholders} each offers to a county's subject and intro
# (every one is in the template's context). Password and verification mails are the platform's own and are never reworded.
OVERRIDABLE = {
    "invite": ["county", "inviter", "role", "days"],
    "grant_created": ["county", "name", "grantee_name", "left"],
    "grant_expiring": ["county", "name", "grantee_name", "left"],
    # To the applicant (T4.3, J2): received, returned at intake (the county's message is in the body, not a placeholder), accepted into review.
    "application_submitted": ["county", "name", "record_number", "permit_type"],
    "application_returned": ["county", "name", "record_number", "permit_type"],
    "application_accepted": ["county", "name", "record_number", "permit_type"],
    "application_corrections": ["county", "name", "record_number", "permit_type"],
    "application_approved": ["county", "name", "record_number", "permit_type"],
    # To staff about tasks (T5.4, J2): given to you, due soon, overdue. The digest to leads is ours.
    "task_assigned": ["county", "name", "record_number", "title", "due"],
    "task_due_soon": ["county", "name", "record_number", "title", "due"],
    "task_overdue": ["county", "name", "record_number", "title", "due"],
}
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


class LogMailer:
    """Dev mailer: writes the mail to a file instead of sending it."""

    def send(self, to, subject, text, html, key):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError(f"bad mail key {key!r}")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = config.MAIL_FROM, to, subject
        msg["X-Idempotency-Key"] = key
        msg.set_content(text, cte="8bit")      # not quoted-printable: the file stays readable (links are not split)
        if html:
            msg.add_alternative(html, subtype="html", cte="8bit")
        config.MAIL_DIR.mkdir(parents=True, exist_ok=True)
        path = config.MAIL_DIR / f"{key}.eml"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(bytes(msg))
        os.replace(tmp, path)            # all or nothing, and the same key always lands on the same file
        log.info("mail %s to %s: %s", key, to, subject)


def _message(to, subject, text, html, key):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.MAIL_FROM, to, subject
    msg["X-Idempotency-Key"] = key
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


class SmtpMailer:
    """Sends through an SMTP server (`SMTP_HOST`, `SMTP_PORT`, optional `SMTP_USER`/`SMTP_PASSWORD`). A failure raises, so the outbox keeps the mail and
    tries again later; `key` travels as the `X-Idempotency-Key` header and the Message-ID, so a retry after a crash is recognisable as the same mail."""

    def send(self, to, subject, text, html, key):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError(f"bad mail key {key!r}")
        msg = _message(to, subject, text, html, key)
        msg["Message-ID"] = f"<{key}@{config.MAIL_FROM.rpartition('@')[2] or 'localhost'}>"
        context = ssl.create_default_context()
        if config.SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=context, timeout=30)
        else:
            server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30)
        with server:
            if config.SMTP_PORT != 465:
                server.starttls(context=context)
            if config.SMTP_USER:
                server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.send_message(msg)
        log.info("mail %s to %s: %s", key, to, subject)


def get_mailer():
    if config.MAILER == "log":
        return LogMailer()
    if config.MAILER == "smtp":
        if not config.SMTP_HOST:
            raise RuntimeError("MAILER=smtp needs SMTP_HOST")
        return SmtpMailer()
    raise RuntimeError(f"Unknown MAILER {config.MAILER!r}: use 'log' or 'smtp'")


def fill(text, template, context):
    """`text` with each `{name}` that `OVERRIDABLE[template]` offers replaced by the context's value (as one line of text). Nothing else is
    evaluated: not Jinja, not another `{...}`; a placeholder the template does not offer stays as written. The result is only ever passed to
    a template as a value (`{{ intro }}`, escaped in HTML), never compiled as a template."""
    offered = OVERRIDABLE.get(template, [])

    def one(m):
        if m.group(1) in offered and m.group(1) in context:
            return " ".join("".join(c if c.isprintable() else " " for c in str(context[m.group(1)])).split())
        return m.group(0)
    return PLACEHOLDER.sub(one, text)


def render(template, context, override=None):
    """(subject, text, html) from `config/email/<template>.txt` and `.html` (the html file is optional). `override`: the county's `{subject?,
    intro?}` (T2.7) for a template in `OVERRIDABLE`: the subject replaces the template's, the intro is the template's `{{ intro }}` line
    (empty without one); both go through `fill`."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", template):
        raise ValueError(f"bad template name {template!r}")
    override = override if template in OVERRIDABLE else {}
    context = {**context, "intro": fill((override or {}).get("intro") or "", template, context)}
    loader = FileSystemLoader(config.CONFIG_DIR / "email")
    body = Environment(loader=loader, undefined=StrictUndefined, autoescape=False).get_template(f"{template}.txt").render(**context)
    first, _, text = body.partition("\n")
    if not first.startswith("Subject:"):
        raise ValueError(f"template {template}.txt must start with a 'Subject:' line")
    html = None
    if (config.CONFIG_DIR / "email" / f"{template}.html").exists():
        html = Environment(loader=loader, undefined=StrictUndefined, autoescape=True).get_template(f"{template}.html").render(**context)
    subject = first[len("Subject:"):].strip()
    if (override or {}).get("subject"):
        subject = fill(override["subject"], template, context).strip() or subject
    return subject, text.lstrip("\n"), html


def send_email(payload, key):
    """Send one outbox email payload: {"to": ..., "template": ..., "context": {...}}."""
    subject, text, html = render(payload["template"], payload.get("context", {}), payload.get("override"))
    get_mailer().send(payload["to"], subject, text, html, key)
