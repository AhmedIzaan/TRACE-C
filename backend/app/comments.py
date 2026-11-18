"""Comments and internal notes (T6.3, I1, I11, I13): what reviewers write about an application.

A **comment** is for the applicant: it is sent when the lead releases the round (T6.5, I4). A **note** is for staff only and is never sent; the database refuses a note
that has a finding or a release date, and the applicant has no route that lists comments before release (test52 checks that nothing leaks). A comment made
**from a finding** ("make comment", I1) starts with the finding's sentence (the person's edited wording if there is one) and carries the finding's agent, fingerprint,
code reference and evidence (the boxes), so the letter can show where; one comment per finding per round. A hand-written comment or note has no finding.

Edits: a save names the `row_version` it read; if someone changed the comment meanwhile it is 409 and nothing is overwritten (I13). Every wording is kept in
`comment_revisions` (append-only) with who and when. Only the author or a lead changes or withdraws a comment, and only before it is released.

Routes (`register`): GET|POST /projects/{id}/comments, PATCH|DELETE /comments/{id}, GET /comments/{id}/revisions. Actions: `comment.read` (county staff and support),
`comment.write` (county staff who review).
"""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import activity, comment_templates, decisions, states
from . import states as _states  # noqa: F401
from .models import Comment, CommentAnswer, CommentRevision, Finding, Page, Project, User, Version, now

LEADS = ("county_admin", "review_lead")
MAX_BODY = 2000


class CommentIn(BaseModel):
    kind: Literal["comment", "note"] = "comment"
    body: str | None = Field(default=None, max_length=MAX_BODY)
    finding_id: str | None = Field(default=None, max_length=36)
    template_id: str | None = Field(default=None, max_length=36)       # start from one of the county's standard comments (T6.7)
    markup: Markup | None = None                                        # a box or pin drawn on a sheet (T6.4)


class Markup(BaseModel):
    """A spot on a sheet the reviewer marked (T6.4, I3): a box, or a pin (a box of no size). Points, origin top-left, on the page as shown."""
    page_id: str = Field(max_length=36)
    box: list[float] = Field(min_length=4, max_length=4)


class EditIn(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_BODY)
    base_version: int = Field(ge=1)


def shown(c, names):
    return {"id": c.id, "kind": c.kind, "body": c.body, "round": c.round, "finding_agent": c.finding_agent, "finding_fingerprint": c.finding_fingerprint,
            "code_ref": c.code_ref, "evidence": c.evidence or [], "author_id": c.author_id, "author_name": names.get(c.author_id), "row_version": c.row_version,
            "released_at": c.released_at, "created_at": c.created_at, "updated_at": c.updated_at, "carried_from": c.carried_from,
            "may_be_resolved": bool(c.may_be_resolved), "resolved_at": c.resolved_at}


def _names(session, rows):
    ids = {r.author_id if hasattr(r, "author_id") else r.edited_by for r in rows}
    return dict(session.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}


def _get(session, comment_id):
    c = session.get(Comment, comment_id)
    if c is None or c.deleted_at is not None:
        raise HTTPException(404, "Comment not found")
    return c


def _may_change(who, c, session=None):
    if session is not None:
        states.need_open(session.get(Project, c.project_id))
    if c.released_at is not None:
        raise HTTPException(409, "This comment was sent with its round and can no longer be changed.")
    if who.user.id != c.author_id and who.role not in LEADS:
        raise HTTPException(403, "Only the person who wrote it, or a lead, can change this.")


