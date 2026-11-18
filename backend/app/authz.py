"""Authorization (T1.3): who may do what. One table, one function.

`PERMISSIONS` maps a role to the actions it may do; `can(who, action, project)` adds the two limits that depend on the
resource: an outside reviewer reaches only the applications named in its membership, an applicant only its own
projects. Endpoints get the check from `main.need(action)`; no role is tested anywhere else.

Roles come from the user's membership in the request's jurisdiction. `support` is not a membership either: a platform root
(`users.is_platform_root`) with an active support grant of the county (`support_grants`, T1.4) is `support` there: read only,
every request logged in the county's activity (`main.access`). `applicant` is not a membership: it is a user with no
membership who owns a project there (`projects.owner_user_id`). The portal (step 3) will let applicants create projects.

Actions are `<thing>.<verb>`.
"""
from dataclasses import dataclass, field

from sqlalchemy import false

from .models import Project, User

STAFF = ("county_admin", "review_lead", "reviewer")

# What a reviewer does: the whole review. Review lead and county admin do the same today, except `member.manage` (the county
# admin's: invitations and members, T1.6) and `config.manage` (permit types and their configuration, T2.1; staff and support read it, `config.read`); every role but applicants may read the code library (`code.read`, T2.6: global reference data); `settings.manage` (the county's settings: adopted codes, numbering, due days, branding, email wording, T2.7) is the county admin's, staff and support read it (`settings.read`; every role sees the display name and logo through `access.read`); they differ more (assigning, sign-off) when the workflow tickets arrive.
# `access.read`: every role may read its own role and actions in the county (the frontend shows only what the user may do).
_REVIEWER = {
    "access.read", "slots.read", "project.create", "project.list", "project.read", "project.update",
    "version.read", "version.create", "file.upload", "file.delete", "extract.run",
    "extraction.read", "job.read", "finding.read",
    "correction.read", "correction.create", "correction.withdraw", "activity.read",
    "config.read", "code.read", "settings.read", "intake.decide", "workflow.read", "workflow.run", "task.read", "task.claim", "finding.decide", "comment.read", "comment.write", "application.code_edition", "template.read",
}

PERMISSIONS: dict[str, set[str]] = {
    "county_admin": _REVIEWER | {"member.manage", "support.manage", "config.manage", "settings.manage", "task.assign", "queue.manage", "round.release", "application.approve", "template.manage", "report.read", "export.read", "usage.read"},
    "review_lead": _REVIEWER | {"task.assign", "queue.manage", "round.release", "application.approve", "template.manage", "report.read", "export.read"},
    "reviewer": set(_REVIEWER),
    # Read-only, on the applications they were given; findings only in their disciplines.
    "outside_reviewer": {"access.read", "slots.read", "project.list", "project.read", "version.read", "extraction.read", "job.read",
                         "finding.read", "correction.read", "code.read"},
    # Platform staff under a county's support grant (C11): the county's data, read only. No writes, no member.manage, no
    # support.manage (it cannot extend or create its own grant).
    "support": {"access.read", "slots.read", "project.list", "project.read", "version.read", "extraction.read", "job.read", "finding.read",
                "correction.read", "activity.read", "config.read", "code.read", "settings.read", "workflow.read", "comment.read"},
    # Their own application: the form, files and new versions. Not the extracted map, findings or corrections (the county
    # decides later what an applicant sees of the review), and not extraction (it costs money and freezes the version).
    "applicant": {"access.read", "slots.read", "project.list", "project.read", "project.update", "version.read", "version.create",
                  "file.upload", "file.delete", "job.read"},
}
ACTIONS = sorted(set().union(*PERMISSIONS.values()))


@dataclass(frozen=True)
class Access:
    """The logged-in user in the request's jurisdiction."""
    user: User
    jurisdiction_id: str
    role: str
    limits: dict = field(default_factory=dict)


def can(who: Access, action: str, project: Project | None = None) -> bool:
    """May `who` do `action`? Pass the project the action is about, when there is one."""
    if action not in PERMISSIONS.get(who.role, ()):
        return False
    if project is None:
        return True
    if project.state == "draft" and who.role != "applicant":
        return False            # a draft is the applicant's until it is submitted: county staff, support and agents do not see it (T3.3)
    if who.role == "outside_reviewer":
        return project.id in (who.limits.get("applications") or [])
    if who.role == "applicant":
        return project.owner_user_id == who.user.id
    return True


def project_filter(who: Access):
    """A criterion on `Project` for the projects `who` may see. Applicants' drafts are never in staff lists (T3.3)."""
    if who.role == "outside_reviewer":
        return Project.id.in_(who.limits.get("applications") or []) & (Project.state != "draft")
    if who.role == "applicant":
        return Project.owner_user_id == who.user.id
    if who.role in STAFF or who.role == "support":
        return Project.state != "draft"
    return false()


def finding_disciplines(who: Access):
    """The disciplines of findings `who` may see, or None for all. An outside reviewer sees only the ones it was given."""
    if who.role == "outside_reviewer":
        return set(who.limits.get("disciplines") or [])
    return None
