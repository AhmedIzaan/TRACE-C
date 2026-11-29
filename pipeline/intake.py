"""Intake: the county completeness check run on upload, before any extraction.

Two levels. "blocked" stops the file or project (not a PDF, encrypted, corrupt, too big, required slot
empty). "warning" is shown to the reviewer, who may accept it (scanned pages, no bookmarks, mixed sizes,
sheet numbers missing, expired seals...). "info" is context only. No model is used.
"""
import hashlib
import re
from collections import Counter
from datetime import date

import pymupdf

from . import seals, sheets
from .text import text_pieces

MAX_MB = 250
MAX_PAGES = 1500              # pages in one file; a larger file is split by the applicant (D11)
ACTIVE = {"/JavaScript": "JavaScript", "/Launch": "a program-launch action", "/RichMedia": "embedded media", "/SubmitForm": "a form that sends data out", "/ImportData": "a form import action"}
SCRIPT_KEY = re.compile(r"/JS(?=[\s\x00()<>\[\]{}/%]|$)")
ACTION_KEY = re.compile(r"/S(?=[\s\x00()<>\[\]{}/%]|$)")
MAX_XREF_SCAN = 300_000      # objects looked at when searching for active content
DRAWING_MIN_IN = 17          # shorter side of a drawing sheet, inches (11x17 and up)
TEXT_WORDS = 30              # a page with fewer words is treated as having no text layer


def check(level, code, message, pages=None):
    item = {"level": level, "code": code, "message": message}
    if pages:
        item["pages"] = pages
    return item


def short(pages, limit=12):
    """Page list for a message: '3, 5, 9 and 4 more'."""
    head = ", ".join(map(str, pages[:limit]))
    return head + (f" and {len(pages) - limit} more" if len(pages) > limit else "")


# ---------- per file ----------

def open_upload(data, name, max_mb=MAX_MB):
    """(document or None, sha256, checks). Only the cheap checks that must run before storing."""
    digest = hashlib.sha256(data).hexdigest()
    checks = []
    if len(data) > max_mb * 1e6:
        checks.append(check("blocked", "too_big", f"File is {len(data) / 1e6:.0f} MB; the limit is {max_mb} MB."))
    if not data.startswith(b"%PDF"):
        kind = "CAD drawing" if name.lower().endswith((".dwg", ".dxf")) else "file"
        checks.append(check("blocked", "not_pdf", f"This {kind} is not a PDF. Please upload drawings and reports as PDF."))
        return None, digest, checks
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        checks.append(check("blocked", "corrupt", "The PDF could not be opened; it may be damaged."))
        return None, digest, checks
    if doc.needs_pass or doc.is_encrypted:
        checks.append(check("blocked", "encrypted", "The PDF is password protected or locked. Please upload an unlocked copy."))
        return None, digest, checks
    if len(doc) == 0:
        checks.append(check("blocked", "empty", "The PDF has no pages."))
        return None, digest, checks
    if len(doc) > MAX_PAGES:
        checks.append(check("blocked", "too_many_pages", f"The PDF has {len(doc):,} pages; the limit is {MAX_PAGES:,}. Please split it into parts."))
        return None, digest, checks
    found = active_content(doc)
    if found:
        checks.append(check("blocked", "active_content", f"The PDF contains {', '.join(sorted(found))}, which we do not accept in plans. Please save or print it to a new PDF and upload that."))
        return None, digest, checks
    return doc, digest, checks


def active_content(doc):
    """The kinds of active content in the PDF's objects (scripts, launch actions, embedded media, forms that send data), as readable names. The file is only ever rendered
    here, never run; this keeps what a county's staff download out of the plan set too. Embedded file attachments are noted by `profile` but not refused."""
    found = set()
    try:
        for xref in range(1, min(doc.xref_length(), MAX_XREF_SCAN)):
            try:
                body = doc.xref_object(xref, compressed=False)
            except Exception:
                continue
            for key, name in ACTIVE.items():
                if key in body or (key == "/JavaScript" and SCRIPT_KEY.search(body) and ACTION_KEY.search(body)):
                    found.add(name)
    except Exception:
        found.add("content we could not read safely")
    return found


def profile(doc):
    """Facts about the file that the checks and the UI use."""
    sizes, rotations, no_text = Counter(), Counter(), []
    for page in doc:
        short_in, long_in = sorted((page.rect.width / 72, page.rect.height / 72))
        sizes[f"{round(short_in)}x{round(long_in)}"] += 1
        rotations[str(page.rotation)] += 1
        if len(page.get_text("words")) < TEXT_WORDS:
            no_text.append(page.number + 1)
    meta = doc.metadata or {}
    return {
        "pages": len(doc), "sizes_in": dict(sizes), "rotations": dict(rotations),
        "pages_without_text": no_text, "bookmarks": len(doc.get_toc()),
        "producer": (meta.get("producer") or "").strip() or None,
    }


def drawing_pages(doc):
    return [p for p in doc if min(p.rect.width, p.rect.height) / 72 >= DRAWING_MIN_IN]


def sheet_numbers(doc, pages):
    """{page number: sheet number or None} from title-block text, and the sheet index page's list."""
    pieces = {p.number + 1: text_pieces(p, split_annotations=True) for p in doc}
    skip = sheets.repeated_in_corners(doc, pieces)
    found = {p.number + 1: sheets.title_block_number(p, pieces[p.number + 1], skip)[0] for p in pages}
    index_page, listed = sheets.find_index({n: pieces[n] for n in found})
    return found, index_page, listed


