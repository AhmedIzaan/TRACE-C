"""Where an application is (T3.6, P3). One table of allowed moves; every move is checked here and logged.

draft → submitted → processing (extraction, D: a fixed stage before review) → intake (staff check the set) → in_review → …
Later tickets wire the rest (corrections, resubmission, decisions). `in_review` is also where applications made by staff
before T3.6 sit.

`move(session, who, project, to)` raises 409 for a move the table does not allow, and records `application.state_changed`
{from, to} (`who` None for the system, e.g. the worker).
"""
from fastapi import HTTPException

from . import activity

STATES = ("draft", "submitted", "processing", "intake", "in_review", "corrections_sent", "resubmitted", "approved",
          "returned", "withdrawn", "expired")

MOVES = {
    "draft": {"submitted"},
    "submitted": {"processing"},
    "processing": {"intake"},
    "intake": {"in_review", "returned", "withdrawn"},
    "in_review": {"corrections_sent", "approved", "withdrawn"},
    "corrections_sent": {"resubmitted", "expired", "withdrawn"},
    "resubmitted": {"processing"},
    "returned": {"resubmitted", "withdrawn"},
    "approved": set(),
    "withdrawn": set(),
    "expired": set(),
}


def locked(project):
    """An approved (or withdrawn or expired) application is a closed record: the review screens refuse changes to it."""
    return project.state in DONE


def need_open(project):
    from fastapi import HTTPException
    if locked(project):
        raise HTTPException(409, "This application is closed: its record is locked.")


def can_move(frm, to):
    return to in MOVES.get(frm, set())


def move(session, who, project, to, **payload):
    frm = project.state
    if not can_move(frm, to):
        raise HTTPException(409, f"An application that is '{frm}' cannot become '{to}'.")
    project.state = to
    activity.record(session, who, "application.state_changed", project_id=project.id, target=("project", project.id),
                    payload={"from": frm, "to": to, **payload})


APPLICANT_TURN = {"draft", "returned", "corrections_sent"}
DONE = {"approved", "withdrawn", "expired"}


def turn(state):
    """Whose move it is, for the lists: the applicant, the county, or nobody (closed)."""
    return "applicant" if state in APPLICANT_TURN else "none" if state in DONE else "county"
