"""Background jobs, run by the RQ worker. Each job row records its status, step, progress and a
summary per step (counts, seconds, notes) so a reviewer can see what was done and what was not."""
import os
import time
import traceback

import pymupdf
from redis import Redis
from rq import Queue
from sqlalchemy import delete, insert, select, update

from pipeline import doctype, ingest, intake, report_structure, sheet_structure, sheet_vision

from . import config, storage
from .db import Session
from .models import Block, Document, Job, Link, Page, Project, Region, Section, Sheet, Statement, SubmittedFile, now


def enqueue(job):
    Queue(job.kind, connection=Redis.from_url(config.REDIS_URL)).enqueue(f"app.jobs.run_{job.kind}", job.id, job_timeout=6 * 3600)


def _update(session, job, **fields):
    for key, value in fields.items():
        setattr(job, key, value)
    session.commit()


def _run(job_id, body):
    with Session() as session:
        job = session.get(Job, job_id)
        _update(session, job, status="running", started_at=now(), progress=0.0)
        try:
            body(session, job)
            _update(session, job, status="done", progress=1.0, step=None, finished_at=now())
        except Exception as error:
            session.rollback()
            _update(session, job, status="failed", error="".join(traceback.format_exception_only(error)).strip(), finished_at=now())
            raise


def run_intake(job_id):
    """Deeper checks on one stored file: text layer, page sizes, bookmarks, sheet numbers, seals."""
    def body(session, job):
        file = session.get(SubmittedFile, job.file_id)
        _update(session, job, step="Reading file")
        doc, _, _ = intake.open_upload(storage.get(file.object_key), file.name, config.MAX_UPLOAD_MB)
        _update(session, job, step="Checking pages", progress=0.3)
        info = intake.profile(doc)
        checks = [c for c in file.checks if c["level"] == "blocked"] + intake.file_checks(doc, file.slot, info)
        file.info, file.pages, file.checks, file.status = info, info["pages"], checks, intake.status(checks)
        session.commit()
    _run(job_id, body)


def preview_prefix(file):
    return f"projects/{file.project_id}/previews/{file.id}/"


def step_pages(session, job, project, share):
    """Step 1: pages, text blocks, OCR, previews. Replaces any earlier pages of the project."""
    files = stored_files(project)
    total = sum(f.pages or 0 for f in files) or 1
    session.execute(delete(Page).where(Page.project_id == project.id))
    session.commit()
    done, start = 0, time.time()
    summary = {"files": len(files), "pages": 0, "ocr_full": 0, "ocr_words": 0,
               "ocr_dropped_lines": 0, "unread_areas": 0, "pages_with_unread": 0, "blocks": 0, "pages_with_notes": 0, "ocr_available": ingest.ocr_available()}
    for file in files:
        storage.delete_prefix(preview_prefix(file))
        doc = pymupdf.open(stream=storage.get(file.object_key), filetype="pdf")
        # Bookmarks (level, title, 1-based page) are kept for steps 2-4.
        file.info = {**(file.info or {}), "outline": [[lvl, " ".join(title.split()), pg] for lvl, title, pg in doc.get_toc()]}
        for result in ingest.read_document(doc):
            jpg, width, height = ingest.preview(doc[result["number"] - 1])
            key = f"{preview_prefix(file)}{result['number']}.jpg"
            storage.put(key, jpg, "image/jpeg")
            page = Page(project_id=project.id, file_id=file.id, number=result["number"], width=result["width"],
                        height=result["height"], rotation=result["rotation"], pdf_words=result["pdf_words"],
                        ocr=result["ocr"], ocr_words=result["ocr_words"], image_cover=result["image_cover"],
                        preview_key=key, preview_width=width, preview_height=height, text=result["text"],
                        notes=result["notes"], unread=result["unread"])
            session.add(page)
            session.flush()
            if result["blocks"]:
                session.execute(insert(Block), [
                    {"project_id": project.id, "page_id": page.id, "number": b["number"], "source": b["source"],
                     "text": b["text"], "x0": b["box"][0], "y0": b["box"][1], "x1": b["box"][2], "y1": b["box"][3],
                     "size": b["size"], "lines": b["lines"]} for b in result["blocks"]])
            done += 1
            summary["pages"] += 1
            summary["ocr_full"] += result["ocr"] == "full"
            summary["unread_areas"] += len(result["unread"])
            summary["pages_with_unread"] += bool(result["unread"])
            summary["ocr_words"] += result["ocr_words"]
            summary["ocr_dropped_lines"] += result["ocr_dropped_lines"]
            summary["blocks"] += len(result["blocks"])
            summary["pages_with_notes"] += bool(result["notes"])
            job.step = f"Pages, text and OCR: {file.name} page {result['number']} of {len(doc)}"
            job.progress = share[0] + (share[1] - share[0]) * done / total
            session.commit()
    summary["seconds"] = round(time.time() - start)
    return summary


def stored_files(project):
    return [f for f in project.files if f.object_key and f.status != "blocked"]


