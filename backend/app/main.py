"""API: projects (application form), versions (file sets), slot uploads with intake checks, intake report, jobs,
and the extracted map (pages, text blocks, search). Extraction reads take `?version=n`; the default is the newest
frozen (extracted) version.

Every route except /health, /auth/*, /platform/*, /public/*, /me/counties (app/portal.py) and /portal/* (app/applications.py) needs a login (cookie `session`), a county (`X-Jurisdiction` header) in
which the user has a role, and `need("<action>")`, the call to `authz.can` (app/authz.py). /platform/* is the platform root's
(`need_root()`, app/platform_root.py)."""
import re

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import func, select, text
from sqlalchemy.orm import aliased

from pipeline import fact_read, intake

from . import activity, antivirus, applications, demo_samples, approval, auth, authz, codelib, comment_templates, recheck, comments, config, security, data_export, code_editions, corrections, corrections_report, county_settings, settingscontent, jobs, members, mfa, notify, permit_config, decisions, platform_root, portal, progress, rounds, slots, states, storage, supervisor_reports, usage, improvement, support, tasks, version_compare, versioning, workflow, workflow_test  # noqa: F401 (mfa adds its routes to auth.router)
from .context import Context
from .db import Session, current_jurisdiction, jurisdiction_id_for
from .models import (ConfigVersion, PermitType, Comment, StepRun, WorkflowRun, Activity, CodeSection, Block, Correction, Document, Fact, Finding, Job, Jurisdiction, Link, Membership, Page, Project, Region, Section, Sheet, Statement,
                     SubmittedFile, User, Version, now)
from .schemas import (ActivityPage, CodeSectionOut, BlockOut, CorrectionIn, CorrectionOut, DocumentOut, FactOut, FileOut, FindingOut, IntakeReport, JobOut, LinkOut, PageDetail, PageOut, ProjectDetail, SectionOut,
                      ProjectIn, ProjectNew, ProjectOut, RegionOut, SearchHit, SheetOut, SlotOut, StatementOut, UploadIn, UploadTicket, VersionOut)

app = FastAPI(title="Plan review platform")


async def csrf_origin_check(request: Request, call_next):
    """CSRF protection for the session cookie (T1.2). An unsafe request (POST/PUT/PATCH/DELETE) is refused with 403 when
    - it has an `Origin` header that is not in CORS_ORIGINS (a page on another site; browsers always send Origin on these), or
    - it has no `Origin` but carries the session cookie (a browser that hid it, or a script replaying a cookie: it must say
      `Origin: <an allowed origin>`).
    A request with no Origin and no session cookie is allowed: only a browser can be tricked into a cross-site request, and
    it sends Origin; scripts and tests without a login (the score scripts, /auth/login) work unchanged. Safe methods are
    never checked."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin is not None and origin not in config.CORS_ORIGINS:
            return JSONResponse({"detail": "Cross-origin request refused"}, status_code=403)
        if origin is None and auth.COOKIE in request.cookies:
            return JSONResponse({"detail": "Origin header required with a session cookie"}, status_code=403)
    return await call_next(request)


# What a one-click demo session may not change (T10.8): the shared account itself (name, password, second factor, invitations) and who
# belongs to the county. Everything else is allowed; `deploy/aws/reset-demo.sh` puts the demo back between demos.
DEMO_MAY_AUTH = {"/auth/logout", "/auth/login", "/auth/demo"}
DEMO_REFUSED = ("/members", "/support/grants")


def demo_refused(path):
    return (path.startswith("/auth/") and path not in DEMO_MAY_AUTH) or path.startswith(DEMO_REFUSED)


async def demo_guard(request: Request, call_next):
    """A one-click demo session is shared by every visitor: what would spoil the account or the county's members for the next one is
    refused here, before any route."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and auth.demo_session(request) and demo_refused(request.url.path):
        return JSONResponse({"detail": "Demo accounts are shared, so this cannot be changed with one."}, status_code=403)
    return await call_next(request)


# Added first so it runs inside CORS (the last one added is the outermost). Credentials are allowed only for the listed origins.
app.add_middleware(BaseHTTPMiddleware, dispatch=demo_guard)
app.add_middleware(BaseHTTPMiddleware, dispatch=csrf_origin_check)
app.add_middleware(BaseHTTPMiddleware, dispatch=security.write_limit)          # T10.6: changes per minute, refused with 429
app.add_middleware(BaseHTTPMiddleware, dispatch=security.security_headers)     # T10.6: headers on every answer, outermost but for CORS
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
# The platform root's permit-type routes (T2.1: any county, always), added to its router before it is included.
_root_guard = platform_root.need_root()
permit_config.register(platform_root.router, "/counties/{county_id}", permit_config.platform_ctx(_root_guard), dependencies=[Depends(_root_guard)])
county_settings.register(platform_root.router, "/counties/{county_id}", permit_config.platform_ctx(_root_guard), dependencies=[Depends(_root_guard)])
app.include_router(auth.router)
app.include_router(platform_root.router)
app.include_router(portal.router)          # /public/* (no login) and /me/counties (login, no county): app/portal.py
app.include_router(applications.router)    # /portal/*: the applicant's own drafts (login, no county role; owner only): app/applications.py
app.include_router(demo_samples.router)    # /demo/samples: the demo's sample files (T10.8)


def _session_user(token):
    """(user, second-factor state) of a session cookie, or (None, None). The state is `auth.mfa_status`."""
    with Session() as session:
        user, row = auth.session_user(session, token)
        return (user, auth.mfa_status(session, user, row)) if user is not None else (None, None)


def _role_in_county(user_id):
    """(role, limits) of the user in the current jurisdiction (the contextvar is set, so row-level security shows only this
    county's memberships; an ended or expired one gives nothing), else "applicant" when the user owns a project here, else None."""
    with Session() as session:
        found = session.execute(select(Membership.role, Membership.limits).where(Membership.user_id == user_id, members.ACTIVE)).first()
        if found:
            return found.role, found.limits
        if session.scalar(select(Project.id).where(Project.owner_user_id == user_id).limit(1)):
            return "applicant", {}
    return None


def _support_access(user, request):
    """For a platform root: the support grant that gives it access to the current county now (None: no access), after writing
    the activity row `support.accessed` for this request (every request under a grant is logged, T1.4)."""
    with Session() as session:
        grant = support.active_grant(session, user.id)
        if grant is None:
            return None
        who = authz.Access(user=user, jurisdiction_id=current_jurisdiction.get(), role="support")
        support.record_access(session, request, who, grant, RESOURCES)
        return grant


