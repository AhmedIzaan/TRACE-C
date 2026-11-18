"""What changed between two versions of an application (T7.3, I7): files by content hash, drawing sheets by sheet number and the text on the page.

    GET /projects/{id}/versions/compare?from=1&to=2      (action `extraction.read`: county staff, support, outside reviewers; not the applicant)

**Files** are matched by slot and name: `unchanged` (same hash), `changed` (same slot and name, another hash), `added`, `removed`. **Sheets** are matched by sheet number (a sheet the
title block did not give a number is matched by its file name and page); a sheet is `unchanged` when the text on its page is the same after whitespace and case are ignored,
`changed` when it is not (with what moved: title, revision, date, and how many words were added or removed), `added` or `removed`. A version whose extraction has not run has no
sheets yet (`sheets_ready` false): its files still compare. Nothing here is a finding; it points the reviewer at what to look at again.
"""
import hashlib
import re

from fastapi import HTTPException
from sqlalchemy import select

from .models import Page, Sheet, SubmittedFile, Version

WORD = re.compile(r"\w+")


def _version(session, project_id, number):
    v = session.scalar(select(Version).where(Version.project_id == project_id, Version.number == number))
    if v is None:
        raise HTTPException(404, f"Version {number} not found")
    return v


def _digest(text):
    return hashlib.sha256(" ".join(WORD.findall((text or "").lower())).encode("utf-8")).hexdigest()


def files_of(session, version):
    return {(f.slot, f.name): f for f in session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version.id)).all() if f.status != "blocked"}


def sheets_of(session, version):
    """{key: row} for the version's sheets: the sheet number, else "file name, page n"."""
    out = {}
    rows = session.execute(select(Sheet, Page, SubmittedFile.name).join(Page, Page.id == Sheet.page_id).join(SubmittedFile, SubmittedFile.id == Page.file_id)
                           .where(Sheet.version_id == version.id)).all()
    for sheet, page, file_name in rows:
        key = (sheet.number or "").strip().upper() or f"{file_name}, page {page.number}"
        out[key] = {"key": key, "number": sheet.number, "title": sheet.title, "revision": sheet.revision, "date": sheet.date, "page_id": page.id,
                    "file": file_name, "page": page.number, "digest": _digest(page.text), "words": WORD.findall((page.text or "").lower())}
    return out


def compare(session, project_id, frm, to):
    a, b = _version(session, project_id, frm), _version(session, project_id, to)
    if a.number == b.number:
        raise HTTPException(422, "Pick two different versions.")
    fa, fb = files_of(session, a), files_of(session, b)
    files = []
    for key in sorted(set(fa) | set(fb)):
        old, new = fa.get(key), fb.get(key)
        status = "added" if old is None else "removed" if new is None else "unchanged" if old.sha256 == new.sha256 else "changed"
        files.append({"slot": key[0], "name": key[1], "status": status, "pages_from": old.pages if old else None, "pages_to": new.pages if new else None})
    sa, sb = sheets_of(session, a), sheets_of(session, b)
    ready = bool(sa) and bool(sb)
    sheets = []
    if ready:
        for key in sorted(set(sa) | set(sb), key=lambda k: (k.upper())):
            old, new = sa.get(key), sb.get(key)
            if old is None:
                sheets.append({"key": key, "status": "added", "title": new["title"], "page_id_to": new["page_id"]})
            elif new is None:
                sheets.append({"key": key, "status": "removed", "title": old["title"], "page_id_from": old["page_id"]})
            else:
                same = old["digest"] == new["digest"]
                moved = [k for k in ("title", "revision", "date") if (old[k] or "") != (new[k] or "")]
                gone, came = len(set(old["words"]) - set(new["words"])), len(set(new["words"]) - set(old["words"]))
                sheets.append({"key": key, "status": "unchanged" if same else "changed", "title": new["title"], "page_id_from": old["page_id"], "page_id_to": new["page_id"],
                               "moved": moved, "words_removed": gone, "words_added": came})

    def count(rows):
        out = {"unchanged": 0, "changed": 0, "added": 0, "removed": 0}
        for r in rows:
            out[r["status"]] += 1
        return out
    return {"from": a.number, "to": b.number, "sheets_ready": ready, "files": files, "sheets": sheets, "summary": {"files": count(files), "sheets": count(sheets)}}


def register(app, need, get_session):
    from fastapi import Depends, Query

    @app.get("/projects/{project_id}/versions/compare")
    def compare_versions(project_id: str, frm: int = Query(alias="from", ge=1), to: int = Query(ge=1), who=Depends(need("extraction.read")), session=Depends(get_session)):
        """What changed from version `from` to version `to`: files by hash, sheets by number and page text."""
        return compare(session, project_id, frm, to)