def load_pages(session, file):
    """A file's stored pages as the plain dicts the structure steps read (step 1 output)."""
    pages = session.scalars(select(Page).where(Page.file_id == file.id).order_by(Page.number)).all()
    blocks = {}
    for b in session.scalars(select(Block).join(Page).where(Page.file_id == file.id).order_by(Block.number)):
        blocks.setdefault(b.page_id, []).append({"source": b.source, "lines": b.lines})
    return [{"id": p.id, "number": p.number, "width": p.width, "height": p.height, "ocr": p.ocr,
             "blocks": blocks.get(p.id, [])} for p in pages]


def step_documents(session, job, project, share):
    """Step 2: documents in each file (drawing set, report) and the parts of each report."""
    session.execute(delete(Document).where(Document.project_id == project.id))
    summary = {"documents": 0, "kinds": {}, "parts": 0, "flags": 0}
    for file in stored_files(project):
        for found in doctype.documents(load_pages(session, file), file.slot):
            doc = Document(project_id=project.id, file_id=file.id, **found)
            session.add(doc)
            session.flush()
            session.execute(update(Page).where(Page.file_id == file.id, Page.number >= doc.first_page,
                                               Page.number <= doc.last_page).values(document_id=doc.id))
            summary["documents"] += 1
            summary["kinds"][doc.kind] = summary["kinds"].get(doc.kind, 0) + 1
            summary["parts"] += len(found["info"].get("parts", []))
            summary["flags"] += len(found["flags"])
    session.commit()
    return summary


def _gemini():
    """The vision reader when switched on (GEMINI_VISION=1 and the key file mounted), else None."""
    if os.environ.get("GEMINI_VISION") != "1":
        return None
    from pipeline.gemini import Gemini
    return Gemini()


def step_sheets(session, job, project, share):
    """Step 3: each drawing sheet's number, title and seal; cross-references; notes; report citations."""
    for model in (Sheet, Link, Statement, Region):
        query = delete(model).where(model.project_id == project.id)
        if model in (Statement, Region, Link):
            query = query.where(model.step == "sheets")
        session.execute(query)
    docs = session.scalars(select(Document).where(Document.project_id == project.id)).all()
    reports = [{"key": d.id, "firm": d.firm, "date": d.date, "number": d.number, "kind": d.kind}
               for d in docs if d.kind != "drawing_set"]
    summary = {"sheets": 0, "confidence": {}, "flagged": 0, "references": 0, "resolved": 0, "notes": 0,
               "inferred_notes": 0, "citations": 0, "cited_found": 0, "seals": 0}
    for file in stored_files(project):
        sets = [d for d in docs if d.file_id == file.id and d.kind == "drawing_set"]
        if not sets:
            continue
        all_pages = load_pages(session, file)
        outline = (file.info or {}).get("outline") or []
        gemini = _gemini()
        pdf = pymupdf.open(stream=storage.get(file.object_key), filetype="pdf") if gemini else None
        for doc in sets:
            pages = [p for p in all_pages if doc.first_page <= p["number"] <= doc.last_page]
            ids = {p["number"]: p["id"] for p in pages}
            sheet_list = sheet_structure.sheets(pages, outline)
            found_seals = {p["number"]: sheet_structure.seals(p) for p in pages}
            vision = {}
            if gemini:  # what the text left open goes to a vision read (cached; see pipeline/sheet_vision.py)
                ask = sheet_vision.wanted(sheet_list, {n for n, f in found_seals.items() if f})
                vision = sheet_vision.read_title_blocks(gemini, pdf, ask, tag=file.name)
                summary["vision_sheets"] = summary.get("vision_sheets", 0) + len(ask)
                for s in sheet_list:
                    if s["page"] in ask:
                        sheet_vision.merge_sheet(s, vision.get(s["page"]))
            for s in sheet_list:
                session.add(Sheet(project_id=project.id, page_id=ids[s["page"]], document_id=doc.id, number=s["number"],
                                  title=s["title"], number_box=s["number_box"], title_box=s["title_box"],
                                  sources=s["sources"], confidence=s["confidence"], flags=s["flags"]))
                summary["sheets"] += 1
                summary["confidence"][s["confidence"]] = summary["confidence"].get(s["confidence"], 0) + 1
                summary["flagged"] += bool(s["flags"])
            for p in pages:
                for seal in found_seals[p["number"]]:
                    session.add(Region(project_id=project.id, page_id=p["id"], kind="seal", box=seal["box"],
                                       label="seal", info={"found_by": "ring letters", "chars": seal["chars"]}, step="sheets"))
                    summary["seals"] += 1
                if not found_seals[p["number"]] and (vision.get(p["number"]) or {}).get("seal"):
                    session.add(Region(project_id=project.id, page_id=p["id"], kind="seal", box=None, label="seal",
                                       info={"found_by": "vision"}, step="sheets"))
                    summary["seals"] += 1
            for r in sheet_structure.references(pages, sheet_list):
                session.add(Link(project_id=project.id, kind="reference", page_id=ids[r["page"]], box=r["box"], text=r["text"],
                                 target={"sheet": r["sheet"], "detail": r["detail"]},
                                 to_page_id=ids.get(r["to_page"]), resolved=r["resolved"], info={"drawn_as": r["kind"]},
                                 step="sheets"))
                summary["references"] += 1
                summary["resolved"] += r["resolved"]
            notes = sheet_structure.notes(pages)
            if gemini:
                for page_no in sorted({n["page"] for n in notes if n.get("inferred")}):
                    read = sheet_vision.read_note_labels(gemini, pdf, page_no, tag=file.name)
                    page = next(p for p in pages if p["number"] == page_no)
                    relabelled, added = sheet_vision.apply_note_read(notes, page, read)
                    summary["notes_relabelled_by_vision"] = summary.get("notes_relabelled_by_vision", 0) + relabelled
                    summary["notes_added_by_vision"] = summary.get("notes_added_by_vision", 0) + added
            for n in notes:
                session.add(Statement(project_id=project.id, page_id=ids[n["page"]], document_id=doc.id, kind="note",
                                      heading=n["heading"], number=n["number"], text=n["text"], box=n["box"],
                                      info={k: n[k] for k in ("inferred", "labels_by") if n.get(k)}, step="sheets"))
                summary["notes"] += 1
                summary["inferred_notes"] += bool(n.get("inferred"))
            for c in sheet_structure.citations(sheet_structure.cited_paragraphs(pages, notes), reports):
                session.add(Link(project_id=project.id, kind="cites", page_id=ids[c["page"]], box=c["box"], text=c["text"],
                                 target=c["target"], to_document_id=c["to_report"], resolved=c["resolved"], step="sheets"))
                summary["citations"] += 1
                summary["cited_found"] += c["resolved"]
    session.commit()
    return summary