async def access(request: Request):
    """Who is asking and in which county. Needs the session cookie (401) and the county slug in the `X-Jurisdiction` header
    (or, for an image tag that cannot send headers, `?jurisdiction=`): 400 without, 404 for an unknown county or one where
    the user has no role (so a county's existence is not shown to its outsiders). A platform root has no role by itself: it
    is `support` (read only) in a county whose admin gave it a grant that is active now, and each request is logged there;
    without one the answer is the same 404. A root whose session has not passed the second factor (T1.8) gets 403
    `mfa_required` / `mfa_setup_required` first, so nothing is logged for it. Keeps the county in
    `db.current_jurisdiction` so the database session sees only its rows (row-level security). This is `async` so the value
    reaches the endpoint's thread."""
    user, second_factor = await run_in_threadpool(_session_user, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Not logged in")
    auth.need_mfa(second_factor)        # a platform root that has not passed the second factor (T1.8) gets 403 before anything else, and nothing is logged
    slug = request.headers.get("X-Jurisdiction") or request.query_params.get("jurisdiction")
    if not slug:
        raise HTTPException(400, "No jurisdiction: send the X-Jurisdiction header")
    found = await run_in_threadpool(jurisdiction_id_for, slug)
    if found is None:
        raise HTTPException(404, "Unknown jurisdiction")
    current_jurisdiction.set(found)
    if user.is_platform_root:
        if await run_in_threadpool(_support_access, user, request) is None:
            current_jurisdiction.set(None)
            raise HTTPException(404, "Unknown jurisdiction")
        return authz.Access(user=user, jurisdiction_id=found, role="support")
    role = await run_in_threadpool(_role_in_county, user.id)
    if role is None:
        current_jurisdiction.set(None)
        raise HTTPException(404, "Unknown jurisdiction")
    return authz.Access(user=user, jurisdiction_id=found, role=role[0], limits=role[1])


def get_session(_=Depends(access)):
    with Session() as session:
        yield session


# The path parameter that names a thing, the table it is in. Each leads to its project, which `can` is asked about.
RESOURCES = {"project_id": Project, "finding_id": Finding, "comment_id": Comment, "file_id": SubmittedFile, "page_id": Page, "document_id": Document,
             "correction_id": Correction, "job_id": Job}


def need(action):
    """A dependency that allows the route only if `authz.can` allows `action` for this user, county and (when the path
    names one) project. Every route but /health, /auth/* and /platform/* has one (test29 checks). Not allowed: 404 when the user may not
    even read that project, else 403."""
    def check(request: Request, who=Depends(access), session=Depends(get_session)):
        project = None
        for name, model in RESOURCES.items():
            if name in request.path_params:
                row = session.get(model, request.path_params[name])
                if row is None:
                    raise HTTPException(404, "Not found")
                project = row if model is Project else session.get(Project, row.project_id)
                break
        if not authz.can(who, action, project):
            if project is not None and not authz.can(who, "project.read", project):
                raise HTTPException(404, "Not found")
            raise HTTPException(403, "Not allowed")
        return who
    check.authz_action = action
    return check


# What may be copied to improve our checks (B6; app/improvement.py): settings.manage.
improvement.register(app, need, get_session)
# AI usage (T10.1; app/usage.py): usage.read.
usage.register(app, need, get_session)
# The county's data out (T10.3; app/data_export.py): export.read.
data_export.register(app, need, get_session)
# Reports for supervisors (T10.2; app/supervisor_reports.py): report.read.
supervisor_reports.register(app, need, get_session)
# A county's standard comments (T6.7; app/comment_templates.py): template.read, template.manage.
comment_templates.register(app, need, get_session)
# Code editions per application (T8.1; app/code_editions.py): application.code_edition.
code_editions.register(app, need, get_session)
# The corrections report (T7.1; app/corrections_report.py): comment.read.
corrections_report.register(app, need, get_session)
# Workflow test runs on an application (T11.5; app/workflow_test.py): config.manage.
workflow_test.register(app, need, get_session)
# Approval and the stamped copy (T7.5; app/approval.py): application.approve.
approval.register(app, need, get_session)
# What changed between two versions (T7.3; app/version_compare.py): extraction.read.
version_compare.register(app, need, get_session)
# Rounds and release (T6.5; app/rounds.py): round.release.
rounds.register(app, need, get_session)
# Comments and internal notes (T6.3; app/comments.py): comment.read, comment.write.
comments.register(app, need, get_session)
# Decisions on findings (T6.2; app/decisions.py): finding.decide.
decisions.register(app, need, get_session)
# Human tasks and discipline queues (T5.2; app/tasks.py): task.read, task.claim, task.assign, queue.manage.
tasks.register(app, need, get_session)
# The county's permit types and configuration versions (T2.1; app/permit_config.py): config.read / config.manage.
permit_config.register(app, "", permit_config.county_ctx(need, get_session))
# The county's settings (T2.7; app/county_settings.py): settings.read / settings.manage.
county_settings.register(app, "", permit_config.county_ctx(need, get_session))


def get_project(session, project_id):
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def newest_version(session, project_id):
    """The version being worked on: the newest one."""
    return session.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()


def read_version(session, project_id, number=None):
    """The version a read endpoint shows: `number`, else the newest frozen one, else the newest."""
    get_project(session, project_id)
    query = select(Version).where(Version.project_id == project_id)
    if number is not None:
        found = session.scalars(query.where(Version.number == number)).first()
        if found is None:
            raise HTTPException(404, f"Version {number} not found")
        return found
    return (session.scalars(query.where(Version.status == "frozen").order_by(Version.number.desc())).first()
            or newest_version(session, project_id))


def version_files(session, version):
    return session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version.id)
                           .order_by(SubmittedFile.uploaded_at)).all()


def open_version(session, project_id):
    """The newest version, which must still be open for files to change."""
    version = newest_version(session, project_id)
    if version.status == "frozen":
        raise HTTPException(409, f"Version {version.number} is frozen. Create a new version first (POST /projects/{project_id}/versions).")
    return version


def report(project, files, project_slots):
    checks = intake.project_checks([{"slot": f.slot, "name": f.name, "sha256": f.sha256, "status": f.status} for f in files], project_slots)
    if (project.applicant_name or project.applicant_email) and not project.certification:     # entered by staff for someone, and nobody certified it (T3.8; applications made in the portal have no applicant fields)
        checks.append(intake.check("warning", "no_certification", "Staff entered this application for the applicant and no certification is recorded. Record how and when the applicant certified it."))
    levels = {f.status for f in files} | {c["level"] for c in checks}
    status = ("checking" if levels & {"checking", "uploading"} else "blocked" if "blocked" in levels
              else "warnings" if levels & {"warning", "warnings"} else "ok")
    can = status == "ok" or (status == "warnings" and project.warnings_accepted)
    return IntakeReport(status=status, can_extract=can, project_checks=checks,
                        files=[FileOut.model_validate(f) for f in files])


def detail(session, project):
    """The project with the files of its newest version (the set being worked on)."""
    files = version_files(session, newest_version(session, project.id))
    return ProjectDetail(**ProjectOut.model_validate(project).model_dump(),
                         files=[FileOut.model_validate(f) for f in files],
                         jobs=[JobOut.model_validate(j) for j in project.jobs], intake=report(project, files, slots.slots_for(session, project)))


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/me/access")
def my_access(who=Depends(need("access.read")), session=Depends(get_session)):
    """The caller's role in this county, its limits and the actions it may do (the frontend shows only what the user may do;
    the server decides every request again). `branding` is the county's display name, logo (its sha256), colour and contact details (T2.7)."""
    jurisdiction = session.get(Jurisdiction, who.jurisdiction_id)
    return {"county": {"slug": jurisdiction.slug, "name": jurisdiction.name}, "role": who.role, "limits": who.limits,
            "actions": sorted(authz.PERMISSIONS[who.role]), "branding": county_settings.branding_public(session)}


def _check_answers(session, project, answers):
    """422 with the problems when `answers` do not fit the form the project pins (or it pins none)."""
    problems = slots.check_answers(session, project, answers)
    if problems:
        raise HTTPException(422, {"message": "The answers do not fit the permit type's form.", "errors": problems})


def staff_certification(who, project, cert):
    """The certification of an application staff entered for an applicant (T3.8, D10): who entered it, how and when the applicant certified, and the statement they certified. 422 for a date that is not
    real or is in the future, or when the application is not for an applicant (nobody to have certified it)."""
    if not (project.applicant_name or project.applicant_email):
        raise HTTPException(422, "A certification is recorded for an applicant: give the applicant's name or email.")
    day = settingscontent.parse_date(cert["received_on"])
    if day is None or day > now().date():
        raise HTTPException(422, "The date the applicant certified is not a real date, or is in the future.")
    return {"by": "staff", "staff_user_id": who.user.id, "staff_name": who.user.name, "method": cert["method"], "received_on": cert["received_on"],
            "note": (cert.get("note") or "").strip() or None, "name": project.applicant_name, "email": project.applicant_email, "statement": applications.STATEMENT, "at": now().isoformat()}


