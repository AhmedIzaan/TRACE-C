"""The applicant's drafts (T3.3): an application being filled in on the portal, before it is submitted (T3.6).

A draft is a `projects` row with `state = "draft"`, owned by the applicant (`owner_user_id`), pinned to the permit type's current
published configuration when it was started (F8). County staff, support and agents never see a draft (`authz.can`, `project_filter`,
`main.extract`). Routes need a login but no county role: an applicant has none until it owns an application in that county.

- `POST /portal/{county}/applications` `{permit_type}`: start a draft (version 1 is created for its files, T3.4). At most
  `DRAFTS_PER_DAY` a day per user.
- `GET /portal/applications`: the caller's applications in every county, newest change first.
- `GET /portal/{county}/applications/{id}`: one, with its form, its answers, the problems with them, its document slots and the files
  of its newest version (uploads: `POST /projects/{id}/uploads` and `/files/{id}/complete`, T3.4; an applicant may use them on its own).
- `PATCH /portal/{county}/applications/{id}` `{answers?, step?}`: autosave. `answers` is merged into the saved ones (a `null` value
  removes the field); the result is saved even when it has problems, which come back as `errors` ([{path, message}],
  `formschema.validate` on the pinned form, the same rules as the browser). Drafts only (409 otherwise).
- `DELETE /portal/{county}/applications/{id}`: drafts only.
- `POST /portal/{county}/applications/{id}/submit` `{certify, name}` (T3.6): the applicant certifies (D10: the statement, typed name,
  time and IP are stored), and the draft gets its record number (D8, the county's format), is frozen as version 1 and moves
  draft → submitted → processing (`app.states`); extraction is queued and the worker moves it to intake when done. Refused while
  answers have problems or required documents are missing (422 with `errors` and `missing`), while a file is still uploading or
  being checked (409), or while a file cannot be used (409: remove it). A file with notes does not stop it; staff see the notes.
Someone else's application, or one in another county, is the same 404 as one that does not exist.

Activity: `application.draft_created`, `application.draft_deleted`, `application.submitted` (record number, and a hash of the
answers, which can no longer change) and `application.state_changed`. Autosaves write none (one row per keystroke pause would bury
the log); the answers are logged when the application is submitted (T3.6).
"""
import hashlib
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from . import activity, approval, auth, authz, code_editions, corrections_report, county_settings, formschema, jobs, notify, permit_config, progress, rounds, slots, states, storage, versioning
from .db import Session, jurisdiction_id_for, use_jurisdiction
from .models import Activity, Approval, Comment, CommentAnswer, ConfigVersion, Job, Jurisdiction, PermitType, Project, SubmittedFile, Version, now
from .schemas import FileOut
from .portal import SLUG

log = logging.getLogger("applications")

router = APIRouter(tags=["applications"])

DRAFTS_PER_DAY = 20
MAX_ANSWERS = 64_000                       # characters of JSON
# Answers copied to the application's own columns, so staff lists show them (strings only).
COPIED = ("name", "address", "parcel", "scope")


class StartIn(BaseModel):
    permit_type: str = Field(min_length=1, max_length=100)


# What the applicant certifies (D10). Stored word for word with each submission, so a later change of wording does not alter old ones.
STATEMENT = ("I certify that the information in this application and its documents is true and complete to the best of my knowledge, "
             "and that I am the owner or am authorised by the owner to apply.")


class SubmitIn(BaseModel):
    certify: bool
    name: str = Field(min_length=1, max_length=200)


class SaveIn(BaseModel):
    answers: dict | None = None
    step: int | None = Field(default=None, ge=0, le=100)


