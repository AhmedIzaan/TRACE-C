"""Approval and the stamped copy (T7.5, I8, P10, D12): the lead approves; the county's stamp goes on a copy of the drawing sets; the record locks.

**Approving** (`approve`, a lead or admin, `POST /projects/{id}/approve`): the application must be in review, every person's step of the workflow passed (each discipline has signed off) and no comment left
unsent in the round (send the round, or close them). Then, in one transaction: the drawing sets of the version being approved are stamped (a new stored copy of each; **the original is never
changed**, so an engineer's digital signature stays valid), an `approvals` row records who, when, the stamp text and the copies, the state becomes `approved` (a state with no moves: the record
is locked, and the review routes that change things refuse it), the applicant is emailed (`application_approved`), `application.approved` is logged.

**The stamp** is a small box: APPROVED, the county, the record number, the date and the approver. It goes in whichever corner of each sheet has the least on it (text blocks, images and
vector drawings are measured), scaled to the sheet's size. Only drawing sets are stamped; reports and other documents are left as they are. Legal sign-off stays with the county's licensed staff (1.4):
the stamp says who approved it in this system, it is not a professional seal.

Routes (`register`): POST /projects/{id}/approve, GET /projects/{id}/approval, GET /projects/{id}/approval/files/{n} (the stamped PDF). The applicant has the same two reads in `app/applications.py`.
Actions: `application.approve` (county admin, review lead); `comment.read` for the reads.
"""
import hashlib
from datetime import date

import pymupdf
from fastapi import HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from . import activity, notify, rounds, slots, states, storage
from .models import Approval, Comment, Jurisdiction, Project, SubmittedFile, User, Version, now

MAX_PAGES = 600          # a set larger than this is not stamped in the request (it would time out); the lead is told


def stamp_lines(county, record_number, when, approver):
    return ["APPROVED", county, f"Record {record_number}" if record_number else "Record number pending", when.isoformat(), f"by {approver}"]


def _busy(page):
    """Rectangles with something on them: text blocks, images and drawn shapes."""
    rects = [pymupdf.Rect(b[:4]) for b in page.get_text("blocks")]
    rects += [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]
    try:
        rects += [d["rect"] for d in page.get_drawings()[:4000] if d.get("rect") is not None and not d["rect"].is_empty]
    except Exception:           # a page whose drawings cannot be read is measured by its text and images only
        pass
    return rects


def _overlap(box, rects):
    total = 0.0
    for r in rects:
        inter = box & r
        if not inter.is_empty:
            total += inter.get_area()
    return total


def stamp_page(page, lines):
    """Put the stamp in the corner of `page` with the least on it. Returns the rectangle used."""
    frame = page.rect
    fs = max(9.0, min(frame.width, frame.height) / 70)
    pad = fs * 0.6
    width = max(len(x) for x in lines) * fs * 0.58 + 2 * pad
    height = len(lines) * fs * 1.35 + 2 * pad
    margin = fs * 1.2
    corners = [pymupdf.Rect(margin, frame.height - margin - height, margin + width, frame.height - margin),
               pymupdf.Rect(frame.width - margin - width, frame.height - margin - height, frame.width - margin, frame.height - margin),
               pymupdf.Rect(margin, margin, margin + width, margin + height),
               pymupdf.Rect(frame.width - margin - width, margin, frame.width - margin, margin + height)]
    busy = [rect * page.rotation_matrix for rect in _busy(page)]
    box = min(corners, key=lambda c: _overlap(c, busy))
    if not frame.contains(box):
        raise ValueError("The stamp does not fit on the page.")
    to_page = page.derotation_matrix
    stamp_rect = box * to_page
    page.draw_rect(stamp_rect, color=(0.1, 0.1, 0.1), fill=(1, 1, 1), width=1.2, overlay=True)
    top = box.y0 + pad
    for n, line in enumerate(lines):
        point = pymupdf.Point(box.x0 + pad, top + fs * (1.05 + 1.35 * n)) * to_page
        if page.insert_text(point, line, fontsize=fs * (1.2 if n == 0 else 1.0), fontname="hebo" if n == 0 else "helv",
                            rotate=page.rotation, color=(0.1, 0.1, 0.1), overlay=True) != 1:
            raise ValueError("The stamp text could not be placed on the page.")
    return stamp_rect


def stamped_copy(data, lines):
    """(bytes, pages) of `data` (a PDF) with the stamp on every page. The input bytes are not touched."""
    stamp_rects = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            try:
                stamp_rects.append(stamp_page(page, lines))
            except ValueError as error:
                raise ValueError(f"Page {page.number + 1}: {error}") from error
        out = doc.tobytes(garbage=3, deflate=True)
    with pymupdf.open(stream=out, filetype="pdf") as stamped:
        if len(stamped) != len(stamp_rects):
            raise ValueError("The stamped copy has a different page count.")
        for page, rect in zip(stamped, stamp_rects):
            if not page.search_for(lines[0], clip=rect) or not page.search_for(lines[2], clip=rect):
                raise ValueError(f"Page {page.number + 1}: the approval stamp could not be verified inside its box.")
    return out, len(stamp_rects)