def create(session, who, project_id, body):
    """A new comment or note. From a finding: its wording (or the person's edit), code reference and evidence come along. Returns the row (not committed)."""
    project = session.get(Project, project_id)
    if project.state != "in_review":
        raise HTTPException(409, "Comments are written while the application is in review. This round was sent or has not started.")
    text_in = (body.body or "").strip()
    used_template = None
    newest = session.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()
    version, round_ = newest, newest.number
    finding = None
    extra = {}
    if body.finding_id:
        if body.kind != "comment":
            raise HTTPException(422, "A note is not made from a finding.")
        finding = session.get(Finding, body.finding_id)
        if finding is None or finding.project_id != project_id:
            raise HTTPException(404, "Finding not found")
        decided = decisions.latest(session, project_id).get((finding.agent, finding.fingerprint))
        if decided and decided.decision == "dismissed":
            raise HTTPException(409, "That finding was dismissed.")
        if not text_in:
            if decided and decided.decision == "edited" and decided.edited_sentence:
                text_in = decided.edited_sentence
            else:
                cr = finding.code_ref or {}
                tpl = comment_templates.for_section(session, cr.get("code"), cr.get("section"))      # the county's own wording for that code section, if it has one (I2)
                text_in, used_template = (tpl.body, tpl.id) if tpl else (finding.sentence, None)
        version = session.get(Version, finding.version_id)
        round_ = version.number
        extra = {"finding_agent": finding.agent, "finding_fingerprint": finding.fingerprint, "code_ref": finding.code_ref, "evidence": finding.evidence or []}
    if body.markup:
        if body.finding_id:
            raise HTTPException(422, "A comment is made from a finding or from a mark on a sheet, not both.")
        page = session.get(Page, body.markup.page_id)
        if page is None or page.project_id != project_id:
            raise HTTPException(404, "Page not found")
        if page.version_id != newest.id:
            raise HTTPException(409, "Mark up the version under review (the newest one).")
        x0, y0, x1, y1 = body.markup.box
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        if x1 < 0 or y1 < 0 or x0 > page.width or y0 > page.height:
            raise HTTPException(422, "That mark is outside the sheet.")
        x0, y0, x1, y1 = max(x0, 0.0), max(y0, 0.0), min(x1, page.width), min(y1, page.height)
        if x1 - x0 < 4 and y1 - y0 < 4:          # a pin: a small box round the point
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            x0, y0, x1, y1 = max(cx - 10, 0.0), max(cy - 10, 0.0), min(cx + 10, page.width), min(cy + 10, page.height)
        extra = {"evidence": [{"document_id": page.document_id, "page_id": page.id, "box": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)], "quote": "", "source": "markup", "role": "markup"}]}
    if body.template_id:
        tpl = comment_templates.active(session, body.template_id)
        used_template = tpl.id
        if not text_in:
            text_in = tpl.body
        if not extra.get("code_ref") and tpl.code and tpl.section:
            edition = ((project.code_editions or {}).get(tpl.code) or {}).get("edition")
            extra["code_ref"] = {"code": tpl.code, "edition": edition, "section": tpl.section}
    if not text_in:
        raise HTTPException(422, "Write the comment.")
    if len(text_in) > MAX_BODY:
        text_in = text_in[:MAX_BODY]
    c = Comment(project_id=project_id, version_id=version.id, round=round_, kind=body.kind, body=text_in, author_id=who.user.id, **extra)
    session.add(c)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "This finding already has a comment in this round.") from None
    session.add(CommentRevision(comment_id=c.id, row_version=1, body=text_in, edited_by=who.user.id))
    activity.record(session, who, "comment.created", project_id=project_id, version_id=version.id, target=("comment", c.id),
                    payload={"kind": c.kind, "round": round_, "from_finding": bool(finding), "length": len(text_in), "markup": bool(body.markup), **({"template_id": used_template} if used_template else {})})
    return c


def edit(session, who, c, body, base_version):
    _may_change(who, c, session)
    if base_version != c.row_version:
        raise HTTPException(409, "Someone changed this comment since you opened it. Reload it and make your change again.")
    new = body.strip()
    if not new:
        raise HTTPException(422, "Write the comment.")
    if new == c.body:
        raise HTTPException(409, "No change.")
    c.body, c.row_version, c.updated_at = new, c.row_version + 1, now()
    session.add(CommentRevision(comment_id=c.id, row_version=c.row_version, body=new, edited_by=who.user.id))
    activity.record(session, who, "comment.edited", project_id=c.project_id, version_id=c.version_id, target=("comment", c.id),
                    payload={"kind": c.kind, "row_version": c.row_version, "length": len(new)})
    session.flush()


def carry_over(session, who, project, version):
    """When a round opens on `version` (staff accepted version n+1), copy the previous round's sent, still-open comments forward as drafts of this round (T7.4, P4).
    A comment made from a finding takes its evidence from the new version's finding with the same fingerprint; if the checks no longer find it, the copy is marked
    `may_be_resolved` so the reviewer looks and closes it. A hand-written comment is copied as it is (the reviewer checks it). Once per comment. Returns how many."""
    if version.number <= 1:
        return 0
    prev = version.number - 1
    old = session.scalars(select(Comment).where(Comment.project_id == project.id, Comment.round == prev, Comment.kind == "comment", Comment.deleted_at.is_(None),
                                                Comment.resolved_at.is_(None), Comment.released_at.is_not(None))).all()
    made = 0
    for c in old:
        if session.scalar(select(Comment.id).where(Comment.carried_from == c.id, Comment.deleted_at.is_(None))):
            continue
        fields = {"evidence": c.evidence or [], "code_ref": c.code_ref, "may_be_resolved": False}
        if c.finding_agent:
            f = session.scalar(select(Finding).where(Finding.version_id == version.id, Finding.agent == c.finding_agent, Finding.fingerprint == c.finding_fingerprint))
            if f is None:
                fields["may_be_resolved"] = True
            else:
                fields["evidence"], fields["code_ref"] = f.evidence or [], f.code_ref
        nc = Comment(project_id=project.id, version_id=version.id, round=version.number, kind="comment", body=c.body, finding_agent=c.finding_agent,
                     finding_fingerprint=c.finding_fingerprint, author_id=c.author_id, carried_from=c.id, **fields)
        session.add(nc)
        session.flush()
        session.add(CommentRevision(comment_id=nc.id, row_version=1, body=nc.body, edited_by=who.user.id))
        made += 1
    if made:
        activity.record(session, who, "comment.carried", project_id=project.id, version_id=version.id, target=("version", version.id),
                        payload={"from_round": prev, "to_round": version.number, "comments": made})
    return made


