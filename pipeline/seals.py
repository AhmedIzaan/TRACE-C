"""Professional seals whose renewal date is printed as text, read by rules at intake (no model).

A seal drawn as text has a "Renewal Date" label with its date printed next to it, inside the title-block
strip on the right or the engineer's block left of its bottom. Seals drawn as ring letters are found in the
sheets step (sheet_structure.py); seal expiry findings come from the seals agent (agents/seals.py).
"""
import re
from datetime import date

import pymupdf

from .geometry import center, to_display

STRIP = (0.80, 0.0, 1.0, 1.0)      # right-hand title strip, display frame, as page fractions
CORNER = (0.62, 0.85, 0.80, 1.0)   # engineer's block and seal just left of the strip
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
DATE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
DISCIPLINES = ["LANDSCAPEARCHITECT", "STRUCTURALENGINEER", "CIVILENGINEER", "ARCHITECT"]
NEAR = 40  # points between the Renewal label and its date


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


def _areas(page):
    w, h = page.rect.width, page.rect.height
    return [pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h) for x0, y0, x1, y1 in (STRIP, CORNER)]


def _words(page):
    areas = _areas(page)
    words = [(w[4], to_display(page, w[:4])) for w in page.get_text("words")]
    words += [(a.info.get("content", ""), to_display(page, a.rect)) for a in page.annots() or []]
    return [(t, b) for t, b in words if any(a.intersects(b) for a in areas)]


def from_text(page):
    """Seals whose renewal date is printed as text: the date nearest a 'Renewal' label, within NEAR points."""
    words = _words(page)
    labels = [b for t, b in words if t.lower().startswith(("renewal", "exp"))]
    letters = compact(" ".join(t for t, _ in words))
    discipline = next((d for d in DISCIPLINES if d in letters or d in letters[::-1]), None)
    license_no = re.findall(r"LICENSENO(\d{3,6})", letters)
    seals = []
    for label in labels:
        dates = sorted((abs(center(b)[0] - center(label)[0]) + abs(center(b)[1] - center(label)[1]), t)
                       for t, b in words if DATE.match(t))
        if dates and dates[0][0] <= NEAR:
            seals.append({"name": None, "discipline": discipline, "license": license_no[0] if license_no else None,
                          "expires": dates[0][1], "expires_iso": iso_date(dates[0][1]), "signed": None,
                          "source": "text", "read_by": "rule"})
    return seals
