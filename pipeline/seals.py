"""Professional seals on each sheet, read as cheaply as possible, then checked for expiry.

1. Text: a seal drawn as text has a "Renewal Date" label with its date printed next to it.
2. Images: a seal pasted as an image is usually the same image on many sheets, so it is read once,
   on one sheet, and the answer is shared with every sheet carrying that image.
3. Sheets with no text at all (civil) are sent whole.
Steps 2 and 3 go to Gemini in one batched call, each sheet labeled; answers naming a sheet that was not
sent, or missing a sheet that was, go to the reviewer.
"""
import re

import pymupdf
from pydantic import BaseModel

from .geometry import center, to_display
from .title_block import CORNER, STRIP, Seal, compact, crops, iso_date

DATE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
DISCIPLINES = ["LANDSCAPEARCHITECT", "STRUCTURALENGINEER", "CIVILENGINEER", "ARCHITECT"]
NEAR = 40  # points between the Renewal label and its date
BATCH_PROMPT = (
    "Each pair of images above is the title block of the construction drawing sheet named just before it: the "
    "right-hand strip, then the area left of its bottom. For every sheet, list every professional seal or stamp "
    "that is an image or drawing (not plain typed text): the name on it, its discipline, license number, expiry "
    "or renewal date exactly as printed, and whether it is signed. Answer for every sheet, using the sheet names given."
)


class SheetSeals(BaseModel):
    sheet: str
    seals: list[Seal]


class Batch(BaseModel):
    sheets: list[SheetSeals]


def _areas(page):
    w, h = page.rect.width, page.rect.height
    return [pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h) for x0, y0, x1, y1 in (STRIP, CORNER)]


def _words(page):
    areas = _areas(page)
    words = [(w[4], to_display(page, w[:4])) for w in page.get_text("words")]
    words += [(a.info.get("content", ""), to_display(page, a.rect)) for a in page.annots() or []]
    return [(t, b) for t, b in words if any(a.intersects(b) for a in areas)]


def has_text(page):
    return bool(_words(page))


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


def stamp_image(page):
    """Digest of the largest image in the title-block areas, or None."""
    areas, best = _areas(page), None
    for info in page.get_image_info(hashes=True):
        box = to_display(page, info["bbox"])
        if any(a.intersects(box) for a in areas) and (best is None or box.get_area() > best[0]):
            best = (box.get_area(), info["digest"].hex())
    return best[1] if best else None


def plan(doc, names, skip=()):
    """Which sheets need vision: no text at all, or one sheet per distinct stamp image.

    Returns (send: [page numbers], shared: {page number: page number whose answer it uses}).
    """
    send, shared, by_image = [], {}, {}
    for page in doc:
        n = page.number + 1
        if n in skip:
            continue
        if not has_text(page):
            send.append(n)
            continue
        image = stamp_image(page)
        if image is None:
            continue
        if image in by_image:
            shared[n] = by_image[image]
        else:
            by_image[image] = n
            send.append(n)
    return send, shared


def read_batch(doc, names, pages, gemini):
    """One Gemini call for all pages; returns ({page: [seals]}, problems)."""
    parts = []
    for n in pages:
        parts += [f"Sheet {names[n]}:"] + crops(doc[n - 1])
    answer = gemini.ask(BATCH_PROMPT, parts, schema=Batch, label=f"seals {len(pages)} sheets")
    if answer is None:
        return None, ["no answer"]
    by_name = {names[n]: n for n in pages}
    got, problems = {}, []
    for sheet in answer["sheets"]:
        n = by_name.get(re.sub(r"^sheet\s+", "", sheet["sheet"].strip(), flags=re.I).rstrip(":"))  # "Sheet C4:" -> C4
        if n is None:
            problems.append(f"answer for sheet {sheet['sheet']} that was not sent")
            continue
        for seal in sheet["seals"]:
            seal.update(expires_iso=iso_date(seal["expires"]), source="vision only", read_by=gemini.model,
                        signed_check="vision only, confirm by eye")
        got[n] = sheet["seals"]
    problems += [f"no answer for sheet {names[n]}" for n in pages if n not in got]
    return got, problems


def expiry(seals_by_page, names, set_date, sheet_dates):
    """Findings: a seal expired before the set date, or before its own sheet's date, or with no readable date."""
    findings = {}
    for n, seals in sorted(seals_by_page.items()):
        if not seals:
            f = findings.setdefault(("none",), {"check": "seal expiry", "severity": "review", "sheets": [], "sources": set(),
                                                "message": "No seal found on the sheet; confirm by eye whether it needs one"})
            f["sheets"].append(names.get(n, n))
        for seal in seals:
            who = " ".join(filter(None, [seal.get("discipline"), seal.get("license"), seal.get("name")])) or "seal"
            when = seal.get("expires_iso")
            if not when:
                key, severity, message = (who, "no date"), "review", f"{who}: no readable expiry date"
            elif when < set_date:
                own = sheet_dates.get(n)
                late = f", also before the sheet's own date {own}" if own and when < own else \
                       (f" (valid on the sheet's own date {own})" if own else "")
                key, severity, message = (who, when), "problem", f"{who} expired {when}, before the set date {set_date}{late}"
            else:
                continue
            f = findings.setdefault(key, {"check": "seal expiry", "severity": severity, "message": message,
                                          "sheets": [], "sources": set()})
            f["sheets"].append(names.get(n, n))
            f["sources"].add(seal.get("source"))
    return [{**f, "sources": sorted(s for s in f["sources"] if s)} for f in findings.values()]