def blockers(session, project):
    """What stops an approval now, as sentences."""
    out = []
    open_ = rounds.open_steps(session, project.id)
    if open_:
        out.append("Every discipline has to pass first. Still open: " + ", ".join(open_) + ".")
    unsent = session.scalar(select(Comment.id).where(Comment.project_id == project.id, Comment.kind == "comment", Comment.released_at.is_(None),
                                                     Comment.deleted_at.is_(None), Comment.resolved_at.is_(None)).limit(1))
    if unsent:
        out.append("There are comments that have not been sent. Send the round, or close them.")
    return out


def approve(session, who, project):
    """Approve the application. Returns the Approval row (not committed)."""
    if project.state != "in_review":
        raise HTTPException(409, "Only an application in review can be approved.")
    problems = blockers(session, project)
    if problems:
        raise HTTPException(409, {"message": "This application cannot be approved yet.", "problems": problems})
    version = session.scalars(select(Version).where(Version.project_id == project.id).order_by(Version.number.desc())).first()
    county = session.get(Jurisdiction, project.jurisdiction_id)
    approver = session.get(User, who.user.id)
    when = date.today()
    lines = stamp_lines(county.name, project.record_number, when, approver.name)
    drawing_slots = {s["key"] for s in slots.slots_for(session, project) if s["kind"] == "drawings"}
    files = [f for f in session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version.id).order_by(SubmittedFile.uploaded_at)).all()
             if f.slot in drawing_slots and f.status in ("ok", "warnings") and f.object_key]
    if not files:
        raise HTTPException(422, "There is no drawing set to stamp.")
    if sum(f.pages or 0 for f in files) > MAX_PAGES:
        raise HTTPException(413, f"The drawing sets have over {MAX_PAGES} pages: they are too large to stamp here.")
    copies = []
    for n, f in enumerate(files):
        try:
            data, pages = stamped_copy(storage.get(f.object_key), lines)
        except ValueError as error:
            raise HTTPException(422, f"Could not stamp {f.name}. {error}") from error
        key = f"stamped/{project.id}/v{version.number}/{n}-{hashlib.sha256(f.sha256.encode()).hexdigest()[:12]}.pdf"
        storage.put(key, data)
        copies.append({"n": n, "name": f.name, "slot": f.slot, "key": key, "sha256": hashlib.sha256(data).hexdigest(), "pages": pages, "size": len(data), "original_sha256": f.sha256})
    row = Approval(project_id=project.id, version_id=version.id, approved_by=who.user.id, stamp={"lines": lines, "date": when.isoformat()}, files=copies)
    session.add(row)
    session.flush()
    states.move(session, who, project, "approved", version=version.number)
    notify.applicant(session, project, "application_approved")
    activity.record(session, who, "application.approved", project_id=project.id, version_id=version.id, target=("project", project.id),
                    payload={"record_number": project.record_number, "version": version.number, "stamped": len(copies), "pages": sum(c["pages"] for c in copies)})
    return row


def shown(row, names=None):
    return {"approved_at": row.approved_at, "approved_by_name": (names or {}).get(row.approved_by), "stamp": row.stamp, "version_id": row.version_id,
            "files": [{"n": f["n"], "name": f["name"], "pages": f["pages"], "size": f["size"]} for f in row.files]}


def download(session, project_id, n):
    """The stamped PDF number `n` of the application's approval, as a response."""
    row = session.scalar(select(Approval).where(Approval.project_id == project_id))
    copy = next((f for f in row.files if f["n"] == n), None) if row else None
    if copy is None:
        raise HTTPException(404, "Not found")
    name = copy["name"].rsplit(".", 1)[0].replace('"', "") + " (approved).pdf"
    return Response(storage.get(copy["key"]), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})


def register(app, need, get_session):
    from fastapi import Depends

    @app.post("/projects/{project_id}/approve", status_code=201)
    def approve_application(project_id: str, who=Depends(need("application.approve")), session=Depends(get_session)):
        """Approve the application and stamp a copy of its drawing sets. Only a lead or admin."""
        project = session.get(Project, project_id)
        row = approve(session, who, project)
        session.commit()
        return shown(row, {who.user.id: who.user.name})

    @app.get("/projects/{project_id}/approval")
    def read_approval(project_id: str, who=Depends(need("comment.read")), session=Depends(get_session)):
        """The approval (who, when, the stamp, the stamped files), or null."""
        row = session.scalar(select(Approval).where(Approval.project_id == project_id))
        if row is None:
            return None
        return shown(row, dict(session.execute(select(User.id, User.name).where(User.id == row.approved_by)).all()))

    @app.get("/projects/{project_id}/approval/files/{n}")
    def approval_file(project_id: str, n: int, who=Depends(need("comment.read")), session=Depends(get_session)):
        return download(session, project_id, n)

    @app.get("/projects/{project_id}/approval/check")
    def approval_check(project_id: str, who=Depends(need("comment.read")), session=Depends(get_session)):
        """What would stop an approval now (empty list: nothing)."""
        project = session.get(Project, project_id)
        return {"state": project.state, "problems": blockers(session, project) if project.state == "in_review" else []}
