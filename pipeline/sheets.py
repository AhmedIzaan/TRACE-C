"""Sheet identity: the sheet number from the title block, bookmarks and the drawing index."""
import re
from collections import Counter

import pymupdf

SHEET = re.compile(r"^[A-Z]{1,3}-?\d+(?:\.\d+)?(?:-\d+)?$")
BAD_PREFIX = re.compile(r"^(?:HA|B|TP|PL|TS|NO|FT|IN)-?\d")
RIGHT, BOTTOM = 0.82, 0.80


def plain(sheet):
    """C2 and C-2 name the same sheet."""
    return re.sub(r"[^A-Z0-9.]", "", sheet.upper()) if sheet else sheet


def in_corner(page, box):
    return box.x0 > page.rect.width * RIGHT and box.y0 > page.rect.height * BOTTOM


def repeated_in_corners(doc, all_pieces):
    """Text in the corner of most sheets is a project number, not a sheet number."""
    counts = Counter()
    for page in doc:
        counts.update({t for t, b in all_pieces[page.number + 1] if in_corner(page, b) and SHEET.match(t)})
    return {t for t, c in counts.items() if c > len(doc) / 2}


def bookmark_numbers(doc):
    """Sheet numbers from the first bookmark on each page that names one. Names like OS_L-1.00 carry a file prefix."""
    found = {}
    for _, title, number in doc.get_toc():
        match = re.search(r"(?<![A-Z0-9])([A-Z]{1,3}-\d+(?:\.\d+)?)(?![\d.])", title)
        if match and number not in found:
            found[number] = match.group(1)
    return found


def title_block_number(page, pieces, skip):
    """The tallest sheet-number-shaped text in the corner, which is how title blocks show it."""
    corner = [
        (text, box) for text, box in pieces
        if in_corner(page, box) and SHEET.match(text) and not BAD_PREFIX.match(text) and text not in skip
    ]
    corner.sort(key=lambda item: -min(item[1].width, item[1].height))
    return corner[0][0] if corner else None, sorted({t for t, _ in corner})


def corner_crop(page, dpi=150):
    full = page.get_pixmap(dpi=dpi)
    box = pymupdf.IRect(int(full.width * RIGHT), int(full.height * BOTTOM), full.width, full.height)
    part = pymupdf.Pixmap(full.colorspace, box)
    part.copy(full, box)
    return part


IDENTITY_PROMPT = "This is the corner of a drawing's title block. Reply with only the sheet number, exactly as drawn, or null if none is visible."


def identify(doc, gemini=None):
    """{page number: sheet number}. Sheets with no title-block text are read by Gemini (or its cache)."""
    from .text import text_pieces

    all_pieces = {page.number + 1: text_pieces(page, split_annotations=True) for page in doc}
    skip = repeated_in_corners(doc, all_pieces)
    found = {}
    for page in doc:
        number = page.number + 1
        found[number] = title_block_number(page, all_pieces[number], skip)[0]
        if not found[number] and gemini is not None:
            answer = gemini.ask(IDENTITY_PROMPT, [corner_crop(page, dpi=200)], label=f"p{number}")
            found[number] = answer if answer and answer.lower() != "null" else None
    return found


def find_index(all_pieces):
    """The page naming the most sheet numbers is taken as the index."""
    counts = {
        number: {t for t, _ in pieces if SHEET.match(t) and not BAD_PREFIX.match(t) and "-" in t}
        for number, pieces in all_pieces.items()
    }
    best = max(counts, key=lambda n: len(counts[n]))
    return best, counts[best]
