"""Step 1: every page of a PDF as text blocks with boxes, plus OCR where the PDF has no text.

General for any submitted PDF. Returns plain data; the backend stores it. Boxes are in the display
frame (rotation applied), in PDF points, as [x0, y0, x1, y1].

Where text comes from:
- The PDF text layer, line by line, with stacked CAD fractions rebuilt (phrases.lines).
- Annotations (comments typed onto the PDF), one block each.
- OCR, only where the text layer can't be trusted to hold the text: a page with almost no PDF words
  is read whole; on other pages, large images with no PDF text over them (scanned plates, pasted
  logs, photos of tables) are read. OCR lines that repeat PDF text in the same place are dropped.

OCR is the Tesseract program, run directly (not through PyMuPDF) because it then reports a confidence
per word. Trials on our samples (2026-11-05): real lettering scored a median 96; linework read as
letters scored low. Lines below MIN_LINE_CONF are dropped and each kept line stores its confidence.
Tesseract's automatic layout mode (psm 3) gave far less junk on drawings than sparse mode (psm 11).
Tesseract runs as separate processes, so pages are read in parallel; rendering stays in one thread
because PyMuPDF is not thread-safe.

Text drawn as vector outlines on a page that also has real text is not detected here; coverage
(step 7) reports it.
"""
import csv
import hashlib
import io
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

from .geometry import to_display
from .phrases import lines as pdf_lines

TEXT_WORDS = 30            # fewer PDF words than this: OCR the whole page
IMAGE_MIN_SHARE = 0.10     # an image covering at least this share of the page...
IMAGE_MAX_TEXT_SHARE = 0.15  # ...whose area is less than this share covered by PDF word boxes: OCR it
OCR_LONG_SIDE = 7000       # pixels on the long side of the OCR render (keeps big sheets readable)
OCR_DPI = (150, 300)       # render resolution limits for OCR
MIN_LINE_CONF = 60         # mean word confidence (0-100) an OCR line needs to be kept
UNREAD_CONF = 30           # below MIN_LINE_CONF but at least this, and word-like: reported as an unread area
UNREAD_WORD = re.compile(r"[A-Za-z]{3,}")
OVERLAP = 0.5              # an OCR word sharing this much of the smaller box with a PDF word repeats it
PREVIEW_LONG_SIDE = 1600   # pixels; detail views are rendered on demand from the PDF
REAL_TOKEN = re.compile(r"[A-Za-z0-9]{2,}")
TESSERACT_ARGS = ["--psm", "3", "-l", "eng", "tsv"]
OCR_CACHE = Path(__file__).resolve().parents[1] / "cache" / "ocr"   # Tesseract output by image, so a page is never read twice


def _box(rect):
    return [round(rect.x0, 2), round(rect.y0, 2), round(rect.x1, 2), round(rect.y1, 2)]


def _direction(page, d):
    """A text direction turned into the display frame."""
    m = page.rotation_matrix
    return [round(d[0] * m.a + d[1] * m.c), round(d[0] * m.b + d[1] * m.d)]


def ocr_available():
    return shutil.which("tesseract") is not None


def image_regions(page, words):
    """Large images whose area is mostly not explained by PDF text, as display-frame boxes.

    Measured by area, not word count: a full-page scan of notes with a typed title block on top has
    hundreds of PDF words over it, but they cover a small share of the image (found on a sample
    structural notes sheet that the earlier word-count rule skipped)."""
    page_area = abs(page.rect.width * page.rect.height) or 1
    found = []
    for info in page.get_image_info():
        raw = pymupdf.Rect(info["bbox"]) & page.mediabox
        if raw.is_empty or raw.get_area() / page_area < IMAGE_MIN_SHARE:
            continue
        text_area = sum(abs((w[2] - w[0]) * (w[3] - w[1])) for w in words
                        if raw.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)))
        if text_area / raw.get_area() < IMAGE_MAX_TEXT_SHARE:
            found.append(to_display(page, raw))
    return found


