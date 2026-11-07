"""Gemini re-reads one region of a sheet (a notes block or a table) from a high-resolution crop.

Structure only: for notes, the headings and each note's label with its first words; for tables, the cells
as printed. The text itself stays ours wherever the PDF or OCR has it (pipeline/grounding.py matches the
answer to our lines). Boxes come back as [ymin, xmin, ymax, xmax] in 0-1000 of the crop and are turned
into page points here.
"""
import pymupdf
from pydantic import BaseModel

from pipeline.sheet_read import RENDER, _render

CROP_PX = 2400   # long side of the crop image
PAD = 0.02       # share of the sheet's long side added around the region (Gemini's boxes can cut edges)
MAX_LINES = 800


class Note(BaseModel):
    label: str | None          # as printed: "1", "a", "B"; None if the note has no label
    first_words: str           # the note's first five to eight words, copied exactly
    box: list[int]             # where the note starts


class NoteGroup(BaseModel):
    heading: str | None        # as printed, e.g. "CONCRETE" or "GENERAL NOTES"
    notes: list[Note]


class NotesRead(BaseModel):
    groups: list[NoteGroup]


class TableRead(BaseModel):
    title: str | None
    header: list[list[str]]    # header rows, one entry per column
    rows: list[list[str]]      # body rows, one entry per column, as printed
    footnotes: list[str]
    box: list[int]             # the whole table, title to last row


TEXT = """TEXT ALREADY KNOWN: after the image is the text we already extracted inside this crop, one line per
entry as "x,y: text" where x,y is the line's top-left in 0-1000 of the image. Treat it as exact and copy
from it where it covers what you read. All boxes are [ymin, xmin, ymax, xmax] in 0-1000 of the image."""

NOTES_PROMPT = """The image is a crop of a construction drawing sheet showing a block of notes.
""" + TEXT + """
Return groups: each heading in the crop (as printed, without a trailing colon) with the notes under it, in
reading order. For each note: label exactly as printed ("1", "a", "B"; null if it has none), first_words =
its first five to eight words exactly as printed (after the label), box = where the note starts (label and
first line). A sub-item inside a note (an indented list) belongs to that note: do not list it separately.
A number that only continues a sentence (a wrapped "33." in "GRADE 33.") is not a label. Notes printed
without a heading go in a group with heading null. Do not invent anything that is not visible."""

TABLE_PROMPT = """The image is a crop of a construction drawing sheet showing a table or schedule.
""" + TEXT + """
Return the table: title as printed; header rows and body rows, each row with one entry per column in
order, cells copied exactly as printed ("" for an empty cell; a cell that spans columns is repeated in each
column it spans); footnotes as printed; box around the whole table. If the crop holds more than one table,
return the largest one. Do not invent anything that is not visible."""


def crop_rect(page_dict, box):
    W, H = page_dict["width"], page_dict["height"]
    pad = PAD * max(W, H)
    return pymupdf.Rect(max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad))


def _known(lines, clip):
    inside = [l for l in lines if clip.contains(pymupdf.Point((l["box"][0] + l["box"][2]) / 2, (l["box"][1] + l["box"][3]) / 2))]
    inside = sorted(inside, key=lambda l: -len(l["text"]))[:MAX_LINES]
    inside.sort(key=lambda l: (round((l["box"][1] - clip.y0) / clip.height * 100), l["box"][0]))
    return "\n".join(f"{round((l['box'][0] - clip.x0) / clip.width * 1000)},{round((l['box'][1] - clip.y0) / clip.height * 1000)}: "
                     f"{l['text']}" for l in inside)


def _to_page(box, clip):
    if not box or len(box) != 4:
        return None
    y0, x0, y1, x1 = box
    y0, y1, x0, x1 = min(y0, y1), max(y0, y1), min(x0, x1), max(x0, x1)
    return [round(clip.x0 + x0 / 1000 * clip.width, 1), round(clip.y0 + y0 / 1000 * clip.height, 1),
            round(clip.x0 + x1 / 1000 * clip.width, 1), round(clip.y0 + y1 / 1000 * clip.height, 1)]


def read_region(gemini, pdf_page, page_dict, region, lines, tag=""):
    """region: {kind: notes|table, box (page points, displayed frame)}. lines: all our lines on the page
    (pdf, ocr and image). Returns the answer with boxes in page points, or None."""
    clip = crop_rect(page_dict, region["box"])
    notes = region["kind"] == "notes"
    with RENDER:
        image = _render(pdf_page, clip, CROP_PX)
    items = [image, "TEXT ALREADY KNOWN:\n" + _known(lines, clip)]
    ans = gemini.ask(NOTES_PROMPT if notes else TABLE_PROMPT, items, schema=NotesRead if notes else TableRead,
                     label=f"region read {tag} p{page_dict['number']} {region['kind']}")
    if not ans:
        return None
    if notes:
        for g in ans["groups"]:
            for n in g["notes"]:
                n["box"] = _to_page(n["box"], clip)
    else:
        ans["box"] = _to_page(ans["box"], clip)
    ans["clip"] = [round(v, 1) for v in clip]
    return ans
