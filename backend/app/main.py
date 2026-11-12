"""API: projects (application form), slot uploads with intake checks, intake report, jobs, and the
extracted map (pages, text blocks, search)."""
import re

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.orm import aliased

from pipeline import fact_read, intake

from . import config, jobs, storage
from .db import get_session
from .models import Block, Document, Fact, Job, Link, Page, Project, Region, Section, Sheet, Statement, SubmittedFile
from .schemas import (BlockOut, DocumentOut, FactOut, FileOut, IntakeReport, JobOut, LinkOut, PageDetail, PageOut, ProjectDetail, SectionOut,
                      ProjectIn, ProjectOut, RegionOut, SearchHit, SheetOut, Slot, StatementOut)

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
        row.object_key = storage.file_key(digest)
        if not storage.exists(row.object_key):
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
        shared = session.scalar(select(SubmittedFile.id).where(SubmittedFile.object_key == row.object_key,
                                                               SubmittedFile.id != row.id).limit(1))
        if shared is None:   # the object is shared by every file with the same bytes
            storage.delete(row.object_key)
        storage.delete_prefix(jobs.preview_prefix(row))
    session.delete(row)
    session.commit()


@app.get("/projects/{project_id}/intake", response_model=IntakeReport)
def intake_report(project_id: str, session=Depends(get_session)):
    return report(get_project(session, project_id))


@app.post("/projects/{project_id}/extract", response_model=JobOut, status_code=202)
def extract(project_id: str, steps: list[str] = Query(default=[]), session=Depends(get_session)):
    """Queue extraction. `steps` (repeatable) reruns only those steps; their inputs must exist."""
    project = get_project(session, project_id)
    result = report(project)
    if not result.can_extract:
        raise HTTPException(409, f"Intake is '{result.status}'. Fix blocked items or accept warnings first.")
    unknown = [s for s in steps if s not in jobs.STEP_KEYS]
    if unknown:
        raise HTTPException(422, f"Unknown steps {unknown}; known: {jobs.STEP_KEYS}")
    if steps and "pages" not in steps and not session.scalar(select(Page.id).where(Page.project_id == project.id).limit(1)):
        raise HTTPException(409, "Run the pages step first.")
    job = Job(project_id=project.id, kind="extraction", steps=steps)
    session.add(job)
    session.commit()
    jobs.enqueue(job)
    return job


@app.get("/projects/{project_id}/pages", response_model=list[PageOut])
def list_pages(project_id: str, file_id: str | None = None, session=Depends(get_session)):
    query = select(Page).join(SubmittedFile).where(Page.project_id == project_id)
    if file_id:
        query = query.where(Page.file_id == file_id)
    return session.scalars(query.order_by(SubmittedFile.uploaded_at, Page.number)).all()


@app.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
def list_documents(project_id: str, session=Depends(get_session)):
    """Documents found in each file (step 2), with their parts."""
    get_project(session, project_id)
    rows = session.execute(select(Document, SubmittedFile.name).join(SubmittedFile)
                           .where(Document.project_id == project_id)
                           .order_by(SubmittedFile.uploaded_at, Document.first_page)).all()
    return [DocumentOut(id=d.id, file_id=d.file_id, file_name=name, kind=d.kind, first_page=d.first_page,
                        last_page=d.last_page, title=d.title, firm=d.firm, date=d.date, number=d.number,
                        parts=(d.info or {}).get("parts", []), info=d.info or {}, flags=d.flags or [])
            for d, name in rows]


