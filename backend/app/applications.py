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
Someone else's application, or one in another county, is the same 404 as one that does not exist.

Activity: `application.draft_created` and `application.draft_deleted`. Autosaves write none (one row per keystroke pause would bury
the log); the answers are logged when the application is submitted (T3.6).
"""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from . import activity, auth, authz, formschema, permit_config, slots, storage
from .db import Session, jurisdiction_id_for, use_jurisdiction
from .models import ConfigVersion, Jurisdiction, PermitType, Project, SubmittedFile, Version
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


def _own(session, user, project_id):
    project = session.get(Project, project_id)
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
    return {"id": project.id, "state": project.state, "name": project.name,
            "county": {"slug": county.slug, "name": county.name},
            "permit_type": {"key": pt.key, "name": pt.name} if pt else None, "config_version": version.number if version else None,
            "record_number": project.record_number, "draft_step": project.draft_step,
            "form": content["form"], "answers": answers,
            "errors": formschema.validate(content["form"], answers) if project.config_version_id else [],
            "slots": slots.slots_for(session, project),
            "files": [FileOut.model_validate(f).model_dump(mode="json") for f in files],
            "created_at": project.created_at, "updated_at": project.updated_at}


def _summary(project, pt_name, county):
    return {"id": project.id, "state": project.state, "name": project.name, "permit_type": pt_name,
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
