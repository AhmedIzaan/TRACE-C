"""The corrections report (T7.1, A6, I5): a PDF of the comments a county released in one round, to forward to the applicant's team.

Built when the round is released (`rounds.release`) and kept: the comments of a released round are fixed, so the report is too. Letter size, the county's name and the record number at
the top, then the comments grouped by discipline (the discipline of the finding behind a comment; hand-written comments go under "General"), numbered through the report. Each comment
has its wording, where it is (sheet and page), the code section it cites, and a picture of the place: the evidence box cut from the page of the applicant's own file, with some room round it.
Internal notes, withdrawn and closed comments are never in it. Every page ends with the record number and "Page n of N".

**Letterhead** (T7.1): page 1 starts with the county's identity as it sets it in County settings (T2.7): its logo, its display name, address, phone and email, and a rule in its colour; the footer names
the county as it presents itself. The report is built once at release and kept, so it keeps the letterhead of that day. With no branding it is the county's name alone, as before; a logo that cannot be read
is skipped and logged.

Routes (`register`): GET /projects/{id}/rounds/{n}/report (staff). The applicant's twin is in `app/applications.py`. Action: `comment.read`.
"""
import html
import io
import logging

import pymupdf
from fastapi import HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from . import county_settings, storage
from .models import Comment, Finding, Jurisdiction, Page, PermitType, Project, Round, Sheet, SubmittedFile

log = logging.getLogger("corrections_report")

MAX_COMMENTS = 300
LOGO_HEIGHT = 46             # points; the logo is scaled to this height (and to at most LOGO_MAX_WIDTH), never stretched
LOGO_MAX_WIDTH = 150
CROP_WIDTH = 300             # points on the report page
CSS = """
body { font-family: sans-serif; font-size: 10.5pt; color: #161616; }
h1 { font-size: 20pt; margin: 0 0 4pt 0; }
h2 { font-size: 13pt; margin: 18pt 0 6pt 0; border-bottom: 1pt solid #8d8d8d; padding-bottom: 2pt; }
.meta { color: #525252; margin: 0 0 3pt 0; }
.item { margin: 0 0 12pt 0; }
.num { font-weight: bold; }
.where { color: #525252; font-size: 9.5pt; margin: 2pt 0; }
.code { font-size: 9.5pt; margin: 2pt 0; }
"""


def _crop(session, comment):
    """PNG bytes of the first piece of evidence with a box, cut from the applicant's file; None when there is none or it cannot be read."""
    for e in comment.evidence or []:
        if not e.get("page_id") or not e.get("box") or len(e["box"]) != 4:
            continue
        page = session.get(Page, e["page_id"])
        file = session.get(SubmittedFile, page.file_id) if page else None
        if page is None or file is None or not file.object_key:
            continue
        try:
            doc = pymupdf.open(stream=storage.get(file.object_key), filetype="pdf")
            try:
                pdf_page = doc[page.number - 1]
                x0, y0, x1, y1 = e["box"]
                pad = max(24.0, 0.6 * max(x1 - x0, y1 - y0))
                clip = pymupdf.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad) & pdf_page.rect
                if clip.is_empty or clip.width < 4 or clip.height < 4:
                    continue
                pix = pdf_page.get_pixmap(clip=clip, dpi=130)
                return pix.tobytes("png")
            finally:
                doc.close()
        except Exception:
            log.exception("could not cut the evidence of comment %s", comment.id)
            continue
    return None


def _where(session, comment):
    for e in comment.evidence or []:
        page = session.get(Page, e.get("page_id")) if e.get("page_id") else None
        if page is None:
            continue
        sheet = session.scalar(select(Sheet.number).where(Sheet.page_id == page.id))
        name = sheet or session.scalar(select(SubmittedFile.name).where(SubmittedFile.id == page.file_id))
        return f"{name}, page {page.number}" if name else f"Page {page.number}"
    return None


def _discipline(session, comment):
    if not comment.finding_agent:
        return "General"
    found = session.scalar(select(Finding.discipline).where(Finding.project_id == comment.project_id, Finding.agent == comment.finding_agent,
                                                            Finding.fingerprint == comment.finding_fingerprint).limit(1))
    return (found or "general").replace("_", " ").capitalize()


def _colour(value):
    """A `#rrggbb` colour for the rule under the letterhead; the report's grey when the county set none or it is not one."""
    ok = isinstance(value, str) and len(value) == 7 and value[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in value[1:])
    return value if ok else "#8d8d8d"


