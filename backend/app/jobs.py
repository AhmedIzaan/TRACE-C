"""Background jobs, run by the RQ worker. Each job row records its status, step, progress and a
summary per step (counts, seconds, notes) so a reviewer can see what was done and what was not."""
import time
import traceback

import pymupdf
from redis import Redis
from rq import Queue
from sqlalchemy import delete, insert

from pipeline import ingest, intake

from . import config, storage
from .db import Session
from .models import Block, Job, Page, Project, SubmittedFile, now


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
    files = [f for f in project.files if f.object_key and f.status != "blocked"]
    total = sum(f.pages or 0 for f in files) or 1
    session.execute(delete(Page).where(Page.project_id == project.id))
    session.commit()
    done, start = 0, time.time()
    summary = {"files": len(files), "pages": 0, "ocr_full": 0, "ocr_images": 0, "ocr_words": 0,
               "ocr_dropped_lines": 0, "blocks": 0, "pages_with_notes": 0, "ocr_available": ingest.ocr_available()}
    for file in files:
        storage.delete_prefix(preview_prefix(file))
        doc = pymupdf.open(stream=storage.get(file.object_key), filetype="pdf")
        for result in ingest.read_document(doc):
            jpg, width, height = ingest.preview(doc[result["number"] - 1])
            key = f"{preview_prefix(file)}{result['number']}.jpg"
            storage.put(key, jpg, "image/jpeg")
            page = Page(project_id=project.id, file_id=file.id, number=result["number"], width=result["width"],
                        height=result["height"], rotation=result["rotation"], pdf_words=result["pdf_words"],
                        ocr=result["ocr"], ocr_words=result["ocr_words"], image_cover=result["image_cover"],
                        preview_key=key, preview_width=width, preview_height=height, text=result["text"],
                        notes=result["notes"])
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
            summary["ocr_images"] += result["ocr"] == "images"
            summary["ocr_words"] += result["ocr_words"]
            summary["ocr_dropped_lines"] += result["ocr_dropped_lines"]
            summary["blocks"] += len(result["blocks"])
            summary["pages_with_notes"] += bool(result["notes"])
            job.step = f"Pages, text and OCR: {file.name} page {result['number']} of {len(doc)}"
            job.progress = share[0] + (share[1] - share[0]) * done / total
            session.commit()
    summary["seconds"] = round(time.time() - start)
    return summary


# Steps of the extraction job, in order (PHASE_A_SPEC §4). Later steps are added here as they are built.
STEPS = [("pages", "Pages, text and OCR", step_pages)]


def run_extraction(job_id):
    def body(session, job):
        project = session.get(Project, job.project_id)
        summary = {}
        for n, (key, label, step) in enumerate(STEPS):
            _update(session, job, step=label)
            summary[key] = step(session, job, project, (n / len(STEPS), (n + 1) / len(STEPS)))
            job.summary = dict(summary)
            session.commit()
    _run(job_id, body)
