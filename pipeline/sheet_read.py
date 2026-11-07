"""Gemini reads a whole drawing sheet once: what it shows, its title block, the regions on it (views,
notes, tables, images...) with boxes and descriptions, and text that is not in the PDF text layer.

We send the sheet image (whole + four overlapping quarters, so small text is legible) and the text we
already have with positions. Our text stays the source wherever it exists: Gemini only adds text we do
not have (drawn lettering, text inside images), and everything it adds is marked as read from image.

Boxes come back on the whole-sheet image as [ymin, xmin, ymax, xmax] in 0-1000 and are turned into
page points here.
"""
import threading
from typing import Literal

import pymupdf
from pydantic import BaseModel

WHOLE_PX = 3000      # long side of the whole-sheet image
QUARTER_PX = 2400    # long side of each quarter
OVERLAP = 0.08       # quarters overlap by this share, so nothing is cut at the seams
MAX_LINES = 1500     # our text lines sent with the images (largest first when there are more)
RENDER = threading.Lock()   # PyMuPDF is not thread-safe: one render at a time, Gemini calls in parallel


class TitleBlock(BaseModel):
    sheet_number: str | None
    sheet_title: str | None
    discipline: str | None
    revision: str | None
    date: str | None
    firm: str | None
    engineer: str | None
    license_number: str | None
    seal: bool
    seal_expiry: str | None


class SheetRegion(BaseModel):
    kind: Literal["view", "notes", "table", "legend", "title_block", "seal", "key_plan", "image", "revision_block", "other"]
    label: str | None           # view/detail id as printed (1, A, 3), else None
    title: str | None           # as printed
    scale: str | None
    box: list[int]              # [ymin, xmin, ymax, xmax], 0-1000 on the whole-sheet image
    description: str            # what it shows, with key sizes/values printed in it


class ImageText(BaseModel):
    text: str
    box: list[int]


class Seal(BaseModel):
    name: str | None
    license_number: str | None
    expiry: str | None
    box: list[int]


class Reference(BaseModel):
    text: str                   # the callout as printed, e.g. "SEE 3/S-202" or bubble "3 over S-202"
    kind: Literal["detail", "section", "elevation", "sheet", "discipline"]
    detail: str | None          # detail/section id as printed, e.g. "3", "A", "SG2"
    sheet: str | None           # sheet number as printed, e.g. "S-202"
    discipline: str | None      # for discipline refs: CIVIL, LANDSCAPE, STRUCTURAL...
    box: list[int]


class SheetRead(BaseModel):
    summary: str
    title_block: TitleBlock
    seals: list[Seal]
    regions: list[SheetRegion]
    references: list[Reference]
    missing_text: list[ImageText]


PROMPT = """You are reading ONE construction drawing sheet for a building-department plan reviewer.
Image 1 is the whole sheet. Images 2-5 are its top-left, top-right, bottom-left and bottom-right quarters
(they overlap a little), for reading small text.

TEXT ALREADY KNOWN: after the images is the text we already extracted from the PDF, one line per entry as
"x,y: text" where x,y is the line's top-left on the whole sheet in 0-1000. Treat it as exact.

All boxes are [ymin, xmin, ymax, xmax] in 0-1000 on image 1, tight around the item.
Return:
- summary: 2-4 sentences on what this sheet actually contains (kind of sheet, main views, schedules, notes topics, key values).
- title_block: fields exactly as printed in this sheet's own title block (null if not printed or not legible).
  sheet_title is this sheet's own title only (e.g. "GRADING PLAN"), never the project name, client or firm.
  seal = true only if a professional seal/stamp is on the sheet; seal_expiry as printed on the seal.
- seals: each professional seal/stamp: name, license number and expiry as printed (null if not legible), box.
- regions: every distinct region on the sheet: each view/detail/section/plan/elevation (label = its id as
  printed, e.g. "3" or "A"; title; scale), each notes block (label = its letter/number if it has one), each
  table/schedule, legend, key plan, title block, seal, revision block, and every embedded
  image/photo/map/pasted scan. description: what it shows in one or two sentences, with the main sizes,
  materials and values printed in it.
- references: EVERY callout on the sheet that sends the reader to another place: a detail, section or
  elevation callout (a bubble with an id over a sheet number, or text like "SEE 3/S-202", "DETAIL B, L-2.52",
  "SEE SHEET S-101"), and discipline references ("SEE CIVIL DWGS", "SEE STRUCTURAL"). One entry per callout,
  even when the same callout repeats. detail and sheet exactly as printed. A text naming several sheets
  ("SEE T-02, T-03") gives one entry per sheet. NOT references: a view's own title bubble (the id printed
  under or beside the view it names), material grades or specs (A36, A653, ASTM...), product or tag codes,
  keynote/symbol tags, bid alternates (A1, A2...), revision triangles, grid lines, north arrows.
- missing_text: EVERY piece of text you can read on the sheet that is NOT in the known text: lettering drawn
  as lines, text inside images or scans, stamps, handwriting. This is a transcription, not a summary: one
  entry per line of text as printed (labels, dimensions, elevations, callouts, notes, table cells, title
  block). If the known text is empty or nearly empty, the whole sheet's text belongs here. Copy exactly;
  skip anything you cannot read with certainty; never guess or complete words.
Do not invent anything that is not visible."""


