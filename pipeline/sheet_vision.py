"""Step 3, vision pass: Gemini looks at what the text rules could not settle.

- Title blocks: sheets with no number or title from text (scans), and sheets with no seal found
  from text (a seal drawn as an image has no letters in the text layer). The title-block edge strips
  of several sheets go in one call, each labeled; Gemini gives number, title and whether a seal is there.
- Note labels: pages whose note labels are not in the text (drawn as graphics, missed by OCR); Gemini
  lists each group's labels with the first words of each note; the notes follow that reading (apply_note_read).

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


class NoteItem(BaseModel):
    label: str
    first_words: str


class NoteGroup(BaseModel):
    heading: str
    notes: list[NoteItem]


class NotePage(BaseModel):
    groups: list[NoteGroup]


TITLE_PROMPT = (
    "Each sheet of a construction drawing set is shown as two strips of its edge (the right side and the "
    "bottom), after its label. For every label give: sheet_number and sheet_title exactly as printed in the "
    "sheet's own title block (null if not readable; not the project name, not the firm), and seal: true if a "
    "professional engineer's, architect's or landscape architect's seal or stamp is on the sheet.")

NOTES_PROMPT = (
    "The images are four overlapping quarters (top-left, top-right, bottom-left, bottom-right) of ONE drawing "
    "sheet of general notes. For every headed group of notes give its heading as printed and each note's label "
    "as printed (1, 2, a, b ...) with the first six words of that note. Leave out sub-items inside a note.")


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


def read_note_labels(gemini, pdf, page_no, tag=""):
    page = pdf[page_no - 1]
    r = page.rect
    w, h = r.width / 2, r.height / 2
    ox, oy = w * 0.08, h * 0.08
    quads = [pymupdf.Rect(x0, y0, x0 + w + ox, y0 + h + oy) & r for y0 in (r.y0, r.y0 + h - oy) for x0 in (r.x0, r.x0 + w - ox)]
    return gemini.ask(NOTES_PROMPT, [_render(page, q, 2400) for q in quads], schema=NotePage,
                      label=f"note labels {tag} p{page_no}") or {"groups": []}


def apply_note_read(notes, page, read):
    """Make the page's notes follow Gemini's reading of the labels, keeping text and boxes from the page.
    Each listed note is located by its first words: a note the rules already have at that line takes the
    heading and label Gemini read; one they missed is added with the paragraph that follows.
    Returns (relabelled, added)."""
    from .sheet_structure import LET_ITEM, NUM_ITEM, _text, clean, unique_lines
    ls = [l for l in unique_lines(page) if tuple(l.get("dir") or [1, 0]) == (1, 0)]
    mine = [n for n in notes if n["page"] == page["number"]]
    body = lambda t: norm(re.sub(r"^\(?[a-z0-9]{1,2}[.)]\s*", "", t, flags=re.I))
    key = lambda t: norm(" ".join(str(t).split()[:5]))[:18]
    used, relabelled, added = set(), 0, 0
    for g in read["groups"]:
        heading = clean(re.sub(r"^\d{1,2}[.)]\s*", "", g["heading"]))
        starts = [key(x["first_words"]) for x in g["notes"]]
        for item, start in zip(g["notes"], starts):
            label = item["label"].strip(" .)(").lower()
            if len(start) < 8:
                continue
            hits = [l for l in ls if id(l) not in used and body(_text(l)).startswith(start)]
            if len(hits) != 1:
                continue
            first = hits[0]
            used.add(id(first))
            same = [n for n in mine if n.get("box") and abs(n["box"][1] - first["box"][1]) <= 2
                    and abs(n["box"][0] - first["box"][0]) <= 3 * first["size"]]
            if same:
                for n in same[1:]:
                    notes.remove(n)
                    mine.remove(n)
                n = same[0]
                n.update(heading=heading, number=label, labels_by="vision")
                relabelled += 1
                continue
            para, last = [first], first
            while len(para) < 12:
                nxt = [o for o in ls if 0 <= o["box"][1] - last["box"][3] <= 0.8 * o["size"]
                       and abs(o["box"][0] - first["box"][0]) <= 3 * first["size"] and o is not last]
                if not nxt:
                    break
                last = min(nxt, key=lambda o: o["box"][1])
                if NUM_ITEM.match(_text(last)) or LET_ITEM.match(_text(last)) or body(_text(last))[:18] in starts:
                    break
                para.append(last)
            new = {"page": page["number"], "heading": heading, "number": label,
                   "text": clean(" ".join(_text(x) for x in para)),
                   "box": [min(x["box"][0] for x in para), para[0]["box"][1], max(x["box"][2] for x in para), para[-1]["box"][3]],
                   "labels_by": "vision", "inferred": True}
            notes.append(new)
            mine.append(new)
            added += 1
    return relabelled, added