@app.get("/new-application/{key}")
def new_application_form(key: str, who=Depends(need("project.create")), session=Depends(get_session)):
    """The form and the documents of a permit type's current published version, for staff entering an application for an applicant (T3.8): `{key, name, form, slots}`. 404 for a permit type
    that is not open (inactive, or never published)."""
    pt = session.scalar(select(PermitType).where(PermitType.key == key, PermitType.active.is_(True)))
    version = session.get(ConfigVersion, pt.current_version_id) if pt is not None and pt.current_version_id else None
    if version is None:
        raise HTTPException(404, "That permit type is not open for applications.")
    return {"key": pt.key, "name": pt.name, "form": version.content["form"], "slots": slots.public_summary(version.content)}


@app.post("/projects", response_model=ProjectDetail, status_code=201)
def create_project(body: ProjectNew, who=Depends(need("project.create")), session=Depends(get_session)):
    data = body.model_dump()
    certification = data.pop("certification")
    project = Project(**data)
    if certification is not None:
        project.certification = staff_certification(who, project, certification)
    pinned = permit_config.pin(session, body.permit_type)       # a permit type's key pins its current published configuration (F8)
    if pinned:
        project.permit_type_id, project.config_version_id = pinned[0].id, pinned[1].id
        project.record_number = county_settings.next_record_number(session, who.jurisdiction_id, pinned[0])     # the county's numbering format (T2.7, D8)
    if body.answers is not None:
        _check_answers(session, project, body.answers)
    session.add(project)
    session.flush()
    code_editions.fix(session, project, now())
    session.add(Version(project_id=project.id, number=1))
    activity.record(session, who, "project.created", project_id=project.id, target=("project", project.id),
                    payload={"name": activity.clip(project.name), **({"for": activity.clip(project.applicant_email)} if project.applicant_email else {}), **({"permit_type": pinned[0].key, "config_version": pinned[1].number, "record_number": project.record_number} if pinned else {})})
    session.commit()
    session.refresh(project)
    return detail(session, project)


@app.get("/projects", response_model=list[ProjectOut])
def list_projects(who=Depends(need("project.list")), session=Depends(get_session)):
    """The projects this user may see: all of the county's for staff, the assigned ones for an outside reviewer, the owned ones
    for an applicant."""
    query = select(Project).order_by(Project.created_at.desc())
    scope = authz.project_filter(who)
    projects = session.scalars(query if scope is None else query.where(scope)).all()
    stuck = [p.id for p in projects if p.state in ("submitted", "processing")]
    if stuck:         # the newest extraction run of each is failed: say so in the list, so a stuck application is seen (T4.1)
        newest = session.execute(text("select distinct on (project_id) project_id, status from jobs where kind = 'extraction' and project_id = any(:ids) order by project_id, created_at desc"), {"ids": stuck}).all()
        failed = {r.project_id for r in newest if r.status == "failed"}
        for p in projects:
            p.processing_failed = p.id in failed
    return projects


@app.get("/projects/{project_id}", response_model=ProjectDetail)
def read_project(project_id: str, who=Depends(need("project.read")), session=Depends(get_session)):
    return detail(session, get_project(session, project_id))


@app.patch("/projects/{project_id}", response_model=ProjectDetail)
def update_project(project_id: str, body: dict, who=Depends(need("project.update")), session=Depends(get_session)):
    project = get_project(session, project_id)
    allowed = set(ProjectIn.model_fields) | {"warnings_accepted"}
    for key, value in body.items():
        if key not in allowed:
            raise HTTPException(422, f"Unknown field: {key}")
        setattr(project, key, value)
    if body.get("answers") is not None:
        _check_answers(session, project, body["answers"])
    activity.record(session, who, "project.updated", project_id=project_id, target=("project", project_id),
                    payload={"fields": sorted(body), **({"warnings_accepted": body["warnings_accepted"]} if "warnings_accepted" in body else {})})
    session.commit()
    return detail(session, project)


@app.get("/projects/{project_id}/versions", response_model=list[VersionOut])
def list_versions(project_id: str, who=Depends(need("version.read")), session=Depends(get_session)):
    get_project(session, project_id)
    rows = session.execute(select(Version, func.count(SubmittedFile.id)).outerjoin(SubmittedFile, SubmittedFile.version_id == Version.id)
                           .where(Version.project_id == project_id).group_by(Version.id).order_by(Version.number)).all()
    return [VersionOut(id=v.id, number=v.number, status=v.status, created_at=v.created_at, frozen_at=v.frozen_at, files=n)
            for v, n in rows]


@app.post("/projects/{project_id}/versions", response_model=VersionOut, status_code=201)
def create_version(project_id: str, who=Depends(need("version.create")), session=Depends(get_session)):
    """Version n+1, open, with copies of the files of version n (same stored objects: unchanged files cost nothing)."""
    get_project(session, project_id)
    version, copied = versioning.next_version(session, who, project_id)
    session.commit()
    return VersionOut(id=version.id, number=version.number, status=version.status, created_at=version.created_at,
                      frozen_at=None, files=copied)


@app.get("/projects/{project_id}/slots", response_model=list[SlotOut])
def project_slots(project_id: str, who=Depends(need("slots.read")), session=Depends(get_session)):
    """The document slots this application may upload into, in the config's order: label, kind, whether more than one file is allowed,
    whether the slot is required now for its answers and why (`reason`, `condition`; backend/app/slots.py)."""
    return slots.slots_for(session, get_project(session, project_id))


@app.post("/projects/{project_id}/files", response_model=FileOut, status_code=201)
async def upload(project_id: str, request: Request, slot: str = Form(...), note: str | None = Form(None),
                 file: UploadFile = File(...), who=Depends(need("file.upload")), session=Depends(get_session)):
    project = get_project(session, project_id)
    version = open_version(session, project_id)
    _slot_for_upload(session, project, version, slot)
    data = await file.read()
    doc, digest, checks = intake.open_upload(data, file.filename or "upload", config.MAX_UPLOAD_MB)
    checks += antivirus.checks(data)
    if auth.demo_session(request) and not demo_samples.is_sample(digest):
        checks.append(demo_samples.refused_check())        # a demo account uploads only the sample files (T10.8)
    blocked = intake.status(checks) == "blocked"
    row = SubmittedFile(project_id=project.id, version_id=version.id, slot=slot, note=note, name=file.filename or "upload", sha256=digest,
                        size=len(data), checks=checks, status="blocked" if blocked else "checking",
                        pages=None if doc is None else len(doc))
    session.add(row)
    session.flush()
    if not blocked:
        row.object_key = storage.file_key(digest)
        if not storage.exists(row.object_key):
            storage.put(row.object_key, data)
        job = Job(project_id=project.id, version_id=version.id, file_id=row.id, kind="intake")
        session.add(job)
    project.warnings_accepted = False
    activity.record(session, who, "file.uploaded", project_id=project.id, version_id=version.id, target=("file", row.id),
                    payload={"slot": slot, "name": activity.clip(row.name), "size": row.size, "version": version.number, "blocked": blocked})
    session.commit()
    if not blocked:
        jobs.enqueue(job)
    return row