def _render(page, clip, long_side):
    zoom = long_side / max(clip.width, clip.height)
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip).tobytes("png")


def images(page):
    with RENDER:
        return _images(page)


def _images(page):
    r = page.rect
    w, h = r.width / 2, r.height / 2
    ox, oy = w * OVERLAP, h * OVERLAP
    quads = [pymupdf.Rect(x0, y0, x0 + w + ox, y0 + h + oy) & r
             for y0 in (r.y0, r.y0 + h - oy) for x0 in (r.x0, r.x0 + w - ox)]
    return [_render(page, r, WHOLE_PX)] + [_render(page, q, QUARTER_PX) for q in quads]


def known_text(page_dict, lines):
    """Our lines as 'x,y: text' in 0-1000 of the sheet."""
    W, H = page_dict["width"], page_dict["height"]
    ls = sorted(lines, key=lambda l: -len(l["text"]))[:MAX_LINES]
    ls.sort(key=lambda l: (round(l["box"][1] / H * 100), l["box"][0]))
    return "\n".join(f"{round(l['box'][0] / W * 1000)},{round(l['box'][1] / H * 1000)}: {l['text']}" for l in ls)


def to_points(box, page_dict):
    """[ymin, xmin, ymax, xmax] 0-1000 -> [x0, y0, x1, y1] in page points."""
    if len(box) != 4:
        return None
    y0, x0, y1, x1 = box
    y0, y1, x0, x1 = min(y0, y1), max(y0, y1), min(x0, x1), max(x0, x1)   # Gemini sometimes swaps them
    W, H = page_dict["width"], page_dict["height"]
    return [round(x0 / 1000 * W, 1), round(y0 / 1000 * H, 1), round(x1 / 1000 * W, 1), round(y1 / 1000 * H, 1)]


def read_sheet(gemini, pdf_page, page_dict, lines, tag=""):
    items = images(pdf_page) + ["TEXT ALREADY KNOWN:\n" + known_text(page_dict, lines)]
    ans = gemini.ask(PROMPT, items, schema=SheetRead, label=f"sheet read {tag} p{page_dict['number']}")
    if not ans:
        return None
    for r in ans["regions"]:
        r["box"] = to_points(r["box"], page_dict)
    for key in ("missing_text", "references", "seals"):
        for t in ans.get(key, []):
            t["box"] = to_points(t["box"], page_dict)
    return ans


def _norm(s):
    return "".join(ch for ch in str(s or "").upper() if ch.isalnum())


def _iou(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    if not inter:
        return 0.0
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return inter / (area(a) + area(b) - inter)


def _centre_in(line_box, box, pad):
    cx, cy = (line_box[0] + line_box[2]) / 2, (line_box[1] + line_box[3]) / 2
    return box[0] - pad <= cx <= box[2] + pad and box[1] - pad <= cy <= box[3] + pad


OVERLAP_FLAG = 0.3   # two views sharing this much of their boxes: one box is probably wrong
LABEL_PAD = 0.03     # share of the sheet's long side a view's label may sit outside its box
SAME_LINE = 0.02     # missing_text this close to one of our lines with the same text is a repeat


def check(ans, page_dict, lines):
    """Rules over Gemini's answer, in place. Our text stays the source: missing_text that repeats one of
    our lines is dropped; each view is checked for its label inside its box and for overlap with other
    views; the title-block number is checked against the text. Returns the sheet's flags."""
    W, H = page_dict["width"], page_dict["height"]
    pad, near = LABEL_PAD * max(W, H), SAME_LINE * max(W, H)
    ours = {}
    for l in lines:
        ours.setdefault(_norm(l["text"]), []).append(l["box"])
    kept = []
    for t in ans["missing_text"]:
        if not t["box"] or not _norm(t["text"]):
            continue
        same = ours.get(_norm(t["text"]), [])
        if any(abs(b[0] - t["box"][0]) < near and abs(b[1] - t["box"][1]) < near for b in same):
            continue
        kept.append(t)
    ans["missing_text"] = kept
    all_lines = [(l["text"], l["box"]) for l in lines] + [(t["text"], t["box"]) for t in kept]
    flags = []
    for r in ans["regions"]:
        b = r["box"]
        if b:
            b = [min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])]
            r["box"] = b if b[2] > b[0] and b[3] > b[1] else None
    ans["regions"] = [r for r in ans["regions"] if r["box"] or r["kind"] == "seal"]
    views = [r for r in ans["regions"] if r["kind"] == "view"]
    for r in views:
        r["checks"] = {}
        if r["label"]:
            lab = _norm(r["label"])
            r["checks"]["label_seen"] = any(_norm(t) == lab and _centre_in(b, r["box"], pad) for t, b in all_lines)
    for i, a in enumerate(views):
        for b in views[i + 1:]:
            if _iou(a["box"], b["box"]) >= OVERLAP_FLAG:
                for x, y in ((a, b), (b, a)):
                    x["checks"].setdefault("overlaps", []).append(y["label"] or y["title"])
    bad = [r for r in views if r["checks"].get("overlaps")]
    if bad:
        flags.append("view boxes overlap: " + ", ".join(str(r["label"] or r["title"]) for r in bad))
    tb = ans["title_block"]
    if tb["sheet_number"] and not any(_norm(tb["sheet_number"]) == _norm(t) for t, _ in all_lines):
        flags.append(f"sheet number {tb['sheet_number']} read from image is not in the text")
    return flags