def resolve(session, who, c, on):
    """A reviewer closes a carried comment (the issue is fixed) or opens it again. Closed ones are not sent."""
    states.need_open(session.get(Project, c.project_id))
    if c.released_at is not None:
        raise HTTPException(409, "This comment was sent with its round.")
    if on == (c.resolved_at is not None):
        raise HTTPException(409, "It is already " + ("closed." if on else "open."))
    c.resolved_at, c.resolved_by, c.updated_at = (now(), who.user.id, now()) if on else (None, None, now())
    activity.record(session, who, "comment.resolved" if on else "comment.reopened", project_id=c.project_id, version_id=c.version_id, target=("comment", c.id), payload={"kind": c.kind})
    session.flush()


def withdraw(session, who, c):
    _may_change(who, c, session)
    c.deleted_at, c.updated_at = now(), now()
    activity.record(session, who, "comment.withdrawn", project_id=c.project_id, version_id=c.version_id, target=("comment", c.id), payload={"kind": c.kind})
    session.flush()


def register(app, need, get_session):
    from fastapi import Depends

    @app.get("/projects/{project_id}/comments")
    def list_comments(project_id: str, kind: Literal["comment", "note"] | None = None, who=Depends(need("comment.read")), session=Depends(get_session)):
        """The application's comments and internal notes, oldest first (staff only: an applicant has no route to these)."""
        query = select(Comment).where(Comment.project_id == project_id, Comment.deleted_at.is_(None))
        if kind:
            query = query.where(Comment.kind == kind)
        rows = session.scalars(query.order_by(Comment.created_at, Comment.id)).all()
        names = _names(session, rows)
        answers = {a.comment_id: a for a in session.scalars(select(CommentAnswer).where(CommentAnswer.project_id == project_id)).all()}
        by_id = {c.id: c for c in rows}

        def answer_of(c):      # a carried comment shows the applicant's answer to the one it was copied from, through the whole chain
            seen = set()
            while c is not None and c.id not in seen:
                seen.add(c.id)
                if c.id in answers:
                    return {"body": answers[c.id].body, "at": answers[c.id].updated_at}
                c = by_id.get(c.carried_from) or (session.get(Comment, c.carried_from) if c.carried_from else None)
            return None
        return [{**shown(c, names), "answer": answer_of(c)} for c in rows]

    @app.post("/projects/{project_id}/comments", status_code=201)
    def add_comment(project_id: str, body: CommentIn, who=Depends(need("comment.write")), session=Depends(get_session)):
        c = create(session, who, project_id, body)
        session.commit()
        return shown(c, {who.user.id: who.user.name})

    @app.patch("/comments/{comment_id}")
    def edit_comment(comment_id: str, body: EditIn, who=Depends(need("comment.write")), session=Depends(get_session)):
        c = _get(session, comment_id)
        edit(session, who, c, body.body, body.base_version)
        session.commit()
        return shown(c, _names(session, [c]))

    @app.post("/comments/{comment_id}/resolve")
    def resolve_comment(comment_id: str, who=Depends(need("comment.write")), session=Depends(get_session)):
        """Close a carried comment: the issue is fixed (T7.4). It is not sent."""
        c = _get(session, comment_id)
        resolve(session, who, c, True)
        session.commit()
        return shown(c, _names(session, [c]))

    @app.post("/comments/{comment_id}/reopen")
    def reopen_comment(comment_id: str, who=Depends(need("comment.write")), session=Depends(get_session)):
        c = _get(session, comment_id)
        resolve(session, who, c, False)
        session.commit()
        return shown(c, _names(session, [c]))

    @app.delete("/comments/{comment_id}", status_code=204)
    def delete_comment(comment_id: str, who=Depends(need("comment.write")), session=Depends(get_session)):
        withdraw(session, who, _get(session, comment_id))
        session.commit()

    @app.get("/comments/{comment_id}/revisions")
    def revisions(comment_id: str, who=Depends(need("comment.read")), session=Depends(get_session)):
        """Every wording the comment has had, oldest first, with who and when."""
        c = _get(session, comment_id)
        rows = session.scalars(select(CommentRevision).where(CommentRevision.comment_id == c.id).order_by(CommentRevision.row_version)).all()
        names = _names(session, rows)
        return [{"row_version": r.row_version, "body": r.body, "edited_by": r.edited_by, "edited_by_name": names.get(r.edited_by), "at": r.created_at} for r in rows]
