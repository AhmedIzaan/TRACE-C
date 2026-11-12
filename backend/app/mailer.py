"""Email: a mailer interface, the log mailer used in dev, and Jinja2 templates in `config/email/`.

`send(to, subject, text, html, key)`: `key` is the outbox id and the idempotency key. The log mailer writes one file per
key (`MAIL_DIR/<key>.eml`, overwritten on a resend), so a send repeated after a crash is not a second email. A real
provider's mailer passes `key` as its idempotency header. Templates: `config/email/<name>.txt` (first line
`Subject: ...`, then the text) and `<name>.html` (optional); both are rendered with the same context.
"""
import logging
import os
import re
from email.message import EmailMessage

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from . import config

log = logging.getLogger("mailer")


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


def get_mailer():
    if config.MAILER == "log":
        return LogMailer()
    raise RuntimeError(f"Unknown MAILER {config.MAILER!r}: only 'log' exists until a provider is chosen")


def render(template, context):
    """(subject, text, html) from `config/email/<template>.txt` and `.html` (the html file is optional)."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", template):
        raise ValueError(f"bad template name {template!r}")
    loader = FileSystemLoader(config.CONFIG_DIR / "email")
    body = Environment(loader=loader, undefined=StrictUndefined, autoescape=False).get_template(f"{template}.txt").render(**context)
    first, _, text = body.partition("\n")
    if not first.startswith("Subject:"):
        raise ValueError(f"template {template}.txt must start with a 'Subject:' line")
    html = None
    if (config.CONFIG_DIR / "email" / f"{template}.html").exists():
        html = Environment(loader=loader, undefined=StrictUndefined, autoescape=True).get_template(f"{template}.html").render(**context)
    return first[len("Subject:"):].strip(), text.lstrip("\n"), html


def send_email(payload, key):
    """Send one outbox email payload: {"to": ..., "template": ..., "context": {...}}."""
    subject, text, html = render(payload["template"], payload.get("context", {}))
    get_mailer().send(payload["to"], subject, text, html, key)
