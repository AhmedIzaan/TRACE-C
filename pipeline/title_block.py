"""Title-block fields: Gemini reads two crops into fixed fields, and PDF text confirms what it can.

Seals are drawn as letters around a circle or pasted as images, and civil sheets have no text, so
text alone can't read a title block. Each field records whether PDF text on the sheet contains it
("text") or only the image does ("vision only"), so a reviewer knows which values to spot-check.
"""
import re
from datetime import date

import pymupdf
from pydantic import BaseModel

from .geometry import to_display

STRIP = (0.80, 0.0, 1.0, 1.0)      # right-hand title strip, display frame, as page fractions
CORNER = (0.62, 0.85, 0.80, 1.0)   # engineer's block and seal just left of the strip
DPI = 150
PROMPT = (
    "These two images are the title block of one construction drawing sheet: the right-hand strip, then "
    "the area just left of its bottom. Read exactly as printed, or null if absent: sheet number, sheet title, "
    "project title, the sheet's issue date, drawn by, checked by, project or job number, status if any "
    "(such as BID SET or NOT FOR CONSTRUCTION). List every filled revision row (mark, date, description); "
    "skip empty rows. List each design firm named, with its role. For every professional seal or stamp: the "
    "name on it, its discipline, license number, expiry or renewal date, and whether it is signed."
)
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


class Revision(BaseModel):
    mark: str | None
    date: str | None
    description: str | None


class Firm(BaseModel):
    name: str
    role: str | None


class Seal(BaseModel):
    name: str | None
    discipline: str | None
    license: str | None
    expires: str | None
    signed: bool | None


class TitleBlock(BaseModel):
    sheet_number: str | None
    sheet_title: str | None
    project_title: str | None
    date: str | None
    drawn_by: str | None
    checked_by: str | None
    project_no: str | None
    status: str | None
    revisions: list[Revision]
    firms: list[Firm]
    seals: list[Seal]


def crops(page):
    full = page.get_pixmap(dpi=DPI)
    parts = []
    for x0, y0, x1, y1 in (STRIP, CORNER):
        area = pymupdf.IRect(int(full.width * x0), int(full.height * y0), int(full.width * x1), int(full.height * y1))
        part = pymupdf.Pixmap(full.colorspace, area)
        part.copy(full, area)
        parts.append(part)
    return parts


def iso_date(raw):
    """05/16/2026, 04/27/23, 3-31-21, JUNE 1 2026, DECEMBER 2019 -> 2026-05-16 ... 2019-12. None if unreadable."""
    if not raw:
        return None
    text = raw.upper().replace(",", " ")
    m = re.search(r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{2,4})", text)
    if m:
        month, day, year = int(m[1]), int(m[2]), int(m[3])
        year += 2000 if year < 100 else 0
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    m = re.search(r"([A-Z]{3})[A-Z]*\.?\s+(?:(\d{1,2})\s+)?(\d{4})", text)
    if m and m[1] in MONTHS:
        return f"{m[3]}-{MONTHS[m[1]]:02d}" + (f"-{int(m[2]):02d}" if m[2] else "")
    return None


def compact(text):
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def region_text(page):
    """All PDF text and annotation text inside the two title-block areas, squashed for matching."""
    w, h = page.rect.width, page.rect.height
    areas = [pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h) for x0, y0, x1, y1 in (STRIP, CORNER)]
    pieces = [(wd[4], to_display(page, wd[:4])) for wd in page.get_text("words")]
    pieces += [(a.info.get("content", ""), to_display(page, a.rect)) for a in page.annots() or []]
    inside = [t for t, box in pieces if any(area.intersects(box) for area in areas)]
    return compact(" ".join(inside))


def read(page, gemini):
    """Fields as read, with ISO dates added and a source for every string field."""
    answer = gemini.ask(PROMPT, crops(page), schema=TitleBlock, label=f"title block p{page.number + 1}")
    if answer is None:
        return None
    text = region_text(page)

    def source(value):
        return None if not value else ("text" if compact(value) and compact(value) in text else "vision only")

    answer["date_iso"] = iso_date(answer["date"])
    answer["sources"] = {k: source(answer[k]) for k in ("sheet_number", "sheet_title", "date", "drawn_by", "checked_by", "project_no")}
    for revision in answer["revisions"]:
        revision["date_iso"] = iso_date(revision["date"])
    for seal in answer["seals"]:
        seal["expires_iso"] = iso_date(seal["expires"])
        seal["source"] = source(seal["expires"])
        # Test 11 found a signed seal read as unsigned, so this one always goes to a person.
        seal["signed_check"] = "vision only, confirm by eye"
    return answer