def _user(request: Request, session=Depends(auth.db)):
    user, row = auth.session_user(session, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Not logged in")
    auth.need_mfa(auth.mfa_status(session, user, row))
    if user.is_platform_root:
        raise HTTPException(403, "A platform account cannot apply for permits.")
    return user


def _county(slug):
    county_id = jurisdiction_id_for(slug) if SLUG.fullmatch(slug or "") else None
    if county_id is None:
        raise HTTPException(404, "Not found")
    return county_id


def _who(user, county_id):
    return authz.Access(user=user, jurisdiction_id=county_id, role="applicant")


def _limit(user):
    key = f"draft_rate:{user.id}"
    try:
        pipe = auth.redis().pipeline()
        pipe.incr(key)
        pipe.expire(key, 86400, nx=True)
        count, _ = pipe.execute()
    except Exception:
        log.exception("draft limiter unavailable")
        return
    if count > DRAFTS_PER_DAY:
        raise HTTPException(429, "You have started many applications today. Try again tomorrow.")


def _mine(user):
    """Applications staff made for this email that are still nobody's (T3.8). Only a verified email can claim."""
    return (Project.owner_user_id.is_(None) & (func.lower(Project.applicant_email) == user.email.lower())) if user.email_verified_at else False


def claim(session, user, county_id):
    """Applications staff made for the user's verified email become theirs (T3.8, A9); each one is logged. Returns how many."""
    if not user.email_verified_at:
        return 0
    rows = session.scalars(select(Project).where(_mine(user)).with_for_update()).all()
    for project in rows:
        project.owner_user_id = user.id
        activity.record(session, _who(user, county_id), "application.claimed", project_id=project.id, target=("project", project.id),
                        payload={"email": activity.clip(user.email)})
    if rows:
        session.commit()
    return len(rows)


def _own(session, user, project_id):
    project = session.get(Project, project_id)
    if project is not None and project.owner_user_id is None:
        claim(session, user, project.jurisdiction_id)
        session.refresh(project)
    if project is None or project.owner_user_id != user.id:
        raise HTTPException(404, "Not found")
    return project


def _out(session, project):
    content = slots.content_of(session, project)
    pt = session.get(PermitType, project.permit_type_id) if project.permit_type_id else None
    version = session.get(ConfigVersion, project.config_version_id) if project.config_version_id else None
    county = session.get(Jurisdiction, project.jurisdiction_id)
    answers = project.answers or {}
    newest = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc())).first()
    files = session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == newest.id).order_by(SubmittedFile.uploaded_at)).all() if newest else []
    versions = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc())).all()
    by_version = {}
    for f in session.scalars(select(SubmittedFile).where(SubmittedFile.project_id == project.id).order_by(SubmittedFile.uploaded_at)).all():
        by_version.setdefault(f.version_id, []).append(FileOut.model_validate(f).model_dump(mode="json"))
    return {"id": project.id, "state": project.state, "name": project.name,
            "county": {"slug": county.slug, "name": county.name},
            "permit_type": {"key": pt.key, "name": pt.name} if pt else None, "config_version": version.number if version else None,
            "record_number": project.record_number, "draft_step": project.draft_step,
            "form": content["form"], "answers": answers,
            "errors": formschema.validate(content["form"], answers) if project.config_version_id else [],
            "slots": slots.slots_for(session, project),
            "files": [FileOut.model_validate(f).model_dump(mode="json") for f in files],
            "versions": [{"number": v.number, "status": v.status, "created_at": v.created_at, "frozen_at": v.frozen_at,
                          "files": by_version.get(v.id, [])} for v in versions],
            "turn": states.turn(project.state), "return_message": _return_message(session, project),
            "statement": STATEMENT, "submitted_at": project.submitted_at,
            "created_at": project.created_at, "updated_at": project.updated_at}


def _return_message(session, project):
    """What the county wrote when it returned the application, while it is returned (T4.2): the latest such move in the activity log."""
    if project.state != "returned":
        return None
    row = session.scalars(select(Activity).where(Activity.project_id == project.id, Activity.event == "application.state_changed",
                                                 Activity.payload["to"].astext == "returned").order_by(Activity.created_at.desc()).limit(1)).first()
    return (row.payload or {}).get("message") if row else None


def _summary(project, pt_name, county):
    return {"id": project.id, "state": project.state, "turn": states.turn(project.state), "name": project.name, "permit_type": pt_name,
            "county": {"slug": county.slug, "name": county.name}, "record_number": project.record_number,
            "created_at": project.created_at, "updated_at": project.updated_at}