def _slot_for_upload(session, project, version, slot):
    mine = slots.slots_for(session, project)
    chosen = slots.find(mine, slot)
    if chosen is None:
        raise HTTPException(422, f"Unknown slot {slot!r} for this application; use one of: {', '.join(s['key'] for s in mine)}")
    if not chosen["multiple"] and any(f.slot == slot and f.status != "blocked" for f in version_files(session, version)):
        raise HTTPException(409, f"{chosen['label']} takes one file. Remove the earlier one before uploading another.")
    return chosen


@app.post("/projects/{project_id}/uploads", response_model=UploadTicket, status_code=201)
def start_upload(project_id: str, body: UploadIn, request: Request, who=Depends(need("file.upload")), session=Depends(get_session)):
    """A direct upload (T3.4), for large files: the browser sends the bytes straight to storage with the signed URL returned here, then
    calls POST /files/{id}/complete. The file is listed as `uploading` until then. The size the browser states is checked against the limit
    now and against the stored object at completion."""
    project = get_project(session, project_id)
    version = open_version(session, project_id)
    _slot_for_upload(session, project, version, body.slot)
    if body.size > config.MAX_UPLOAD_MB * 1_000_000:
        raise HTTPException(413, f"The file is {body.size / 1e6:.0f} MB; the limit is {config.MAX_UPLOAD_MB} MB.")
    if auth.demo_session(request) and body.size not in demo_samples.sizes():
        raise HTTPException(422, demo_samples.refused_check()["message"])       # not a sample file: refused before any byte is sent (T10.8)
    row = SubmittedFile(project_id=project.id, version_id=version.id, slot=body.slot, note=body.note, name=body.name, sha256="",
                        size=body.size, checks=[], status="uploading")
    session.add(row)
    session.flush()
    row.object_key = storage.incoming_key(row.id)
    project.warnings_accepted = False
    activity.record(session, who, "file.upload_started", project_id=project.id, version_id=version.id, target=("file", row.id),
                    payload={"slot": body.slot, "name": activity.clip(row.name), "size": row.size, "version": version.number})
    session.commit()
    session.refresh(row)
    return UploadTicket(file=FileOut.model_validate(row), url=storage.upload_url(row.object_key), headers={"Content-Type": "application/pdf"},
                        expires_in=config.UPLOAD_URL_SECONDS)


@app.post("/files/{file_id}/complete", response_model=FileOut)
def complete_upload(file_id: str, request: Request, who=Depends(need("file.upload")), session=Depends(get_session)):
    """The browser has sent the bytes: check they are all there and queue the checks (the worker hashes the file, runs the intake checks
    and files it under its content). 409 when nothing or a different size arrived; the browser can send again with a new URL from
    the same URL again while it is valid, or remove the file and start over."""
    row = session.get(SubmittedFile, file_id)
    if row.status != "uploading":
        raise HTTPException(409, "This upload is already complete.")
    version = session.get(Version, row.version_id)
    if version.status == "frozen":
        raise HTTPException(409, "This version was frozen while the file was uploading. Upload it to the new version.")
    stored = storage.size_of(row.object_key)
    if stored is None:
        raise HTTPException(409, "The file has not arrived. Send it again.")
    if stored != row.size:
        raise HTTPException(409, f"Only {stored / 1e6:.1f} of {row.size / 1e6:.1f} MB arrived. Send it again.")
    if auth.demo_session(request) and not demo_samples.is_sample(demo_samples.sha256(storage.get(row.object_key))):
        storage.delete(row.object_key)                     # the same size as a sample, other bytes (T10.8): kept as a blocked file
        row.object_key, row.status, row.checks = None, "blocked", [demo_samples.refused_check()]
        activity.record(session, who, "file.uploaded", project_id=row.project_id, version_id=row.version_id, target=("file", row.id),
                        payload={"slot": row.slot, "name": activity.clip(row.name), "size": row.size, "version": version.number, "blocked": True, "direct": True})
        session.commit()
        session.refresh(row)
        return row
    row.status = "checking"
    job = Job(project_id=row.project_id, version_id=row.version_id, file_id=row.id, kind="intake")
    session.add(job)
    activity.record(session, who, "file.uploaded", project_id=row.project_id, version_id=row.version_id, target=("file", row.id),
                    payload={"slot": row.slot, "name": activity.clip(row.name), "size": row.size, "version": version.number, "blocked": False, "direct": True})
    session.commit()
    jobs.enqueue(job)
    session.refresh(row)
    return row


@app.delete("/files/{file_id}", status_code=204)
def delete_file(file_id: str, who=Depends(need("file.delete")), session=Depends(get_session)):
    row = session.get(SubmittedFile, file_id)
    if row is None:
        raise HTTPException(404, "File not found")
    version = session.get(Version, row.version_id)
    if version.status == "frozen":
        raise HTTPException(409, "This file belongs to a frozen version and cannot be deleted.")
    if row.object_key and row.object_key.startswith("incoming/"):
        storage.delete(row.object_key)          # a direct upload not yet checked: only its own object exists
    elif row.object_key:
        # The object and its previews are shared by every file with the same bytes, in any jurisdiction (this one
        # question is answered across jurisdictions by a database function; row security hides other counties' files).
        shared = session.scalar(select(func.file_hash_in_use(row.sha256, row.id)))
        if not shared:
            storage.delete(row.object_key)
            storage.delete_prefix(f"previews/{row.sha256}/")
    activity.record(session, who, "file.deleted", project_id=row.project_id, version_id=row.version_id, target=("file", row.id),
                    payload={"slot": row.slot, "name": activity.clip(row.name), "version": version.number})
    session.delete(row)
    session.commit()


@app.get("/projects/{project_id}/intake", response_model=IntakeReport)
def intake_report(project_id: str, who=Depends(need("project.read")), session=Depends(get_session)):
    project = get_project(session, project_id)
    return report(project, version_files(session, newest_version(session, project_id)), slots.slots_for(session, project))


@app.post("/projects/{project_id}/extract", response_model=JobOut, status_code=202)
def extract(project_id: str, steps: list[str] = Query(default=[]), who=Depends(need("extract.run")), session=Depends(get_session)):
    """Queue extraction of the newest version, which freezes it. `steps` (repeatable) reruns only those steps;
    their inputs must exist."""
    project = get_project(session, project_id)
    if project.state == "draft":
        raise HTTPException(409, "This application is still a draft: it is extracted after it is submitted.")
    version = newest_version(session, project_id)
    result = report(project, version_files(session, version), slots.slots_for(session, project))
    if not result.can_extract:
        raise HTTPException(409, f"Intake is '{result.status}'. Fix blocked items or accept warnings first.")
    unknown = [s for s in steps if s not in jobs.STEP_KEYS]
    if unknown:
        raise HTTPException(422, f"Unknown steps {unknown}; known: {jobs.STEP_KEYS}")
    if steps and "pages" not in steps and not session.scalar(select(Page.id).where(Page.version_id == version.id).limit(1)):
        raise HTTPException(409, "Run the pages step first.")
    job = Job(project_id=project.id, version_id=version.id, kind="extraction", steps=steps)
    if version.status == "open":
        version.status, version.frozen_at = "frozen", now()
    session.add(job)
    session.flush()
    activity.record(session, who, "extraction.requested", project_id=project.id, version_id=version.id, target=("job", job.id),
                    payload={"version": version.number, "steps": steps})
    session.commit()
    jobs.enqueue(job)
    return job