def file_checks(doc, kind, info, today=None):
    """Warnings and info for one stored file. `kind` is the kind of its slot (`drawings`, `report`, `other`; None when the slot is
    unknown). Adds sheet details to info for drawing sets."""
    today = today or date.today().isoformat()
    out = []
    n = info["pages"]
    blank = info["pages_without_text"]
    if len(blank) == n:
        out.append(check("warning", "scanned", "No page has a text layer (scanned or image-only). Much less can be read automatically.", blank))
    elif blank:
        level = "warning" if len(blank) > 0.1 * n else "info"
        out.append(check(level, "some_scanned", f"{len(blank)} of {n} pages have no text layer (figures, plates or scans): {short(blank)}.", blank))
    if len(info["sizes_in"]) > 1:
        sizes = ", ".join(f"{k} in ({v})" for k, v in sorted(info["sizes_in"].items(), key=lambda kv: -kv[1]))
        out.append(check("info", "mixed_sizes", f"Mixed page sizes: {sizes}."))

    if kind == "drawings":
        pages = drawing_pages(doc)
        big = {p.number for p in pages}
        small = [p.number + 1 for p in doc if p.number not in big]
        if not pages:
            out.append(check("warning", "not_drawings", "No page is drawing size (11x17 or larger). Is this the right slot?"))
            return out
        if small:
            out.append(check("warning", "small_pages", f"{len(small)} letter-size pages inside the drawing set (letters, specs or forms?): {short(small)}. Consider uploading them in their own slot.", small))
        if info["bookmarks"] == 0:
            out.append(check("warning", "no_bookmarks", "No bookmarks. Most portals ask for one bookmark per sheet (number and title)."))
        found, index_page, listed = sheet_numbers(doc, pages)
        missing = [p for p, s in found.items() if not s]
        named = {s for s in found.values() if s}
        info["sheets"] = {str(p): s for p, s in found.items()}
        info["disciplines"] = dict(Counter(re.match(r"[A-Z]+", s).group() for s in named))
        if missing:
            level = "warning" if len(missing) > 0.1 * len(pages) else "info"
            out.append(check(level, "sheet_number_missing", f"No sheet number found in the title block on {len(missing)} of {len(pages)} sheets: {short(missing)}. They may be image-only.", missing))
        dupes = sorted(s for s, c in Counter(s for s in found.values() if s).items() if c > 1)
        if dupes:
            out.append(check("warning", "duplicate_sheet_numbers", f"Sheet numbers used on more than one page: {', '.join(dupes)}."))
        if len(listed) >= 5:
            plain_named = {sheets.plain(s) for s in named}
            not_drawn = sorted(s for s in listed if sheets.plain(s) not in plain_named)
            if not_drawn and len(not_drawn) < len(listed):
                maybe = f" {len(missing)} sheets had no readable number, so some may be there as images." if missing else ""
                out.append(check("warning", "index_mismatch", f"The sheet index (page {index_page}) lists sheets not found in the set: {short(not_drawn)}.{maybe}"))
        expired = []
        for page in pages:
            for seal in seals.from_text(page):
                if seal.get("expires_iso") and seal["expires_iso"] < today:
                    expired.append((page.number + 1, seal.get("discipline"), seal["expires_iso"]))
        if expired:
            label = lambda d: re.sub(r"(ARCHITECT|ENGINEER)$", r" \1", d or "unknown discipline").lower()
            kinds = sorted({f"{label(d)} (expired {e})" for _, d, e in expired})
            out.append(check("warning", "expired_seal", f"Seal renewal date has passed on {len(expired)} sheets: {', '.join(kinds)}.", sorted({p for p, _, _ in expired})))
        out.append(check("info", "seals_text_only", "Seals printed as images are not checked at intake; they are read during extraction."))
    elif kind == "report":
        big = drawing_pages(doc)
        if len(big) > n / 2:
            out.append(check("warning", "looks_like_drawings", "Most pages are drawing size. Is this the right slot?"))
    return out


# ---------- per project ----------

def project_checks(files, slots):
    """files: [{id, slot, name, sha256, status}]; slots: the application's slots with `required` (`app/slots.py`). Checks that need the
    whole package. A required slot with no usable file is blocked or a warning, as the slot's `if_missing` says."""
    out = []
    usable = [f for f in files if f["status"] != "blocked"]
    have = Counter(f["slot"] for f in usable)
    for slot in slots:
        if slot["required"] and not have[slot["key"]]:
            out.append(check(slot["if_missing"], f"missing_{slot['key']}", f"Required document missing: {slot['label']}."))
    seen = {}
    for f in files:
        if not f["sha256"]:
            continue                       # still uploading (T3.4): not hashed yet
        if f["sha256"] in seen:
            out.append(check("warning", "duplicate_file", f"\"{f['name']}\" is the same file as \"{seen[f['sha256']]}\"."))
        seen.setdefault(f["sha256"], f["name"])
    return out


def status(checks):
    levels = {c["level"] for c in checks}
    return "blocked" if "blocked" in levels else "warnings" if "warning" in levels else "ok"