@router.post("/portal/{county}/applications", status_code=201)
def start(county: str, body: StartIn, user=Depends(_user)):
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        pinned = permit_config.pin(session, body.permit_type)
        if pinned is None:
            raise HTTPException(404, "This permit type was not found.")
        _limit(user)
        pt, version = pinned
        name = session.get(Jurisdiction, county_id).name
        project = Project(name=pt.name, jurisdiction=name, permit_type=pt.key, permit_type_id=pt.id, config_version_id=version.id,
                          owner_user_id=user.id, state="draft", answers={}, draft_step=0)
        session.add(project)
        session.flush()
        session.add(Version(project_id=project.id, number=1))
        activity.record(session, _who(user, county_id), "application.draft_created", project_id=project.id, target=("project", project.id),
                        payload={"permit_type": pt.key, "config_version": version.number})
        session.commit()
        session.refresh(project)
        return _out(session, project)


@router.get("/portal/applications")
def mine(user=Depends(_user), session=Depends(auth.db)):
    """The caller's applications in every county, newest change first. Counties are row-level secured, so this looks county by county."""
    out = []
    for county in session.execute(text("SELECT id FROM jurisdictions")).all():
        with use_jurisdiction(county.id), Session() as s:
            claim(s, user, county.id)
            rows = s.execute(select(Project, PermitType.name).outerjoin(PermitType, PermitType.id == Project.permit_type_id)
                             .where(Project.owner_user_id == user.id)).all()
            if rows:
                found = s.get(Jurisdiction, county.id)
                out += [_summary(p, name or p.permit_type, found) for p, name in rows]
    return sorted(out, key=lambda a: a["updated_at"] or a["created_at"], reverse=True)


@router.get("/portal/{county}/applications/{project_id}")
def read(county: str, project_id: str, user=Depends(_user)):
    with use_jurisdiction(_county(county)), Session() as session:
        return _out(session, _own(session, user, project_id))


# What an applicant may see of the activity log: their own application's steps, in words the screen turns into sentences.
SEE = ("application.draft_created", "application.claimed", "application.resubmitted", "application.submitted", "application.state_changed", "file.uploaded", "file.deleted")


@router.get("/portal/{county}/applications/{project_id}/activity")
def history(county: str, project_id: str, user=Depends(_user)):
    """The application's steps, oldest first. Only the applicant's own: nobody's name but their own, no IP, no hashes."""
    with use_jurisdiction(_county(county)), Session() as session:
        project = _own(session, user, project_id)
        rows = session.scalars(select(Activity).where(Activity.project_id == project.id, Activity.event.in_(SEE))
                               .order_by(Activity.created_at)).all()
        out = []
        for a in rows:
            p = a.payload or {}
            if a.event == "application.state_changed" and p.get("to") in ("submitted", "processing"):
                continue          # "application.submitted" already says it
            out.append({"id": a.id, "event": a.event, "at": a.created_at, "by": "you" if a.actor_user_id == user.id else "county",
                        "detail": {k: p[k] for k in ("to", "from", "record_number", "version", "name", "slot", "message") if k in p}})
        return out


@router.get("/portal/{county}/applications/{project_id}/progress")
def live(county: str, project_id: str, user=Depends(_user)):
    """Where the application is while the system works on it, as server-sent events (T4.1). Ends when a person has the move."""
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        _own(session, user, project_id)
    return StreamingResponse(progress.stream(county_id, project_id, progress.applicant), media_type="text/event-stream", headers=progress.HEADERS)


@router.get("/portal/{county}/applications/{project_id}/rounds/{number}/report")
def report_for_me(county: str, project_id: str, number: int, user=Depends(_user)):
    """The corrections report (PDF) of a released round of the applicant's application (T7.1). 404 for a round that was not released."""
    with use_jurisdiction(_county(county)), Session() as session:
        return corrections_report.response(session, _own(session, user, project_id), number)


