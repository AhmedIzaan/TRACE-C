"""API for A0: projects (application form), slot uploads with intake checks, intake report, jobs."""
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from pipeline import intake

from . import config, jobs, storage
from .db import get_session
from .models import Job, Project, SubmittedFile
from .schemas import FileOut, IntakeReport, JobOut, ProjectDetail, ProjectIn, ProjectOut, Slot

app = FastAPI(title="Plan review platform")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


def get_project(session, project_id):
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def report(project):
    form = {"new_foundations": project.new_foundations, "structural_work": project.structural_work,
            "submission_type": project.submission_type}
    files = [{"slot": f.slot, "name": f.name, "sha256": f.sha256, "status": f.status} for f in project.files]
    checks = intake.project_checks(form, files)
    levels = {f.status for f in project.files} | {c["level"] for c in checks}
    status = ("checking" if "checking" in levels else "blocked" if "blocked" in levels
              else "warnings" if levels & {"warning", "warnings"} else "ok")
    can = status == "ok" or (status == "warnings" and project.warnings_accepted)
    return IntakeReport(status=status, can_extract=can, project_checks=checks,
                        files=[FileOut.model_validate(f) for f in project.files])


def detail(project):
    return ProjectDetail(**ProjectOut.model_validate(project).model_dump(),
                         files=[FileOut.model_validate(f) for f in project.files],
                         jobs=[JobOut.model_validate(j) for j in project.jobs], intake=report(project))


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/slots")
def slots():
    return intake.SLOTS


@app.post("/projects", response_model=ProjectDetail, status_code=201)
def create_project(body: ProjectIn, session=Depends(get_session)):
    project = Project(**body.model_dump())
    session.add(project)
    session.commit()
    session.refresh(project)
    return detail(project)


@app.get("/projects", response_model=list[ProjectOut])
def list_projects(session=Depends(get_session)):
    return session.scalars(select(Project).order_by(Project.created_at.desc())).all()


@app.get("/projects/{project_id}", response_model=ProjectDetail)
def read_project(project_id: str, session=Depends(get_session)):
    return detail(get_project(session, project_id))


@app.patch("/projects/{project_id}", response_model=ProjectDetail)
def update_project(project_id: str, body: dict, session=Depends(get_session)):
    project = get_project(session, project_id)
    allowed = set(ProjectIn.model_fields) | {"warnings_accepted"}
    for key, value in body.items():
        if key not in allowed:
            raise HTTPException(422, f"Unknown field: {key}")
        setattr(project, key, value)
    session.commit()
    return detail(project)


@app.post("/projects/{project_id}/files", response_model=FileOut, status_code=201)
async def upload(project_id: str, slot: Slot = Form(...), note: str | None = Form(None),
                 file: UploadFile = File(...), session=Depends(get_session)):
    project = get_project(session, project_id)
    data = await file.read()
    doc, digest, checks = intake.open_upload(data, file.filename or "upload", config.MAX_UPLOAD_MB)
    blocked = intake.status(checks) == "blocked"
    row = SubmittedFile(project_id=project.id, slot=slot, note=note, name=file.filename or "upload", sha256=digest,
                        size=len(data), checks=checks, status="blocked" if blocked else "checking",
                        pages=None if doc is None else len(doc))
    session.add(row)
    session.flush()
    if not blocked:
        row.object_key = f"projects/{project.id}/files/{row.id}.pdf"
        storage.put(row.object_key, data)
        job = Job(project_id=project.id, file_id=row.id, kind="intake")
        session.add(job)
    project.warnings_accepted = False
    session.commit()
    if not blocked:
        jobs.enqueue(job)
    return row


@app.delete("/files/{file_id}", status_code=204)
def delete_file(file_id: str, session=Depends(get_session)):
    row = session.get(SubmittedFile, file_id)
    if row is None:
        raise HTTPException(404, "File not found")
    if row.object_key:
        storage.delete(row.object_key)
    session.delete(row)
    session.commit()


@app.get("/projects/{project_id}/intake", response_model=IntakeReport)
def intake_report(project_id: str, session=Depends(get_session)):
    return report(get_project(session, project_id))


@app.post("/projects/{project_id}/extract", response_model=JobOut, status_code=202)
def extract(project_id: str, session=Depends(get_session)):
    project = get_project(session, project_id)
    result = report(project)
    if not result.can_extract:
        raise HTTPException(409, f"Intake is '{result.status}'. Fix blocked items or accept warnings first.")
    job = Job(project_id=project.id, kind="extraction")
    session.add(job)
    session.commit()
    jobs.enqueue(job)
    return job


@app.get("/jobs/{job_id}", response_model=JobOut)
def read_job(job_id: str, session=Depends(get_session)):
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job