def _tesseract(png):
    """Lines from one image as [(words [(text, conf, left, top, right, bottom)])], pixel boxes."""
    path = OCR_CACHE / (hashlib.sha256(png + " ".join(TESSERACT_ARGS).encode()).hexdigest() + ".tsv")
    if path.exists():
        out = path.read_bytes()
    else:
        out = subprocess.run(["tesseract", "stdin", "stdout", *TESSERACT_ARGS], input=png,
                             capture_output=True, check=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
        OCR_CACHE.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f"{path.name}.{threading.get_ident()}.part")
        part.write_bytes(out)
        os.replace(part, path)   # whole file or nothing, even with pages read in parallel
    lines = {}
    for row in csv.DictReader(io.StringIO(out.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            left, top = int(row["left"]), int(row["top"])
            word = (row["text"], float(row["conf"]), left, top, left + int(row["width"]), top + int(row["height"]))
            lines.setdefault((row["block_num"], row["par_num"], row["line_num"]), []).append(word)
    return [(key[0], words) for key, words in lines.items()]


def _ocr_job(page, mode, regions):
    """Render in this thread; return what the worker thread needs: [(png, zoom, offset x, offset y)]."""
    zoom = max(OCR_DPI[0], min(OCR_DPI[1], OCR_LONG_SIDE / (max(page.rect.width, page.rect.height) / 72))) / 72
    full = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
    if mode == "full":
        return [(full.tobytes("png"), zoom, 0, 0)]
    parts = []
    for box in regions:
        area = pymupdf.IRect(int(box.x0 * zoom), int(box.y0 * zoom), int(box.x1 * zoom), int(box.y1 * zoom)) & full.irect
        if area.is_empty:
            continue
        part = pymupdf.Pixmap(full.colorspace, area)
        part.copy(full, area)
        parts.append((part.tobytes("png"), zoom, area.x0, area.y0))
    return parts


class _Grid:
    """PDF word boxes bucketed by area, so each OCR word is checked only against its neighbours."""
    CELL = 64.0

    def __init__(self, boxes):
        self.cells = {}
        for box in boxes:
            for key in self._keys(box):
                self.cells.setdefault(key, []).append(box)

    def _keys(self, box):
        c = self.CELL
        return [(i, j) for i in range(int(box.x0 // c), int(box.x1 // c) + 1)
                for j in range(int(box.y0 // c), int(box.y1 // c) + 1)]

    def repeats(self, box):
        """True if this OCR word mostly covers, or is mostly covered by, a PDF word."""
        for key in self._keys(box):
            for p in self.cells.get(key, ()):
                if box.intersects(p):
                    common = (box & p).get_area()
                    if common >= OVERLAP * min(p.get_area(), box.get_area()):
                        return True
        return False


def _runs(words, keep):
    """Split a line's words into runs of consecutive kept words."""
    runs, run = [], []
    for word, ok in zip(words, keep):
        if ok:
            run.append(word)
        elif run:
            runs.append(run)
            run = []
    return runs + [run] if run else runs


def _ocr_blocks(images, pdf_boxes):
    """Run Tesseract on the rendered images; OCR blocks in display points, plus counts and unread areas.

    Repeats of PDF text are removed word by word: Tesseract often joins text from neighbouring columns
    into one line, part already in the PDF text layer and part not, and only the new part is kept.
    Lines too unsure to keep but that look like words are returned as unread areas for a reviewer."""
    grid = _Grid(pdf_boxes)
    blocks, unread, dropped, words_kept = {}, [], 0, 0
    for n, (png, zoom, ox, oy) in enumerate(images):
        for block_no, words in _tesseract(png):
            boxes = [pymupdf.Rect(w[2] + ox, w[3] + oy, w[4] + ox, w[5] + oy) / zoom for w in words]
            keep = [not grid.repeats(b) for b in boxes]
            for run in _runs(list(zip(words, boxes)), keep):
                text = " ".join(w[0] for w, _ in run)
                conf = sum(w[1] for w, _ in run) / len(run)
                if not REAL_TOKEN.search(text):
                    continue
                box = pymupdf.Rect(min(b.x0 for _, b in run), min(b.y0 for _, b in run),
                                   max(b.x1 for _, b in run), max(b.y1 for _, b in run))
                if conf < MIN_LINE_CONF:
                    dropped += 1
                    if conf >= UNREAD_CONF and len(UNREAD_WORD.findall(text)) >= 2:
                        unread.append({"box": _box(box), "conf": round(conf)})
                    continue
                blocks.setdefault((n, block_no), []).append(
                    {"text": text, "box": _box(box), "size": round(box.height, 1), "dir": [1, 0], "conf": round(conf)})
                words_kept += len(run)
    return list(blocks.values()), words_kept, dropped, unread


def _pdf_part(page, ocr):
    """Everything that needs PyMuPDF (main thread): PDF and annotation blocks, OCR plan, rendered OCR images."""
    words = page.get_text("words")
    blocks, by_block = [], {}
    for line in pdf_lines(page):
        key = ("pdf", line.block) if line.block is not None else ("annotation", len(by_block))
        if key not in by_block:
            by_block[key] = {"source": key[0], "lines": []}
            blocks.append(by_block[key])
        by_block[key]["lines"].append({"text": line.text, "box": _box(to_display(page, line.box)), "size": line.size,
                                       "dir": _direction(page, line.dir),
                                       "font": line.font, "bold": line.bold})
    regions = image_regions(page, words)
    # Every page is read by OCR as a second reader: text can hide in pasted images of any size and in
    # lettering drawn as vector lines, and no cheap rule finds all of it (2026-11-05 check: rules based
    # on word count and image size missed ~13,000 words on one sample set).
    mode = "full" if ocr else "skipped"
    notes = [] if ocr else ["OCR not available; only the PDF text layer was read"]
    images = _ocr_job(page, "full", []) if ocr else []
    page_area = abs(page.rect.width * page.rect.height) or 1
    result = {
        "number": page.number + 1, "width": round(page.rect.width, 2), "height": round(page.rect.height, 2),
        "rotation": page.rotation, "pdf_words": len(words), "ocr": mode, "ocr_words": 0, "ocr_dropped_lines": 0,
        "image_cover": round(min(1.0, sum(r.get_area() for r in regions) / page_area), 3),
        "blocks": blocks, "notes": notes, "unread": [],
    }
    # Text OCR would repeat: PDF words, plus annotation lines (comments, stamps) that are not in the words.
    pdf_boxes = [to_display(page, w[:4]) for w in words] + [
        pymupdf.Rect(line["box"]) for b in blocks if b["source"] == "annotation" for line in b["lines"]]
    return result, images, pdf_boxes


def _finish(result, ocr_output):
    if ocr_output is not None:
        blocks, kept, dropped, unread = ocr_output
        result["blocks"] += [{"source": "ocr", "lines": group} for group in blocks]
        result["ocr_words"], result["ocr_dropped_lines"], result["unread"] = kept, dropped, unread
        if unread:
            result["notes"].append(f"{len(unread)} text area(s) OCR could not read confidently")
    if result["pdf_words"] < TEXT_WORDS and not result["ocr_words"]:
        result["notes"].append("no text found on this page (PDF text layer or OCR)")
    for n, block in enumerate(result["blocks"]):
        xs = [v for line in block["lines"] for v in (line["box"][0], line["box"][2])]
        ys = [v for line in block["lines"] for v in (line["box"][1], line["box"][3])]
        block.update(number=n, text="\n".join(line["text"] for line in block["lines"]),
                     box=[min(xs), min(ys), max(xs), max(ys)], size=block["lines"][0]["size"])
    result["text"] = "\n\n".join(b["text"] for b in result["blocks"])
    return result


def read_page(page, ocr=True):
    """One page, OCR run in this thread."""
    result, images, pdf_boxes = _pdf_part(page, ocr and ocr_available())
    return _finish(result, _ocr_blocks(images, pdf_boxes) if images else None)


def read_document(doc, ocr=True, workers=None):
    """Every page in order, as a generator. OCR runs in up to `workers` Tesseract processes at once."""
    ocr = ocr and ocr_available()
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    pending = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for page in doc:
            result, images, pdf_boxes = _pdf_part(page, ocr)
            future = pool.submit(_ocr_blocks, images, pdf_boxes) if images else None
            pending.append((result, future))
            while pending and (pending[0][1] is None or pending[0][1].done() or len(pending) > 2 * workers):
                head, job = pending.pop(0)
                yield _finish(head, job.result() if job else None)
        for head, job in pending:
            yield _finish(head, job.result() if job else None)


def preview(page):
    """JPEG of the whole page for overviews: (bytes, width px, height px)."""
    zoom = PREVIEW_LONG_SIDE / max(page.rect.width, page.rect.height)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return pix.tobytes("jpg", jpg_quality=75), pix.width, pix.height