@router.get("/portal/{county}/applications/{project_id}/approval")
def approval_for_me(county: str, project_id: str, user=Depends(_user)):
    """The approval of the applicant's application (who approved, when, the stamped files), or null (T7.5)."""
    with use_jurisdiction(_county(county)), Session() as session:
        project = _own(session, user, project_id)
        row = session.scalar(select(Approval).where(Approval.project_id == project.id))
        return approval.shown(row) if row else None


@router.get("/portal/{county}/applications/{project_id}/approval/files/{n}")
def approval_file_for_me(county: str, project_id: str, n: int, user=Depends(_user)):
    """A stamped PDF of the approved set (T7.5). Only the owner, and only once approved."""
    with use_jurisdiction(_county(county)), Session() as session:
        project = _own(session, user, project_id)
        return approval.download(session, project.id, n)


@router.get("/portal/{county}/applications/{project_id}/comments")
def comments_for_me(county: str, project_id: str, user=Depends(_user)):
    """What the county has told the applicant: the comments of released rounds, with where and the code section. Nothing before release; never internal notes (T6.5)."""
    with use_jurisdiction(_county(county)), Session() as session:
        return rounds.for_applicant(session, _own(session, user, project_id))


RESPONDING = ("corrections_sent", "returned")      # the applicant's turn after the county's comments or a return at intake


class AnswerIn(BaseModel):
    body: str = Field(max_length=2000)


@router.post("/portal/{county}/applications/{project_id}/corrections/start")
def start_corrections(county: str, project_id: str, user=Depends(_user)):
    """The applicant begins their corrections (T7.2): a new open version with copies of the last one's files, to change. Once; asking again returns it."""
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        project = _own(session, user, project_id)
        if project.state not in RESPONDING:
            raise HTTPException(409, "There is nothing to correct on this application now.")
        newest = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc())).first()
        if newest.status == "frozen":
            versioning.next_version(session, _who(user, county_id), project.id)
            session.commit()
        return _out(session, project)


@router.put("/portal/{county}/applications/{project_id}/comments/{comment_id}/answer")
def answer_comment(county: str, project_id: str, comment_id: str, body: AnswerIn, user=Depends(_user)):
    """The applicant's answer to one released comment (optional; empty removes it). Allowed while it is their turn, until they resubmit."""
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        project = _own(session, user, project_id)
        if project.state not in RESPONDING:
            raise HTTPException(409, "You can answer the county's comments while the application is waiting for you.")
        c = session.get(Comment, comment_id)
        if c is None or c.project_id != project.id or c.kind != "comment" or c.released_at is None or c.deleted_at is not None:
            raise HTTPException(404, "Not found")
        text_in = body.body.strip()
        row = session.scalar(select(CommentAnswer).where(CommentAnswer.comment_id == c.id))
        if not text_in:
            if row is not None:
                session.delete(row)
                activity.record(session, _who(user, county_id), "comment.answer_removed", project_id=project.id, target=("comment", c.id), payload={})
            session.commit()
            return {"body": None}
        if row is None:
            session.add(CommentAnswer(project_id=project.id, comment_id=c.id, body=text_in, author_id=user.id))
        else:
            row.body, row.updated_at = text_in, now()
        activity.record(session, _who(user, county_id), "comment.answered", project_id=project.id, target=("comment", c.id), payload={"length": len(text_in)})
        session.commit()
        return {"body": text_in}