@app.post("/projects/{project_id}/retry", response_model=JobOut, status_code=202)
def retry_processing(project_id: str, who=Depends(need("extract.run")), session=Depends(get_session)):
    """Carry on after a failed run (T4.1): a new extraction job with exactly the steps the newest failed run did not finish. 409 when nothing failed, or a run is already queued or running."""
    project = get_project(session, project_id)
    version = newest_version(session, project_id)
    runs = session.scalars(select(Job).where(Job.project_id == project.id, Job.version_id == version.id, Job.kind == "extraction").order_by(Job.created_at.desc())).all()
    if not runs or any(r.status in ("queued", "running") for r in runs):
        raise HTTPException(409, "A run is already going, or nothing has run yet." if runs else "Nothing has run yet: use Run on a step.")
    failed = runs[0]
    if failed.status != "failed":
        raise HTTPException(409, "The newest run did not fail: there is nothing to retry.")
    steps = jobs.unfinished_steps(failed)
    if not steps:
        raise HTTPException(409, "Every step of the failed run has a result: there is nothing left to run.")
    if "pages" not in steps and not session.scalar(select(Page.id).where(Page.version_id == version.id).limit(1)):
        steps = ["pages", *steps]
    job = Job(project_id=project.id, version_id=version.id, kind="extraction", steps=steps)
    session.add(job)
    session.flush()
    activity.record(session, who, "extraction.retried", project_id=project.id, version_id=version.id, target=("job", job.id),
                    payload={"version": version.number, "steps": steps, "after": failed.id, "error": activity.clip(failed.error or "", 200)})
    session.commit()
    jobs.enqueue(job)
    return job


@app.get("/projects/{project_id}/pages", response_model=list[PageOut])
def list_pages(project_id: str, file_id: str | None = None, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    query = select(Page).join(SubmittedFile).where(Page.version_id == read_version(session, project_id, version).id)
    if file_id:
        query = query.where(Page.file_id == file_id)
    return session.scalars(query.order_by(SubmittedFile.uploaded_at, Page.number)).all()


@app.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
def list_documents(project_id: str, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Documents found in each file (step 2), with their parts."""
    rows = session.execute(select(Document, SubmittedFile.name).join(SubmittedFile)
                           .where(Document.version_id == read_version(session, project_id, version).id)
                           .order_by(SubmittedFile.uploaded_at, Document.first_page)).all()
    return [DocumentOut(id=d.id, file_id=d.file_id, file_name=name, kind=d.kind, first_page=d.first_page,
                        last_page=d.last_page, title=d.title, firm=d.firm, date=d.date, number=d.number,
                        parts=(d.info or {}).get("parts", []), info=d.info or {}, flags=d.flags or [])
            for d, name in rows]


@app.get("/projects/{project_id}/sheets", response_model=list[SheetOut])
def list_sheets(project_id: str, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Drawing sheets (step 3) in page order, with what each source said and flags."""
    v = read_version(session, project_id, version).id
    seals = {}
    for r in session.scalars(select(Region).where(Region.version_id == v, Region.kind == "seal")):
        seals.setdefault(r.page_id, r.box)
    rows = session.execute(select(Sheet, Page.number, SubmittedFile.name).join(Page, Sheet.page_id == Page.id)
                           .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Sheet.version_id == v)
                           .order_by(SubmittedFile.uploaded_at, Page.number)).all()
    fixed = {r["id"]: r for r in Context(session, v).sheets()}        # reviewer corrections applied (T6.6): the corrected number and title, and what changed
    return [SheetOut(id=s.id, page_id=s.page_id, file_name=name, page=n, number=fixed[s.id]["number"] if s.id in fixed else s.number,
                     title=fixed[s.id]["title"] if s.id in fixed else s.title,
                     number_box=s.number_box, title_box=s.title_box, seal=True if s.page_id in seals else None,
                     seal_box=seals.get(s.page_id), sources=s.sources or {}, confidence=s.confidence, flags=s.flags or [],
                     corrected=fixed[s.id]["corrected"] if s.id in fixed else {})
            for s, n, name in rows]


@app.get("/projects/{project_id}/links", response_model=list[LinkOut])
def list_links(project_id: str, kind: str | None = None, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Cross-references between sheets and citations of reports (step 3)."""
    v = read_version(session, project_id, version).id
    to_page = aliased(Page)
    query = (select(Link, Page.number, SubmittedFile.name, to_page.number, Document.file_id)
             .join(Page, Link.page_id == Page.id).join(SubmittedFile, Page.file_id == SubmittedFile.id)
             .outerjoin(to_page, Link.to_page_id == to_page.id).outerjoin(Document, Link.to_document_id == Document.id)
             .where(Link.version_id == v))
    if kind:
        query = query.where(Link.kind == kind)
    names = {f.id: f.name for f in session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == v))}
    out = []
    for link, n, name, to_n, to_file in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number)).all():
        t = link.target or {}
        out.append(LinkOut(id=link.id, kind=link.kind, file_name=name, page=n, page_id=link.page_id, box=link.box,
                           text=link.text, target=t.get("sheet"), detail=t.get("detail"), parsed=t, to_page=to_n,
                           to_file=names.get(to_file), to_document_id=link.to_document_id, resolved=link.resolved,
                           info=link.info or {}))
    return out


@app.get("/projects/{project_id}/statements", response_model=list[StatementOut])
def list_statements(project_id: str, kind: str | None = None, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Notes on drawings (step 3) and, later, report recommendations (step 4)."""
    v = read_version(session, project_id, version).id
    query = (select(Statement, Page.number, SubmittedFile.name).join(Page, Statement.page_id == Page.id)
             .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Statement.version_id == v))
    if kind:
        query = query.where(Statement.kind == kind)
    return [StatementOut(id=s.id, kind=s.kind, file_name=name, page=n, page_id=s.page_id, heading=s.heading,
                         number=s.number, text=s.text, box=s.box, info=s.info or {})
            for s, n, name in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number, Statement.id)).all()]


