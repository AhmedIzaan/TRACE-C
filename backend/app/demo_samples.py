"""The sample files of the demo (T10.8): small PDFs whose model answers are already in the cache, so processing them makes no model call.

`config.DEMO_SAMPLES_DIR` holds the PDFs and `manifest.json` (written by scripts/make_demo_samples.py):
    {"samples": [{"file": "oaks-drawings.pdf", "title": "...", "slot": "drawings", "project": "Oaks", "pages": 20,
                  "size": 123, "sha256": "..."}]}
A one-click demo session (`auth.demo_session`) may upload only these files: an upload of anything else is kept as a blocked file with
the reason (app/main.py). The sign-in-free list and download are on when demo logins are on.
"""
import hashlib
import json
from functools import lru_cache

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from pipeline import intake

from . import config

router = APIRouter(prefix="/demo", tags=["demo"])


@lru_cache(maxsize=1)
def _manifest(path, mtime):
    return json.loads(path.read_text(encoding="utf-8")).get("samples", [])


def samples():
    """The sample files, in the manifest's order ([] when there is no manifest)."""
    path = config.DEMO_SAMPLES_DIR / "manifest.json"
    if not path.is_file():
        return []
    return _manifest(path, path.stat().st_mtime)


def is_sample(digest):
    return any(s["sha256"] == digest for s in samples())


def sizes():
    return {s["size"] for s in samples()}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def refused_check():
    """The intake check (app/intake.py shape) of an upload that is not a sample file."""
    return intake.check("blocked", "not_a_sample", "This demo accepts only its sample files. Download one from the list on this page and upload it.")


@router.get("/samples")
def list_samples():
    """The sample files a demo visitor can download and upload (none when demo logins are off)."""
    if not config.DEMO_LOGIN:
        return {"samples": []}
    return {"samples": [{k: s[k] for k in ("file", "title", "slot", "project", "pages", "size")} for s in samples()]}


@router.get("/samples/{name}")
def download_sample(name: str):
    listed = {s["file"] for s in samples()} if config.DEMO_LOGIN else set()
    if name not in listed:
        raise HTTPException(404, "Not found")
    return FileResponse(config.DEMO_SAMPLES_DIR / name, media_type="application/pdf", filename=name)