@router.post("/portal/{county}/applications/{project_id}/resubmit")
def resubmit(county: str, project_id: str, body: SubmitIn, request: Request, user=Depends(_user)):
    """The applicant sends their corrected set (T7.2): certified again, version n+1 frozen, extraction queued, the state moves to processing. Needs a changed
    file or an answer, and the same checks as the first submit."""
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        project = session.scalar(select(Project).where(Project.id == project_id).with_for_update())
        if project is None or project.owner_user_id != user.id:
            raise HTTPException(404, "Not found")
        if project.state not in RESPONDING:
            raise HTTPException(409, "There is nothing to resubmit on this application now.")
        name = body.name.strip()
        if not body.certify or not name:
            raise HTTPException(422, "Tick the certification and type your full name.")
        versions = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc()).limit(2)).all()
        version, previous = versions[0], (versions[1] if len(versions) > 1 else None)
        if version.status != "open" or previous is None:
            raise HTTPException(409, "Start your corrections first.")
        files = session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version.id)).all()
        before = {(f.slot, f.sha256) for f in session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == previous.id)).all()}
        changed = {(f.slot, f.sha256) for f in files if f.status in ("ok", "warnings", "checking", "uploading")} != before
        answered = session.scalar(select(func.count()).select_from(CommentAnswer).join(Comment, Comment.id == CommentAnswer.comment_id)
                                  .where(CommentAnswer.project_id == project.id, Comment.round == previous.number)) or 0
        if not changed and not answered:
            raise HTTPException(422, "Change a file or answer a comment before you send the corrections.")
        _check_ready(session, project, files)
        who = _who(user, county_id)
        project.submitted_at = now()
        project.certification = {"statement": STATEMENT, "name": name[:200], "user_id": user.id, "email": user.email, "at": project.submitted_at.isoformat(),
                                 "ip": auth.client_ip(request), "version": version.number}
        project.submission_type, project.cycle = "resubmittal", version.number
        states.move(session, who, project, "resubmitted", version=version.number)
        activity.record(session, who, "application.resubmitted", project_id=project.id, version_id=version.id, target=("project", project.id),
                        payload={"record_number": project.record_number, "version": version.number, "files_changed": changed, "answers": answered,
                                 "certified_by": activity.clip(name)})
        version.status, version.frozen_at = "frozen", now()
        job = Job(project_id=project.id, version_id=version.id, kind="extraction", steps=[])
        session.add(job)
        session.flush()
        states.move(session, None, project, "processing", job=job.id)
        notify.applicant(session, project, "application_submitted")
        session.commit()
        jobs.enqueue(job)
        session.refresh(project)
        return _out(session, project)


@router.patch("/portal/{county}/applications/{project_id}")
def save(county: str, project_id: str, body: SaveIn, user=Depends(_user)):
    with use_jurisdiction(_county(county)), Session() as session:
        project = _own(session, user, project_id)
        if project.state != "draft":
            raise HTTPException(409, "This application has been submitted and can no longer be edited here.")
        if body.answers is not None:
            merged = {**(project.answers or {}), **body.answers}
            merged = {k: v for k, v in merged.items() if v is not None}
            if len(json.dumps(merged, default=str)) > MAX_ANSWERS:
                raise HTTPException(413, "The answers are too long.")
            project.answers = merged
            for field in COPIED:
                value = merged.get(field)
                if isinstance(value, str) and value.strip():
                    setattr(project, field, value.strip()[:300])
        if body.step is not None:
            project.draft_step = body.step
        session.commit()
        session.refresh(project)
        return _out(session, project)


def _drop_object(session, file):
    """Delete a file's stored bytes and previews unless another file (any county) has the same content (as `main.delete_file`)."""
    if not file.object_key:
        return
    if file.object_key.startswith("incoming/"):
        storage.delete(file.object_key)
    elif not session.scalar(select(func.file_hash_in_use(file.sha256, file.id))):
        storage.delete(file.object_key)
        storage.delete_prefix(f"previews/{file.sha256}/")


@router.delete("/portal/{county}/applications/{project_id}", status_code=204)
def delete(county: str, project_id: str, user=Depends(_user)):
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        project = _own(session, user, project_id)
        if project.state != "draft":
            raise HTTPException(409, "Only a draft can be deleted.")
        activity.record(session, _who(user, county_id), "application.draft_deleted", project_id=project.id, target=("project", project.id),
                        payload={"permit_type": project.permit_type})
        for file in session.scalars(select(SubmittedFile).where(SubmittedFile.project_id == project.id)).all():
            _drop_object(session, file)
            session.delete(file)
        for version in session.scalars(select(Version).where(Version.project_id == project.id)).all():
            session.delete(version)
        session.delete(project)
        session.commit()


class WithdrawIn(BaseModel):
    reason: str = Field(default="", max_length=500)