@app.get("/projects/{project_id}/sheets", response_model=list[SheetOut])
def list_sheets(project_id: str, session=Depends(get_session)):
    """Drawing sheets (step 3) in page order, with what each source said and flags."""
    get_project(session, project_id)
    seals = {}
    for r in session.scalars(select(Region).where(Region.project_id == project_id, Region.kind == "seal")):
        seals.setdefault(r.page_id, r.box)
    rows = session.execute(select(Sheet, Page.number, SubmittedFile.name).join(Page, Sheet.page_id == Page.id)
                           .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Sheet.project_id == project_id)
                           .order_by(SubmittedFile.uploaded_at, Page.number)).all()
    return [SheetOut(id=s.id, page_id=s.page_id, file_name=name, page=n, number=s.number, title=s.title,
                     number_box=s.number_box, title_box=s.title_box, seal=True if s.page_id in seals else None,
                     seal_box=seals.get(s.page_id), sources=s.sources or {}, confidence=s.confidence, flags=s.flags or [])
            for s, n, name in rows]


@app.get("/projects/{project_id}/links", response_model=list[LinkOut])
def list_links(project_id: str, kind: str | None = None, session=Depends(get_session)):
    """Cross-references between sheets and citations of reports (step 3)."""
    get_project(session, project_id)
    to_page = aliased(Page)
    query = (select(Link, Page.number, SubmittedFile.name, to_page.number, Document.file_id)
             .join(Page, Link.page_id == Page.id).join(SubmittedFile, Page.file_id == SubmittedFile.id)
             .outerjoin(to_page, Link.to_page_id == to_page.id).outerjoin(Document, Link.to_document_id == Document.id)
             .where(Link.project_id == project_id))
    if kind:
        query = query.where(Link.kind == kind)
    names = {f.id: f.name for f in session.scalars(select(SubmittedFile).where(SubmittedFile.project_id == project_id))}
    out = []
    for link, n, name, to_n, to_file in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number)).all():
        t = link.target or {}
        out.append(LinkOut(id=link.id, kind=link.kind, file_name=name, page=n, page_id=link.page_id, box=link.box,
                           text=link.text, target=t.get("sheet"), detail=t.get("detail"), parsed=t, to_page=to_n,
                           to_file=names.get(to_file), to_document_id=link.to_document_id, resolved=link.resolved,
                           info=link.info or {}))
    return out


@app.get("/projects/{project_id}/statements", response_model=list[StatementOut])
def list_statements(project_id: str, kind: str | None = None, session=Depends(get_session)):
    """Notes on drawings (step 3) and, later, report recommendations (step 4)."""
    get_project(session, project_id)
    query = (select(Statement, Page.number, SubmittedFile.name).join(Page, Statement.page_id == Page.id)
             .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Statement.project_id == project_id))
    if kind:
        query = query.where(Statement.kind == kind)
    return [StatementOut(id=s.id, kind=s.kind, file_name=name, page=n, page_id=s.page_id, heading=s.heading,
                         number=s.number, text=s.text, box=s.box, info=s.info or {})
            for s, n, name in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number, Statement.id)).all()]


@app.get("/projects/{project_id}/regions", response_model=list[RegionOut])
def list_regions(project_id: str, kind: str | None = None, page_id: str | None = None, session=Depends(get_session)):
    """Regions of drawing sheets (step 3): views with id, title, scale and description; notes blocks,
    tables, legends, images, title blocks, seals."""
    get_project(session, project_id)
    query = (select(Region, Page.number, SubmittedFile.name).join(Page, Region.page_id == Page.id)
             .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Region.project_id == project_id))
    if kind:
        query = query.where(Region.kind == kind)
    if page_id:
        query = query.where(Region.page_id == page_id)
    return [RegionOut(id=r.id, kind=r.kind, file_name=name, page=n, page_id=r.page_id, label=r.label, box=r.box,
                      info=r.info or {})
            for r, n, name in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number, Region.id)).all()]


def _facts(session, project_id, topic=None):
    query = (select(Fact, Page.number, SubmittedFile.name).join(Page, Fact.page_id == Page.id)
             .join(SubmittedFile, Page.file_id == SubmittedFile.id).where(Fact.project_id == project_id))
    if topic:
        query = query.where(Fact.topic == topic)
    return [FactOut(id=f.id, file_name=name, document_id=f.document_id, page=n, page_id=f.page_id, topic=f.topic,
                    value_text=f.value_text, value_num=f.value_num, unit=f.unit, condition=f.condition, quote=f.quote,
                    box=f.box, source=f.source, ok=f.ok, info=f.info or {})
            for f, n, name in session.execute(query.order_by(SubmittedFile.uploaded_at, Page.number, Fact.topic)).all()]