def image_blocks(ans):
    """missing_text as text blocks (source 'image') in the shape step 1 stores, one line per block."""
    out = []
    for t in ans["missing_text"]:
        b = t["box"]
        out.append({"source": "image", "text": t["text"], "box": b, "size": round(b[3] - b[1], 1),
                    "lines": [{"text": t["text"], "box": b, "dir": [1, 0], "bold": False, "font": "image",
                               "size": round(b[3] - b[1], 1)}]})
    return out


def _same_title(a, b):
    a, b = _norm(a).replace("AND", ""), _norm(b).replace("AND", "")
    return bool(a and b) and (a in b or b in a)


def agree(sheet, ans):
    """Text rules and the sheet read are two independent reads of the title block.
    - Same number and title: high confidence (unless the number is used on another sheet too).
    - Same number, other title: the read's title wins unless the sheet index or bookmark backs the
      text title; both are kept in flags when nothing settles it."""
    tb = ans["title_block"]
    if not (_norm(tb["sheet_number"]) and _norm(tb["sheet_number"]) == _norm(sheet["number"])):
        return
    shared = any("used on" in f for f in sheet["flags"])
    if _same_title(tb["sheet_title"], sheet["title"]):
        sheet["title"] = tb["sheet_title"]   # as printed: text rules sometimes join a neighbouring line
        if not shared:
            sheet["confidence"] = "high"
        return
    if not tb["sheet_title"]:
        return
    src = sheet["sources"]
    others = [(src.get("index") or {}).get("title"), (src.get("bookmark") or {}).get("title")]
    if any(_same_title(tb["sheet_title"], o) for o in others):
        sheet["title"] = tb["sheet_title"]
        if not shared:
            sheet["confidence"] = "high"
    elif any(_same_title(sheet["title"], o) for o in others):
        sheet["flags"].append(f"sheet read title: {tb['sheet_title']}")
    else:
        sheet["flags"].append(f"title from sheet read; text read said {sheet['title']}")
        sheet["title"] = tb["sheet_title"]


def merge_blocks(blocks, ans):
    """A page's text after the sheet read: the PDF text layer, Gemini's lines (source 'image'), and the
    OCR lines that Gemini's lines do not cover. Gemini skips parts of dense text on sheets with no text
    layer (long notes); OCR still fills those, and is dropped wherever Gemini read the same spot."""
    img = image_blocks(ans)
    boxes = [b["box"] for b in img]
    out = [b for b in blocks if b["source"] != "ocr"]
    for b in blocks:
        if b["source"] != "ocr":
            continue
        keep = [l for l in b["lines"] if not any(_centre_in(l["box"], g, 0) or _centre_in(g, l["box"], 0) for g in boxes)]
        if keep:
            out.append({**b, "lines": keep})
    return out + img


SET_WIDE = 0.5    # a line on at least this share of a set's sheets is set-wide (project name, firm)


def clean_titles(reads, pages):
    """Gemini sometimes adds the project name to a sheet title ('GRADING PLAN\nOAKS ...'). A title part
    made only of set-wide lines (printed on most sheets of the set) is dropped. In place."""
    seen = {}
    for p in pages:
        for t in {_norm(l["text"]) for b in p["blocks"] for l in b["lines"]}:
            if len(t) >= 8:
                seen[t] = seen.get(t, 0) + 1
    wide = sorted((t for t, n in seen.items() if n >= SET_WIDE * len(pages)), key=len, reverse=True)
    for ans in reads.values():
        tb = ans["title_block"]
        title = tb["sheet_title"] or ""
        sep = " / " if " / " in title else "\n"
        parts = [x.strip() for x in title.split(sep) if x.strip()]
        keep = []
        for part in parts:
            rest = _norm(part)
            for w in wide:
                rest = rest.replace(w, "")
            if rest:
                keep.append(part)
        if keep and len(keep) < len(parts):
            tb["sheet_title"] = (" / " if sep == " / " else " ").join(keep)
        elif "\n" in title:
            tb["sheet_title"] = " ".join(parts)