@router.post("/portal/{county}/applications/{project_id}/withdraw", response_model=None)
def withdraw(county: str, project_id: str, body: WithdrawIn, user=Depends(_user)):
    """The applicant takes the application back. It becomes a closed record (withdrawn); a review under way is stopped. Allowed while it waits at
    intake, is in review, has had comments sent, or was returned. Not while the system is still reading it, and not once it is approved."""
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        project = _own(session, user, project_id)
        if not states.can_move(project.state, "withdrawn"):
            raise HTTPException(409, "This application cannot be withdrawn now." if project.state != "draft" else "A draft can be deleted instead.")
        from . import workflow
        from .models import WorkflowRun
        for run in session.scalars(select(WorkflowRun).where(WorkflowRun.project_id == project.id, WorkflowRun.status == "running")).all():
            workflow.cancel(session, _who(user, county_id), run)
        states.move(session, _who(user, county_id), project, "withdrawn", reason=activity.clip(body.reason.strip()) if body.reason.strip() else None)
        session.commit()
        return {"state": project.state}


def _check_ready(session, project, files):
    """The same checks before every submit and resubmit: the answers are valid, every required document has a usable file, nothing is still uploading or
    being checked, nothing is blocked. Raises 422 or 409 with the reason."""
    content = slots.content_of(session, project)
    errors = formschema.validate(content["form"], project.answers or {})
    missing = [s["key"] for s in slots.slots_for(session, project)
               if s["required"] and not any(f.slot == s["key"] and f.status in ("ok", "warnings") for f in files)]
    if errors or missing:
        raise HTTPException(422, {"message": "Some answers or required documents are missing.", "errors": errors, "missing": missing})
    if any(f.status in ("uploading", "checking") for f in files):
        raise HTTPException(409, "A document is still uploading or being checked. Wait until each one shows its state.")
    if any(f.status == "blocked" for f in files):
        raise HTTPException(409, "A document cannot be used. Remove it or replace it, then submit.")


@router.post("/portal/{county}/applications/{project_id}/submit")
def submit(county: str, project_id: str, body: SubmitIn, request: Request, user=Depends(_user)):
    county_id = _county(county)
    with use_jurisdiction(county_id), Session() as session:
        project = session.scalar(select(Project).where(Project.id == project_id).with_for_update())     # one submit at a time
        if project is None or project.owner_user_id != user.id:
            raise HTTPException(404, "Not found")
        if project.state != "draft":
            raise HTTPException(409, "This application has already been submitted.")
        name = body.name.strip()
        if not body.certify or not name:
            raise HTTPException(422, "Tick the certification and type your full name.")
        version = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc())).first()
        files = session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version.id)).all()
        _check_ready(session, project, files)
        who = _who(user, county_id)
        if not project.record_number:
            project.record_number = county_settings.next_record_number(session, county_id, session.get(PermitType, project.permit_type_id))
        project.submitted_at = now()
        code_editions.fix(session, project, project.submitted_at)         # the editions the county had adopted on the submission date (T8.1)
        project.certification = {"statement": STATEMENT, "name": name[:200], "user_id": user.id, "email": user.email,
                                  "at": project.submitted_at.isoformat(), "ip": auth.client_ip(request)}
        states.move(session, who, project, "submitted")
        activity.record(session, who, "application.submitted", project_id=project.id, version_id=version.id, target=("project", project.id),
                        payload={"record_number": project.record_number, "version": version.number, "answers_sha256": hashlib.sha256(json.dumps(project.answers or {}, sort_keys=True, default=str).encode()).hexdigest(),
                                 "files": len(files), "certified_by": activity.clip(name)})
        version.status, version.frozen_at = "frozen", now()
        job = Job(project_id=project.id, version_id=version.id, kind="extraction", steps=[])
        session.add(job)
        session.flush()
        states.move(session, None, project, "processing", job=job.id)
        notify.applicant(session, project, "application_submitted")
        session.commit()
        jobs.enqueue(job)
        session.refresh(project)
        return _out(session, project)