# Steps of the extraction job, in order (PHASE_A_SPEC §4). Later steps are added here as they are built.
def step_reports(session, job, project, share):
    """Step 4: each report's sections (numbered or styled headings) and the other reports it cites."""
    session.execute(delete(Section).where(Section.project_id == project.id))
    session.execute(delete(Link).where(Link.project_id == project.id, Link.step == "reports"))
    docs = session.scalars(select(Document).where(Document.project_id == project.id)).all()
    summary = {"reports": 0, "sections": 0, "citations": 0, "cited_found": 0}
    for file in stored_files(project):
        reports = [d for d in docs if d.file_id == file.id and d.kind != "drawing_set"]
        if not reports:
            continue
        all_pages = load_pages(session, file)
        for doc in reports:
            pages = [p for p in all_pages if doc.first_page <= p["number"] <= doc.last_page]
            ids = {p["number"]: p["id"] for p in pages}
            secs = report_structure.sections(pages, (doc.info or {}).get("parts") or [])
            parents = []   # (level, Section) of the open headings
            for i, s in enumerate(secs):
                while parents and parents[-1][0] >= s["level"]:
                    parents.pop()
                row = Section(project_id=project.id, document_id=doc.id, parent_id=parents[-1][1].id if parents else None,
                              order=i, level=s["level"], number=s["number"], title=s["title"], page_id=ids[s["page"]],
                              last_page_id=ids[s["last_page"]], box=s["box"], source="heading")
                session.add(row)
                session.flush()
                parents.append((s["level"], row))
            others = [{"key": d.id, "firm": d.firm, "date": d.date, "number": d.number, "kind": d.kind}
                      for d in docs if d.kind != "drawing_set" and d.id != doc.id]
            for c in report_structure.citations(pages, secs, others):
                session.add(Link(project_id=project.id, kind="cites", page_id=ids[c["page"]], box=c["box"], text=c["text"],
                                 target=c["target"], to_document_id=c["to_report"], resolved=c["resolved"], step="reports"))
                summary["citations"] += 1
                summary["cited_found"] += c["resolved"]
            summary["reports"] += 1
            summary["sections"] += len(secs)
    session.commit()
    return summary


STEPS = [("pages", "Pages, text and OCR", step_pages),
         ("documents", "Documents and parts", step_documents),
         ("sheets", "Sheets, references and notes", step_sheets),
         ("reports", "Report sections and citations", step_reports)]


STEP_KEYS = [key for key, _, _ in STEPS]


def run_extraction(job_id):
    """Run the asked steps in order (all when none were asked). Each step replaces only its own rows,
    so a later step can be rerun without repeating OCR."""
    def body(session, job):
        project = session.get(Project, job.project_id)
        chosen = [s for s in STEPS if not job.steps or s[0] in job.steps]
        summary = {}
        for n, (key, label, step) in enumerate(chosen):
            _update(session, job, step=label)
            summary[key] = step(session, job, project, (n / len(chosen), (n + 1) / len(chosen)))
            job.summary = dict(summary)
            session.commit()
    _run(job_id, body)
