"""Rounds and release (T6.5, I4, P4): the applicant hears from the county once per round, when the lead releases it.

A **round** is one review of one version of an application (the round number is the version number until resubmission, T7.2, says otherwise). While it is open,
reviewers write comments (T6.3) that only staff can see. **Releasing** it (`release`, a lead or admin): every comment of the round that is still unsent and not
withdrawn is marked sent (`released_at`), a `rounds` row records who released it and how many comments went, the application moves in_review → corrections_sent,
the applicant is emailed (`application_corrections`), and `round.released` is logged. Internal notes are never sent. A round is released once. Releasing refuses (409)
while a person's step of the workflow is still open, unless the lead forces it (the open steps are then cancelled), and refuses (422) when there is nothing to send.
After release the comments are fixed (T6.3) and no new ones are written until a new round starts.

The applicant's view (`for_applicant`) is only released comments: the wording, where (the sheet or page), the quote, the code section; no author, no ids, no notes.

Routes (`register`): POST /projects/{id}/rounds/release, GET /projects/{id}/rounds. Actions: `round.release` (county admin, review lead), `comment.read`.
"""
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select

import logging

from . import activity, corrections_report, notify, states, workflow
from .models import Comment, CommentAnswer, Page, Project, Round, Sheet, StepRun, SubmittedFile, Version, WorkflowRun, now


log = logging.getLogger("rounds")


class ReleaseIn(BaseModel):
    force: bool = False


def open_steps(session, project_id):
    """Titles of the person's steps still open in the application's running workflow (waiting, or not started)."""
    run = workflow.latest(session, project_id)
    if run is None or run.status != "running":
        return []
    return [s.title for s in run.steps if s.kind == "human" and s.status in ("waiting", "pending")]


def release(session, who, project, force=False):
    """Release the application's current round. Returns the Round row (not committed)."""
    if project.state != "in_review":
        raise HTTPException(409, "Only an application in review has a round to release.")
    version = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc())).first()
    number = version.number
    if session.scalar(select(Round.id).where(Round.project_id == project.id, Round.number == number)):
        raise HTTPException(409, "This round was already released.")
    open_ = open_steps(session, project.id)
    if open_ and not force:
        raise HTTPException(409, {"message": "A reviewer has not finished. Release anyway, or wait.", "open": open_})
    unsent = session.scalars(select(Comment).where(Comment.project_id == project.id, Comment.round == number, Comment.kind == "comment",
                                                   Comment.released_at.is_(None), Comment.deleted_at.is_(None), Comment.resolved_at.is_(None)).with_for_update()).all()
    if not unsent:
        raise HTTPException(422, "There are no comments to send. Write one, or approve the application instead.")
    stamp = now()
    for c in unsent:
        c.released_at = stamp
    row = Round(project_id=project.id, version_id=version.id, number=number, released_by=who.user.id, released_at=stamp, comment_count=len(unsent))
    session.add(row)
    session.flush()
    if open_:
        run = workflow.latest(session, project.id)
        workflow.cancel(session, who, run)
    try:
        corrections_report.ensure(session, project, row)       # the report is built now and kept; a failure here must not stop the release (it is built on first request instead)
    except Exception:
        log.exception("corrections report for %s round %s was not built", project.id, number)
    states.move(session, who, project, "corrections_sent", round=number, comments=len(unsent))
    notify.applicant(session, project, "application_corrections", count=len(unsent))
    activity.record(session, who, "round.released", project_id=project.id, version_id=version.id, target=("round", row.id),
                    payload={"round": number, "comments": len(unsent), "forced": bool(open_)})
    return row


def _where(session, evidence):
    """"S-2, page 31" or "set.pdf, page 31" for the first piece of evidence that has a page."""
    for e in evidence or []:
        page = session.get(Page, e.get("page_id")) if e.get("page_id") else None
        if page is None:
            continue
        sheet = session.scalar(select(Sheet.number).where(Sheet.page_id == page.id))
        name = sheet or session.scalar(select(SubmittedFile.name).where(SubmittedFile.id == page.file_id))
        return f"{name}, page {page.number}" if name else f"page {page.number}"
    return None


def for_applicant(session, project):
    """The comments the applicant may read: released ones only, newest round last. No author, no ids, no internal notes."""
    rows = session.scalars(select(Comment).where(Comment.project_id == project.id, Comment.kind == "comment", Comment.released_at.is_not(None),
                                                 Comment.deleted_at.is_(None)).order_by(Comment.round, Comment.created_at, Comment.id)).all()
    answers = {a.comment_id: a for a in session.scalars(select(CommentAnswer).where(CommentAnswer.project_id == project.id)).all()}
    return [{"id": c.id, "round": c.round, "body": c.body, "answer": answers[c.id].body if c.id in answers else None, "where": _where(session, c.evidence),
             "quote": next((e.get("quote") for e in c.evidence or [] if e.get("quote")), None),
             "code": " ".join(filter(None, [(c.code_ref or {}).get(k) for k in ("code", "edition", "section")])) or None,
             "sent_at": c.released_at} for c in rows]


def register(app, need, get_session):
    from fastapi import Depends

    @app.post("/projects/{project_id}/rounds/release", status_code=201)
    def release_round(project_id: str, body: ReleaseIn, who=Depends(need("round.release")), session=Depends(get_session)):
        """Release the round: send the comments to the applicant. Only a lead or admin."""
        project = session.get(Project, project_id)
        row = release(session, who, project, body.force)
        session.commit()
        return {"round": row.number, "comments": row.comment_count, "released_at": row.released_at}

    @app.get("/projects/{project_id}/rounds")
    def list_rounds(project_id: str, who=Depends(need("comment.read")), session=Depends(get_session)):
        rows = session.scalars(select(Round).where(Round.project_id == project_id).order_by(Round.number)).all()
        return [{"round": r.number, "comments": r.comment_count, "released_at": r.released_at, "released_by": r.released_by} for r in rows]

    @app.get("/projects/{project_id}/rounds/open")
    def open_round(project_id: str, who=Depends(need("comment.read")), session=Depends(get_session)):
        """What releasing now would do: how many comments are ready and which people's steps are still open."""
        project = session.get(Project, project_id)
        version = session.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()
        ready = session.scalars(select(Comment.id).where(Comment.project_id == project_id, Comment.round == version.number, Comment.kind == "comment",
                                                          Comment.released_at.is_(None), Comment.deleted_at.is_(None), Comment.resolved_at.is_(None))).all()
        released = bool(session.scalar(select(Round.id).where(Round.project_id == project_id, Round.number == version.number)))
        return {"round": version.number, "ready": len(ready), "open_steps": open_steps(session, project_id), "released": released, "can_release": project.state == "in_review" and not released}
