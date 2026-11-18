"""Emails to the applicant about their application (T4.3, J2): received, returned at intake, accepted into review.

    notify.applicant(session, project, "application_returned", message="...")

Written to the outbox in the caller's transaction (so a rolled-back change sends nothing) and sent by the outbox worker. The
address is the account that owns the application; for one staff made for someone with no account yet (T3.8) it is the applicant
email staff typed. With neither there is nobody to write to and nothing is queued. A county may reword the subject and add an
intro line (`mailer.OVERRIDABLE`); the body is ours.
"""
from . import config, outbox
from .models import Jurisdiction, PermitType, User


def applicant(session, project, template, **extra):
    """Queue `template` for the application's applicant. Returns True when an email was queued."""
    owner = session.get(User, project.owner_user_id) if project.owner_user_id else None
    to = owner.email if owner else project.applicant_email
    if not to:
        return False
    county = session.get(Jurisdiction, project.jurisdiction_id)
    permit = session.get(PermitType, project.permit_type_id) if project.permit_type_id else None
    name = (owner.name if owner else project.applicant_name) or "there"
    outbox.add(session, "email", {"to": to, "template": template, "context": {
        "name": name, "county": county.name, "record_number": project.record_number or "", "permit_type": permit.name if permit else project.name,
        "link": f"{config.APP_URL}/{county.slug}/applications/{project.id}", **extra}})
    return True
