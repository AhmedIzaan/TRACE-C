"""Background jobs, run by the RQ worker. Each job row records its status, step and progress."""
import time
import traceback

from redis import Redis
from rq import Queue

from pipeline import intake

from . import config, storage
from .db import Session
from .models import Job, SubmittedFile, now

EXTRACTION_STEPS = ["Ingest pages", "Classify documents", "Build map", "Key values", "Coverage and gaps", "Project brief"]


def enqueue(job):
    Queue(job.kind, connection=Redis.from_url(config.REDIS_URL)).enqueue(f"app.jobs.run_{job.kind}", job.id, job_timeout=3600)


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


def run_extraction(job_id):
    """A0 placeholder: walks the extraction steps so the progress display can be built and tested."""
    def body(session, job):
        for n, step in enumerate(EXTRACTION_STEPS):
            _update(session, job, step=step, progress=n / len(EXTRACTION_STEPS))
            time.sleep(1)
    _run(job_id, body)
