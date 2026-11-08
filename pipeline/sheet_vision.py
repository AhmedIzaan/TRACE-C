"""Step 3, vision pass: Gemini looks at what the text rules could not settle.

- Title blocks: sheets with no number or title from text (scans), and sheets with no seal found
  from text (a seal drawn as an image has no letters in the text layer). The title-block edge strips
  of several sheets go in one call, each labeled; Gemini gives number, title and whether a seal is there.

What Gemini reads is kept beside the rule result (sources["vision"]), so a reviewer sees both.
Answers are cached (pipeline/gemini.py), so a rerun costs nothing.
"""
import re

import pymupdf
from pydantic import BaseModel

from .sheet_structure import norm, plain, vocab

PER_CALL = 6          # sheets per title-block call
STRIP_PX = 2000       # long side of each rendered strip


class TitleBlockRead(BaseModel):
    label: str
    sheet_number: str | None
    sheet_title: str | None
    seal: bool


class TitleBlocks(BaseModel):
    sheets: list[TitleBlockRead]


TITLE_PROMPT = (
    "Each sheet of a construction drawing set is shown as two strips of its edge (the right side and the "
    "bottom), after its label. For every label give: sheet_number and sheet_title exactly as printed in the "
    "sheet's own title block (null if not readable; not the project name, not the firm), and seal: true if a "
    "professional engineer's, architect's or landscape architect's seal or stamp is on the sheet.")

def _strips(page):
    v, r = vocab(), page.rect
    right = pymupdf.Rect(r.x0 + r.width * v["edge_right"], r.y0, r.x1, r.y1)
    bottom = pymupdf.Rect(r.x0, r.y0 + r.height * v["edge_bottom"], r.x1, r.y1)
    return [_render(page, c) for c in (right, bottom)]


def _render(page, clip, long_side=STRIP_PX):
    zoom = long_side / max(clip.width, clip.height)
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csGRAY).tobytes("png")


def wanted(sheet_list, seal_pages):
    """Pages to show Gemini: no number, no title, or no seal found from text."""
    return [s["page"] for s in sheet_list if not s["number"] or not s["title"] or s["page"] not in seal_pages]


def read_title_blocks(gemini, pdf, pages, tag=""):
    """{page: {number, title, seal}} for the given 1-based page numbers."""
    out = {}
    for i in range(0, len(pages), PER_CALL):
        batch, items = pages[i:i + PER_CALL], []
        for n in batch:
            items += [f"label p{n}"] + _strips(pdf[n - 1])
        ans = gemini.ask(TITLE_PROMPT, items, schema=TitleBlocks, label=f"title blocks {tag} {batch[0]}-{batch[-1]}")
        for r in (ans or {}).get("sheets", []):
            m = re.search(r"\d+", r["label"])
            if m and int(m.group()) in batch:
                out[int(m.group())] = {"number": r["sheet_number"], "title": r["sheet_title"], "seal": r["seal"]}
    return out


def merge_sheet(sheet, read):
    """Fill what text left empty; flag where the vision read disagrees with text."""
    sheet["sources"]["vision"] = read
    if not read:
        return
    src = sheet["sources"]
    confirmed = bool(sheet["number"]) and (bool(src.get("index")) or plain((src.get("bookmark") or {}).get("number")) == plain(sheet["number"]))
    if not sheet["number"] and read["number"]:
        sheet["number"] = read["number"].upper()
        sheet["flags"].append("sheet number read from image")
    elif read["number"] and plain(read["number"]) != plain(sheet["number"]):
        if confirmed:
            sheet["flags"].append(f"image read says number {read['number']}")
        else:  # the text read has no other source behind it; the image read wins, both are kept
            sheet["flags"].append(f"text read {sheet['number']} / {sheet['title']} not confirmed; number and title from image")
            sheet["number"] = read["number"].upper()
            sheet["title"] = read["title"] or sheet["title"]
    if not sheet["title"] and read["title"]:
        sheet["title"] = read["title"]
        sheet["flags"].append("sheet title read from image")
    sheet["flags"] = [f for f in sheet["flags"] if f not in ("sheet number not found", "sheet title not found")
                      or (f == "sheet number not found" and not sheet["number"])
                      or (f == "sheet title not found" and not sheet["title"])]
    if sheet["number"] and sheet["title"] and sheet["confidence"] == "low" and not any("used on" in f for f in sheet["flags"]):
        sheet["confidence"] = "medium"