@app.get("/projects/{project_id}/regions", response_model=list[RegionOut])
def list_regions(project_id: str, kind: str | None = None, page_id: str | None = None, version: int | None = None,
                 who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Regions of drawing sheets (step 3): views with id, title, scale and description; notes blocks,
    tables, legends, images, title blocks, seals."""
    v = read_version(session, project_id, version).id
    query = (select(Region, Page.number, SubmittedFile.name).join(Page, Region.page_id == Page.id)
             .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Region.version_id == v))
    if kind:
        query = query.where(Region.kind == kind)
    if page_id:
        query = query.where(Region.page_id == page_id)
    return [RegionOut(id=r.id, kind=r.kind, file_name=name, page=n, page_id=r.page_id, label=r.label, box=r.box,
                      info=r.info or {})
            for r, n, name in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number, Region.id)).all()]


def _facts(session, version_id, topic=None):
    query = (select(Fact, Page.number, SubmittedFile.name).join(Page, Fact.page_id == Page.id)
             .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Fact.version_id == version_id))
    if topic:
        query = query.where(Fact.topic == topic)
    return [FactOut(id=f.id, file_name=name, document_id=f.document_id, page=n, page_id=f.page_id, topic=f.topic,
                    value_text=f.value_text, value_num=f.value_num, unit=f.unit, condition=f.condition, quote=f.quote,
                    box=f.box, source=f.source, ok=f.ok, info=f.info or {})
            for f, n, name in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number, Fact.topic)).all()]


@app.get("/projects/{project_id}/facts", response_model=list[FactOut])
def list_facts(project_id: str, topic: str | None = None, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Design values (step 5), each with the quote that states it. ok = passed every check."""
    v = read_version(session, project_id, version).id
    fixed = {r["id"]: r for r in Context(session, v).facts()}         # reviewer corrections applied (T6.6)
    out = _facts(session, v, topic)
    for f in out:
        r = fixed.get(f.id)
        if r and r["corrected"]:
            f.value_text, f.value_num, f.unit, f.corrected = r["value_text"], r["value_num"], r["unit"], r["corrected"]
    return out


@app.get("/projects/{project_id}/facts/compare")
def compare_facts(project_id: str, version: int | None = None, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Drawing values next to each report's values, per topic (rules only): match, matches_latest,
    matches_older, differs, drawing_only, report_only."""
    v = read_version(session, project_id, version).id
    docs = {d.id: {"kind": d.kind, "date": d.date, "title": d.title}
            for d in session.scalars(select(Document).where(Document.version_id == v))}
    facts = [{**f.model_dump(), "doc": f.document_id} for f in _facts(session, v) if f.document_id in docs]
    return fact_read.compare(facts, docs)


@app.get("/projects/{project_id}/findings", response_model=list[FindingOut])
def list_findings(project_id: str, agent: str | None = None, kind: str | None = None, version: int | None = None,
                  who=Depends(need("finding.read")), session=Depends(get_session)):
    """What the agents found in the version (the `agents` step), grouped by agent and kind."""
    query = select(Finding).where(Finding.version_id == read_version(session, project_id, version).id)
    if agent:
        query = query.where(Finding.agent == agent)
    if kind:
        query = query.where(Finding.kind == kind)
    disciplines = authz.finding_disciplines(who)       # an outside reviewer sees only the disciplines it was given
    if disciplines is not None:
        query = query.where(Finding.discipline.in_(disciplines))
    rows = session.scalars(query.order_by(Finding.agent, Finding.kind, Finding.group_key, Finding.fingerprint)).all()
    custom_rows = [f for f in rows if f.agent.startswith("custom_")]
    step_titles = dict(session.execute(select(StepRun.id, StepRun.title).where(
        StepRun.id.in_({f.step_run_id for f in custom_rows if f.step_run_id}))).all()) if custom_rows else {}
    missing_agents = {f.agent for f in custom_rows if not f.step_run_id or f.step_run_id not in step_titles}
    agent_titles = {}
    if missing_agents:
        for agent_id, title in session.execute(
                select(StepRun.agent, StepRun.title).join(WorkflowRun, WorkflowRun.id == StepRun.run_id)
                .where(WorkflowRun.project_id == project_id, StepRun.agent.in_(missing_agents), StepRun.title.is_not(None))
                .order_by(StepRun.created_at.desc())).all():
            agent_titles.setdefault(agent_id, title)
    made = decisions.latest(session, project_id)
    names = decisions.names_of(session, made.values())
    out = []
    for f in rows:
        item = FindingOut.model_validate(f)
        if f.agent.startswith("custom_"):
            item.agent_label = step_titles.get(f.step_run_id) or agent_titles.get(f.agent)
        row = made.get((f.agent, f.fingerprint))
        item.decision = decisions.shown(row, names) if row else None
        out.append(item)
    return out


# The code library (T2.6, decision P11): global reference data, the same in every county; needs a login and a county like any route.
@app.get("/code-library/editions")
def code_library_editions(who=Depends(need("code.read")), session=Depends(get_session)):
    """The codes and editions we hold entries for: `[{code, label, edition, sections, asce7, based_on}]`."""
    counts = {f"{c} {e}": n for c, e, n in session.execute(select(CodeSection.code, CodeSection.edition, func.count()).group_by(CodeSection.code, CodeSection.edition))}
    return [{"code": code, "label": info["label"], "edition": edition, "sections": counts[f"{code} {edition}"],
             "asce7": e.get("asce7"), "based_on": e.get("based_on")}
            for code, info in codelib.editions().items() for edition, e in info["editions"].items() if f"{code} {edition}" in counts]


@app.get("/code-library", response_model=list[CodeSectionOut])
def search_code_library(code: str | None = None, edition: str | None = None, q: str | None = Query(None, max_length=100),
                        prefix: str | None = Query(None, max_length=40), who=Depends(need("code.read")), session=Depends(get_session)):
    """Entries by `code` (IBC, CBC, ASCE7, IRC), `edition`, section-number `prefix` and/or text `q` in the number, title or summary."""
    if code and code not in codelib.editions():
        raise HTTPException(404, "Unknown code")
    return codelib.search(session, code, edition, prefix, q, limit=200)


@app.get("/code-library/{code}/{edition}/{section}", response_model=CodeSectionOut)
def get_code_section(code: str, edition: str, section: str, who=Depends(need("code.read")), session=Depends(get_session)):
    found = codelib.get(session, code, edition, section)
    if found is None:
        raise HTTPException(404, "No such code section")
    return found


def _correction_out(correction, number):
    return {**{c.name: getattr(correction, c.name) for c in Correction.__table__.columns}, "version": number}


@app.post("/projects/{project_id}/corrections", response_model=CorrectionOut, status_code=201)
def add_correction(project_id: str, body: CorrectionIn, who=Depends(need("correction.create")), session=Depends(get_session)):
    """Correct one extracted value (backend/app/corrections.py: what may be corrected, and the match key). The old value
    is the extraction's. The extraction row is not changed; agents see the corrected value through `Context`."""
    version = read_version(session, project_id, body.version)
    states.need_open(get_project(session, project_id))
    try:
        new = corrections.check(body.target, body.field, body.new_value)
    except ValueError as e:
        raise HTTPException(422, str(e))
    ctx = Context(session, version.id, apply_corrections=False)
    row = next((r for r in (ctx.sheets() if body.target == "sheets" else ctx.facts()) if r["id"] == body.row_id), None)
    if row is None:
        raise HTTPException(404, f"No {body.target} row {body.row_id} in version {version.number}")
    seal = None
    if body.field.startswith("seals."):
        if body.seal is None:
            raise HTTPException(422, "Name the seal (as read) in `seal`")
        seal = corrections.norm(body.seal) or ""
        seals = [s for s in corrections.seals_of(row) if corrections.seal_name(s) == seal]
        if not seals:
            raise HTTPException(404, f"Sheet {row['number']} has no seal named {body.seal!r}")
        old = seals[0].get(body.field.split(".", 1)[1])
    else:
        old = row[body.field]
    if old == new:
        raise HTTPException(422, "The extracted value is already that")
    doc = next((d for d in ctx.documents() if d["id"] == row.get("document_id")), None)
    correction = Correction(project_id=project_id, version_id=version.id, target=body.target, row_id=row["id"],
                            match_key=corrections.match_key(body.target, row, doc, seal), field=body.field,
                            old_value=old, new_value=new, who=who.user.name or who.user.email, reason=body.reason)
    session.add(correction)
    session.flush()
    activity.record(session, who, "correction.created", project_id=project_id, version_id=version.id, target=("correction", correction.id),
                    payload={"table": body.target, "field": body.field, "old": activity.clip(old), "new": activity.clip(new), "version": version.number})
    session.commit()
    return {**_correction_out(correction, version.number), "rechecked": recheck.run(session, who, project_id, version.id, body.target, body.field)}


@app.get("/projects/{project_id}/corrections", response_model=list[CorrectionOut])
def list_corrections(project_id: str, version: int | None = None, who=Depends(need("correction.read")), session=Depends(get_session)):
    """The corrections that count for the version: made on it or on an earlier version (withdrawn ones included,
    with `withdrawn_at`), oldest first."""
    v = read_version(session, project_id, version)
    rows = session.execute(select(Correction, Version.number).join(Version, Version.id == Correction.version_id)
                           .where(Correction.project_id == project_id, Version.number <= v.number)
                           .order_by(Correction.created_at, Correction.id)).all()
    return [_correction_out(c, n) for c, n in rows]


@app.post("/corrections/{correction_id}/withdraw", response_model=CorrectionOut)
def withdraw_correction(correction_id: str, who=Depends(need("correction.withdraw")), session=Depends(get_session)):
    """Withdraw a correction (it is never edited). Agents stop seeing it from their next run."""
    correction = session.get(Correction, correction_id)
    if correction is None:
        raise HTTPException(404, "Correction not found")
    if correction.withdrawn_at:
        raise HTTPException(409, "Already withdrawn")
    states.need_open(get_project(session, correction.project_id))
    correction.withdrawn_at = now()
    number = session.get(Version, correction.version_id).number
    activity.record(session, who, "correction.withdrawn", project_id=correction.project_id, version_id=correction.version_id,
                    target=("correction", correction.id), payload={"table": correction.target, "field": correction.field, "version": number})
    session.commit()
    return {**_correction_out(correction, number), "rechecked": recheck.run(session, who, correction.project_id, correction.version_id, correction.target, correction.field)}


@app.get("/documents/{document_id}/sections", response_model=list[SectionOut])
def list_sections(document_id: str, who=Depends(need("extraction.read")), session=Depends(get_session)):
    """A report's outline (step 4), in reading order; parent_id gives the tree."""
    last = aliased(Page)
    query = (select(Section, Page.number, last.number).join(Page, Section.page_id == Page.id)
             .join(last, Section.last_page_id == last.id).where(Section.document_id == document_id).order_by(Section.order))
    return [SectionOut(id=s.id, parent_id=s.parent_id, order=s.order, level=s.level, number=s.number, title=s.title,
                       page=n, page_id=s.page_id, last_page=ln, box=s.box, source=s.source)
            for s, n, ln in session.execute(query).all()]


@app.get("/pages/{page_id}", response_model=PageDetail)
def read_page(page_id: str, who=Depends(need("extraction.read")), session=Depends(get_session)):
    page = session.get(Page, page_id)
    if page is None:
        raise HTTPException(404, "Page not found")
    file = session.get(SubmittedFile, page.file_id)
    blocks = session.scalars(select(Block).where(Block.page_id == page_id).order_by(Block.number)).all()
    return PageDetail(**PageOut.model_validate(page).model_dump(), file_name=file.name, slot=file.slot,
                      blocks=[BlockOut.model_validate(b) for b in blocks])


@app.get("/pages/{page_id}/preview")
def page_preview(page_id: str, who=Depends(need("extraction.read")), session=Depends(get_session)):
    page = session.get(Page, page_id)
    if page is None or not page.preview_key:
        raise HTTPException(404, "Preview not found")
    return Response(storage.get(page.preview_key), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


def _stems(session, q):
    return [s for s in session.execute(text("SELECT lexeme FROM unnest(to_tsvector('english', :q))"), {"q": q}).scalars()]


def _matching_lines(lines, stems):
    """Boxes of lines with a word starting with a query stem (bearing -> bear), for highlighting."""
    boxes = []
    for line in lines:
        words = re.findall(r"[a-z0-9]+", line["text"].lower())
        if any(w.startswith(s) for w in words for s in stems):
            boxes.append(line["box"])
    return boxes


SEARCH_BLOCKS = text("""
SELECT b.id, b.page_id, b.source, b.lines, b.x0, b.y0, b.x1, b.y1, p.number, p.width, p.height, f.name, f.slot,
       ts_headline('english', b.text, q, 'StartSel=[[, StopSel=]], MaxFragments=2, MaxWords=30, MinWords=10') AS snippet,
       ts_rank_cd(b.tsv, q) AS rank
FROM blocks b JOIN pages p ON p.id = b.page_id JOIN files f ON f.id = p.file_id,
     websearch_to_tsquery('english', :q) q
WHERE b.version_id = :version AND b.tsv @@ q AND (CAST(:slot AS text) IS NULL OR f.slot = :slot)
ORDER BY rank DESC LIMIT :limit""")

# Pages where the words match only across blocks (a phrase broken over two text blocks).
SEARCH_PAGES = text("""
SELECT p.id, p.number, p.width, p.height, f.name, f.slot,
       ts_headline('english', p.text, q, 'StartSel=[[, StopSel=]], MaxFragments=2, MaxWords=30, MinWords=10') AS snippet,
       ts_rank_cd(p.tsv, q) AS rank
FROM pages p JOIN files f ON f.id = p.file_id, websearch_to_tsquery('english', :q) q
WHERE p.version_id = :version AND p.tsv @@ q AND (CAST(:slot AS text) IS NULL OR f.slot = :slot)
  AND NOT EXISTS (SELECT 1 FROM blocks b WHERE b.page_id = p.id AND b.tsv @@ q)
ORDER BY rank DESC LIMIT :limit""")


@app.get("/projects/{project_id}/search", response_model=list[SearchHit])
def search(project_id: str, q: str, slot: str | None = None, limit: int = 30, version: int | None = None,
           who=Depends(need("extraction.read")), session=Depends(get_session)):
    """Full-text search over every page of the version (PDF text, annotations and OCR)."""
    params = {"version": read_version(session, project_id, version).id, "q": q, "slot": slot, "limit": min(limit, 200)}
    stems = _stems(session, q)
    hits = [SearchHit(page_id=r.page_id, block_id=r.id, file_name=r.name, slot=r.slot, page=r.number, width=r.width,
                      height=r.height, source=r.source, snippet=r.snippet, rank=r.rank,
                      boxes=_matching_lines(r.lines, stems) or [[r.x0, r.y0, r.x1, r.y1]])
            for r in session.execute(SEARCH_BLOCKS, params)]
    for r in session.execute(SEARCH_PAGES, params):
        lines = [line for b in session.scalars(select(Block).where(Block.page_id == r.id)) for line in b.lines]
        hits.append(SearchHit(page_id=r.id, block_id=None, file_name=r.name, slot=r.slot, page=r.number, width=r.width,
                              height=r.height, source="page", snippet=r.snippet, rank=r.rank,
                              boxes=_matching_lines(lines, stems)))
    return sorted(hits, key=lambda h: -h.rank)[:params["limit"]]


@app.get("/jobs/{job_id}", response_model=JobOut)
def read_job(job_id: str, who=Depends(need("job.read")), session=Depends(get_session)):
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


class ReturnIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


def _at_intake(session, who, project_id):
    project = get_project(session, project_id)
    if project.state != "intake":
        raise HTTPException(409, "This application is not waiting at intake.")
    return project


@app.post("/projects/{project_id}/intake/accept", response_model=ProjectOut)
def accept_intake(project_id: str, who=Depends(need("intake.decide")), session=Depends(get_session)):
    """Staff accept the submission into review (T4.2, D9). A person decides; the checks only inform."""
    project = _at_intake(session, who, project_id)
    states.move(session, who, project, "in_review", decision="accepted")
    notify.applicant(session, project, "application_accepted")
    version = newest_version(session, project_id)
    _, queued = workflow.start(session, who, project, version.id)      # the review begins (F9)
    comments.carry_over(session, who, project, version)               # the previous round's open comments come along (T7.4)
    session.commit()
    workflow.dispatch(who.jurisdiction_id, queued)
    return project


@app.post("/projects/{project_id}/intake/return", response_model=ProjectOut)
def return_intake(project_id: str, body: ReturnIn, who=Depends(need("intake.decide")), session=Depends(get_session)):
    """Staff return the submission with a message the applicant sees (T4.2, D9). The message is kept in the activity row."""
    project = _at_intake(session, who, project_id)
    message = body.message.strip()
    if not message:
        raise HTTPException(422, "Write what the applicant should fix.")
    states.move(session, who, project, "returned", decision="returned", message=message)
    notify.applicant(session, project, "application_returned", message=message)
    session.commit()
    return project


class RunIn(BaseModel):
    template: str | None = None          # none: the workflow the permit type is configured with


def _shown(session, run):
    """A run as the API shows it, with the names of the people who have its tasks."""
    out = workflow.describe(run)
    people = tasks.staff_ids(session)
    for step in out["steps"]:
        step["assignee_name"] = people[step["assignee_user_id"]][0] if step["assignee_user_id"] in people else None
    return out


@app.get("/workflow-templates")
def workflow_templates(who=Depends(need("config.read"))):
    """The workflows a county can choose for a permit type (T5.3): each with its steps, so the choices (agents on or off, queues) can be shown."""
    out = []
    for key in workflow.template_keys():
        g = workflow.template(key)
        out.append({"key": key, "name": g.get("name", key), "description": g.get("description", ""),
                    "steps": [{"id": n["id"], "type": n["type"], "agent": n.get("agent"), "queue": n.get("queue"), "title": n.get("title", n["id"])} for n in g["nodes"]]})
    return out


@app.get("/projects/{project_id}/workflow")
def read_workflow(project_id: str, who=Depends(need("workflow.read")), session=Depends(get_session)):
    """The application's newest workflow run with each step's state (T5.1), or null before one started."""
    get_project(session, project_id)
    run = workflow.latest(session, project_id)
    return _shown(session, run) if run else None


@app.post("/projects/{project_id}/workflow/run", status_code=201)
def run_workflow(project_id: str, body: RunIn, who=Depends(need("workflow.run")), session=Depends(get_session)):
    """Run the workflow again on the newest version (F9). The running run, if any, is cancelled and the agents' findings are replaced."""
    project = get_project(session, project_id)
    if project.state != "in_review":
        raise HTTPException(409, "A workflow runs while the application is in review.")
    run, queued = workflow.start(session, who, project, newest_version(session, project_id).id, body.template, replace=True)
    session.commit()
    workflow.dispatch(who.jurisdiction_id, queued)
    return _shown(session, run)


def _step(session, project_id, step_id):
    step = session.get(StepRun, step_id)
    run = session.get(WorkflowRun, step.run_id) if step else None
    if run is None or run.project_id != project_id:
        raise HTTPException(404, "Step not found")
    return step, run


@app.post("/projects/{project_id}/workflow/steps/{step_id}/complete")
def complete_step(project_id: str, step_id: str, who=Depends(need("workflow.run")), session=Depends(get_session)):
    """A person finishes a human step (T5.1); the steps after it start."""
    step, run = _step(session, project_id, step_id)
    if step.kind == "human" and step.status == "waiting":
        if not tasks.may_complete(session, who, step):
            raise HTTPException(403, "This task belongs to someone else or to a queue you are not in.")
        if not step.assignee_user_id and who.role in tasks.STAFF:           # finishing an open task takes it
            step.assignee_user_id, step.assigned_at = who.user.id, now()
    queued = workflow.complete_human(session, who, step)
    session.commit()
    workflow.dispatch(who.jurisdiction_id, queued)
    session.refresh(run)
    return _shown(session, run)


@app.post("/projects/{project_id}/workflow/steps/{step_id}/retry")
def retry_step(project_id: str, step_id: str, who=Depends(need("workflow.run")), session=Depends(get_session)):
    """Try a failed step again."""
    step, run = _step(session, project_id, step_id)
    queued = workflow.retry(session, who, step)
    session.commit()
    workflow.dispatch(who.jurisdiction_id, queued)
    session.refresh(run)
    return _shown(session, run)


@app.get("/projects/{project_id}/progress")
def project_progress(project_id: str, who=Depends(need("job.read"))):
    """Live progress of the application's jobs as server-sent events (T4.1, K8). Ends when nothing is running.
    No database session is held open for the length of the stream: each check opens its own."""
    with Session() as session:
        get_project(session, project_id)
    return StreamingResponse(progress.stream(who.jurisdiction_id, project_id, progress.staff), media_type="text/event-stream", headers=progress.HEADERS)


@app.get("/projects/{project_id}/activity", response_model=ActivityPage)
def list_activity(project_id: str, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                  who=Depends(need("activity.read")), session=Depends(get_session)):
    """The application's activity log (T1.7), newest first: `limit` rows from `offset`, and the `total`. `actor_name` is the
    user's name today (null for the system); `version` is the number of the version the event is about, when it names one."""
    get_project(session, project_id)
    where = Activity.project_id == project_id
    rows = session.execute(select(Activity, User.name, Version.number).outerjoin(User, User.id == Activity.actor_user_id)
                           .outerjoin(Version, Version.id == Activity.version_id).where(where)
                           .order_by(Activity.created_at.desc(), Activity.id.desc()).limit(limit).offset(offset)).all()
    items = [{**{c.name: getattr(a, c.name) for c in Activity.__table__.columns}, "actor_name": name, "version": number}
             for a, name, number in rows]
    return {"items": items, "total": session.scalar(select(func.count(Activity.id)).where(where)), "limit": limit, "offset": offset}


# ---------- members and invitations (T1.6; app/members.py) ----------

@app.get("/members")
def list_members(who=Depends(need("member.manage")), session=Depends(get_session)):
    """The county's members (not ended; an expired outside reviewer is flagged) and its pending invitations."""
    return members.listing(session)


@app.post("/members/invitations", status_code=201)
def invite_member(body: members.InviteIn, who=Depends(need("member.manage")), session=Depends(get_session)):
    """Invite an email to a role. An outside reviewer needs `limits` (applications and disciplines) and may have `expires_at`.
    A pending invitation for the same email is replaced. The mail goes out through the outbox."""
    out = members.invite(session, who, body)
    session.commit()
    return out


@app.post("/members/invitations/{invitation_id}/resend")
def resend_invitation(invitation_id: str, who=Depends(need("member.manage")), session=Depends(get_session)):
    """A new link, valid 7 days again; the old link stops working."""
    out = members.resend(session, who, invitation_id)
    session.commit()
    return out


@app.delete("/members/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: str, who=Depends(need("member.manage")), session=Depends(get_session)):
    members.revoke(session, who, invitation_id)
    session.commit()


@app.patch("/members/{membership_id}")
def change_member(membership_id: str, body: members.MemberPatch, who=Depends(need("member.manage")), session=Depends(get_session)):
    """Change a member's role, limits or end date. The county's last admin cannot be demoted (409)."""
    out = members.change(session, who, membership_id, body)
    session.commit()
    return out


@app.post("/members/{membership_id}/end")
def end_member(membership_id: str, who=Depends(need("member.manage")), session=Depends(get_session)):
    """End a membership (access stops at once). The county's last admin cannot be ended (409)."""
    members.end(session, who, membership_id)
    session.commit()
    return {"ok": True}


# ---------- support grants (T1.4; app/support.py) ----------

@app.get("/support/grants")
def list_support_grants(who=Depends(need("support.manage")), session=Depends(get_session)):
    """The grants this county gave to platform staff (active, expired, revoked), with how often each was used."""
    return support.listing(session)


@app.post("/support/grants", status_code=201)
def create_support_grant(body: support.GrantIn, who=Depends(need("support.manage")), session=Depends(get_session)):
    """Give a platform root read-only access to this county for 1-72 hours. The reason is kept in the activity log."""
    out = support.create(session, who, body)
    session.commit()
    return out


@app.post("/support/grants/{grant_id}/revoke")
def revoke_support_grant(grant_id: str, who=Depends(need("support.manage")), session=Depends(get_session)):
    """End a grant now: the next request of that person is refused."""
    out = support.revoke(session, who, grant_id)
    session.commit()
    return out


@app.get("/support/log")
def support_log(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                who=Depends(need("support.manage")), session=Depends(get_session)):
    """Every support visit (one row per request) and grant, newest first: what platform staff opened in this county."""
    return support.access_log(session, limit, offset)