def letterhead(session, county, archive):
    """`(html, display name)`: the letterhead block for page 1 and the name the footer uses. The logo is added to `archive` as `logo`."""
    branding = (county_settings.content_now(session).get("branding") or {})
    name = branding.get("display_name") or county.name
    lines = [x for x in (branding.get("address"), branding.get("contact_phone"), branding.get("contact_email")) if x]
    logo = ""
    mark = branding.get("logo") or {}
    if mark.get("sha256"):
        try:
            data = storage.get(county_settings.logo_key(county.id, mark["sha256"]))
            pix = pymupdf.Pixmap(data)
            height = LOGO_HEIGHT
            width = round(pix.width * height / pix.height) if pix.height else height
            if width > LOGO_MAX_WIDTH:
                width, height = LOGO_MAX_WIDTH, round(pix.height * LOGO_MAX_WIDTH / pix.width)
            archive.add(data, "logo")
            logo = f"<td style='width:{width + 14}pt;vertical-align:middle'><img src='logo' width='{width}' height='{height}'></td>"
        except Exception:
            log.warning("the county's logo could not be put in the corrections report", exc_info=True)
    colour = _colour(branding.get("primary_color"))
    head = (f"<table style='width:100%;border-bottom:2pt solid {colour};margin-bottom:10pt'><tr>{logo}<td style='vertical-align:middle;padding-bottom:6pt'>"
            f"<p style='font-size:15pt;margin:0 0 2pt 0'><b>{html.escape(name)}</b></p>"
            + "".join(f"<p class='meta' style='margin:0'>{html.escape(x)}</p>" for x in lines) + "</td></tr></table>")
    return head, name


def build(session, project, round_row):
    """The report as PDF bytes."""
    comments = session.scalars(select(Comment).where(Comment.project_id == project.id, Comment.round == round_row.number, Comment.kind == "comment",
                                                     Comment.released_at.is_not(None), Comment.deleted_at.is_(None), Comment.resolved_at.is_(None))
                               .order_by(Comment.created_at, Comment.id).limit(MAX_COMMENTS)).all()
    county = session.get(Jurisdiction, project.jurisdiction_id)
    permit = session.get(PermitType, project.permit_type_id) if project.permit_type_id else None
    groups = {}
    for c in comments:
        groups.setdefault(_discipline(session, c), []).append(c)
    order = sorted(groups, key=lambda g: (g == "General", g))
    archive = pymupdf.Archive()
    head, county_name = letterhead(session, county, archive)
    body = [head, f"<h1>Corrections report</h1>",
            f"<p class='meta'>Record number {html.escape(project.record_number or 'not assigned')} · {html.escape(permit.name if permit else project.name)}</p>",
            f"<p class='meta'>Round {round_row.number} · released {round_row.released_at.date().isoformat()} · {len(comments)} comment{'s' if len(comments) != 1 else ''}</p>"]
    number = 0
    for g in order:
        body.append(f"<h2>{html.escape(g)}</h2>")
        for c in groups[g]:
            number += 1
            parts = [f"<div class='item'><p><span class='num'>{number}.</span> {html.escape(c.body).replace(chr(10), '<br>')}</p>"]
            where = _where(session, c)
            if where:
                parts.append(f"<p class='where'>{html.escape(where)}</p>")
            cr = c.code_ref or {}
            code = " ".join(x for x in (cr.get("code"), cr.get("edition"), cr.get("section")) if x)
            if code:
                parts.append(f"<p class='code'>Code: {html.escape(code)}</p>")
            png = _crop(session, c)
            if png:
                name = f"crop{number}.png"
                archive.add(png, name)
                parts.append(f"<p><img src='{name}' width='{CROP_WIDTH}'></p>")
            parts.append("</div>")
            body.append("".join(parts))
    if not comments:
        body.append("<p>There are no comments in this round.</p>")
    story = pymupdf.Story(html="<body>" + "".join(body) + "</body>", user_css=CSS, archive=archive)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    media = pymupdf.paper_rect("letter")
    where = media + (54, 54, -54, -72)
    more = 1
    while more:
        device = writer.begin_page(media)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    doc = pymupdf.open(stream=buffer.getvalue(), filetype="pdf")
    total = len(doc)
    for n, page in enumerate(doc, 1):
        page.insert_text((54, media.height - 40), f"Record {project.record_number or '-'} · {county_name}", fontsize=8.5, color=(0.32, 0.32, 0.32))
        label = f"Page {n} of {total}"
        page.insert_text((media.width - 54 - pymupdf.get_text_length(label, fontsize=8.5), media.height - 40), label, fontsize=8.5, color=(0.32, 0.32, 0.32))
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out


def report_key(project_id, number):
    return f"reports/{project_id}/round-{number}.pdf"


def ensure(session, project, round_row):
    """The stored report of a released round: built and stored on first need. Returns its key."""
    key = report_key(project.id, round_row.number)
    if not storage.exists(key):
        storage.put(key, build(session, project, round_row))
    return key


def response(session, project, number):
    row = session.scalar(select(Round).where(Round.project_id == project.id, Round.number == number))
    if row is None:
        raise HTTPException(404, "Not found")
    data = storage.get(ensure(session, project, row))
    name = f"Corrections report {project.record_number or ''} round {number}.pdf".replace("  ", " ")
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})


def register(app, need, get_session):
    from fastapi import Depends

    @app.get("/projects/{project_id}/rounds/{number}/report")
    def round_report(project_id: str, number: int, who=Depends(need("comment.read")), session=Depends(get_session)):
        """The corrections report of a released round (PDF)."""
        return response(session, session.get(Project, project_id), number)