@app.get("/projects/{project_id}/facts", response_model=list[FactOut])
def list_facts(project_id: str, topic: str | None = None, session=Depends(get_session)):
    """Design values (step 5), each with the quote that states it. ok = passed every check."""
    get_project(session, project_id)
    return _facts(session, project_id, topic)


@app.get("/projects/{project_id}/facts/compare")
def compare_facts(project_id: str, session=Depends(get_session)):
    """Drawing values next to each report's values, per topic (rules only): match, matches_latest,
    matches_older, differs, drawing_only, report_only."""
    get_project(session, project_id)
    docs = {d.id: {"kind": d.kind, "date": d.date, "title": d.title}
            for d in session.scalars(select(Document).where(Document.project_id == project_id))}
    facts = [{**f.model_dump(), "doc": f.document_id} for f in _facts(session, project_id) if f.document_id in docs]
    return fact_read.compare(facts, docs)


@app.get("/documents/{document_id}/sections", response_model=list[SectionOut])
def list_sections(document_id: str, session=Depends(get_session)):
    """A report's outline (step 4), in reading order; parent_id gives the tree."""
    last = aliased(Page)
    query = (select(Section, Page.number, last.number).join(Page, Section.page_id == Page.id)
             .join(last, Section.last_page_id == last.id).where(Section.document_id == document_id).order_by(Section.order))
    return [SectionOut(id=s.id, parent_id=s.parent_id, order=s.order, level=s.level, number=s.number, title=s.title,
                       page=n, page_id=s.page_id, last_page=ln, box=s.box, source=s.source)
            for s, n, ln in session.execute(query).all()]


@app.get("/pages/{page_id}", response_model=PageDetail)
def read_page(page_id: str, session=Depends(get_session)):
    page = session.get(Page, page_id)
    if page is None:
        raise HTTPException(404, "Page not found")
    file = session.get(SubmittedFile, page.file_id)
    blocks = session.scalars(select(Block).where(Block.page_id == page_id).order_by(Block.number)).all()
    return PageDetail(**PageOut.model_validate(page).model_dump(), file_name=file.name, slot=file.slot,
                      blocks=[BlockOut.model_validate(b) for b in blocks])


@app.get("/pages/{page_id}/preview")
def page_preview(page_id: str, session=Depends(get_session)):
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
WHERE b.project_id = :project AND b.tsv @@ q AND (CAST(:slot AS text) IS NULL OR f.slot = :slot)
ORDER BY rank DESC LIMIT :limit""")

# Pages where the words match only across blocks (a phrase broken over two text blocks).
SEARCH_PAGES = text("""
SELECT p.id, p.number, p.width, p.height, f.name, f.slot,
       ts_headline('english', p.text, q, 'StartSel=[[, StopSel=]], MaxFragments=2, MaxWords=30, MinWords=10') AS snippet,
       ts_rank_cd(p.tsv, q) AS rank
FROM pages p JOIN files f ON f.id = p.file_id, websearch_to_tsquery('english', :q) q
WHERE p.project_id = :project AND p.tsv @@ q AND (CAST(:slot AS text) IS NULL OR f.slot = :slot)
  AND NOT EXISTS (SELECT 1 FROM blocks b WHERE b.page_id = p.id AND b.tsv @@ q)
ORDER BY rank DESC LIMIT :limit""")


@app.get("/projects/{project_id}/search", response_model=list[SearchHit])
def search(project_id: str, q: str, slot: Slot | None = None, limit: int = 30, session=Depends(get_session)):
    """Full-text search over every page of the project (PDF text, annotations and OCR)."""
    get_project(session, project_id)
    params = {"project": project_id, "q": q, "slot": slot, "limit": min(limit, 200)}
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
def read_job(job_id: str, session=Depends(get_session)):
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job
