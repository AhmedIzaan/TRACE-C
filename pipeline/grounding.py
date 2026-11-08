"""Rules that only check Gemini's answers against things that are certain (design v2, section 9).

Gemini extracts; these rules never add items. Three checks, the same for every item type:
- grounding: our PDF/OCR text near the item's box. Found: the item takes our exact text and box (source
  pdf or ocr). Not found: it keeps Gemini's reading, marked source 'image', grounded False.
- set check: a reference resolves to a sheet in the set and, when it names a detail, to a labelled region
  on that sheet; otherwise it gets a real status (not_in_set, detail_missing).
- recall check: simple patterns over our text; lines no Gemini item covers become "possible miss" flags.
"""
import re
from collections import Counter

from .sheet_structure import NUM_ITEM, LET_ITEM, bookmark_reads, clean, norm, plain, vocab

NEAR = 0.012    # share of the sheet's long side: how far our line may sit from Gemini's box
START = 18      # characters of a note's label + first words used to find its first line
COL_GAP = 0.1   # share of a region's width: starts further right than this begin another column


def page_lines(p):
    """All our lines on a page (pdf, ocr and image), each with its source."""
    return [{**l, "source": b["source"]} for b in p["blocks"] for l in b["lines"] if clean(l["text"])]


def _near(box, line_box, pad):
    cx, cy = (line_box[0] + line_box[2]) / 2, (line_box[1] + line_box[3]) / 2
    return box[0] - pad <= cx <= box[2] + pad and box[1] - pad <= cy <= box[3] + pad


def _dist(a, b):
    return abs((a[0] + a[2]) / 2 - (b[0] + b[2]) / 2) + abs((a[1] + a[3]) / 2 - (b[1] + b[3]) / 2)


def _overlaps(box, line_box, pad):
    return line_box[0] <= box[2] + pad and line_box[2] >= box[0] - pad and line_box[1] <= box[3] + pad and line_box[3] >= box[1] - pad


def ground(key, box, lines, pad, overlap=False):
    """Our line near box whose text holds key (normalised); the closest one, or None.
    overlap: the line need only touch the box (for a key that is a whole callout, so it cannot match by chance)."""
    k = norm(key)
    if not k or not box:
        return None
    near = _overlaps if overlap else _near
    hits = [l for l in lines if near(box, l["box"], pad) and k in norm(l["text"])]
    return min(hits, key=lambda l: _dist(box, l["box"])) if hits else None


def _grounded(item, line):
    if line:
        return {"box": line["box"], "our_text": clean(line["text"]), "source": line["source"],
                "grounded": line["source"] != "image"}
    return {"box": item["box"], "our_text": None, "source": "image", "grounded": False}


# ---------------------------------------------------------------- references

def _to_page(sheet, by_number):
    to = by_number.get(plain(sheet))
    if to is None:  # OCR and Gemini read 0 as O inside a number (CO.01)
        to = by_number.get(plain(re.sub(r"(?<=[A-Z])O(?=[.\-]?\d)", "0", sheet.upper())))
    if to is None:  # punctuation printed differently (C3-02 for C-3.02): only when one sheet matches
        same = {pg for num, pg in by_number.items() if norm(num) == norm(sheet)}
        to = same.pop() if len(same) == 1 else None
    return to


def _details(detail):
    """'E & F', 'B&C', 'A AND B' name several details: one reference each."""
    parts = [x.strip() for x in re.split(r"\s*(?:&|,|\bAND\b)\s*", detail or "") if x.strip()]
    return parts if len(parts) > 1 else [detail]


def references(reads, pages, sheet_list, index_numbers=()):
    """Gemini's references, grounded and checked against the set.
    Returns [{page, text, box, kind, sheet, detail, to_page, resolved, info}] where info.status is one of
    view, sheet, not_in_set, number_typo, detail_missing, unclear, discipline, discipline_missing."""
    v = vocab()
    letters = v.get("discipline_letters", {})
    by_number = {plain(s["number"]): s["page"] for s in sheet_list if s["number"]}
    own = {s["page"]: s["number"] for s in sheet_list}
    # a view's label ("A"); a view with no label is named by its title ("TRAIL ACCESS PROFILE NO.1")
    labels = {n: {norm(r.get("label") or r.get("title")) for r in a["regions"]
                  if r.get("label") or (r.get("kind") == "view" and r.get("title"))} for n, a in reads.items()}
    in_index = {plain(x) for x in index_numbers}
    out = []
    for p in pages:
        ans = reads.get(p["number"])
        if not ans:
            continue
        lines = page_lines(p)
        pad = NEAR * max(p["width"], p["height"])
        for r in ans.get("references", []):
            if not r["box"]:
                continue
            info = {"drawn_as": "discipline" if r["kind"] == "discipline" else r["kind"], "read_text": r["text"],
                    "read_box": r["box"]}
            if r["kind"] == "discipline":
                words = re.findall(r"[A-Z]+", (r["discipline"] or r["text"]).upper())
                lets = {letters[w] for w in words if w in letters}
                sheets = sorted(s["page"] for s in sheet_list if s["number"] and s["number"][0] in lets)
                info.update(status="discipline" if sheets or not lets else "discipline_missing",
                            discipline=r["discipline"], sheets=sheets)
                line = ground(r["discipline"] or r["text"], r["box"], lines, pad)
                g = _grounded(r, line)
                info.update(g)
                if g["grounded"] and any(o["page"] == p["number"] and o["box"] == g["box"] and o["kind"] == "discipline"
                                         for o in out):
                    continue   # the same callout listed twice
                out.append({"page": p["number"], "text": g["our_text"] or r["text"], "box": g["box"], "kind": "discipline",
                            "sheet": None, "detail": r["detail"], "to_page": None, "resolved": False, "info": info})
                continue
            for detail in _details(r["detail"]):
                _sheet_ref(r, detail, dict(info), p, lines, pad, own, by_number, reads, labels, in_index, out)
    return out


def _typo(sheet, own_number, by_number):
    """A number not in the set that is one sheet's number written short: a dropped last 0 (L-2.5 for
    L-2.50) or a dropped discipline prefix (2.50 on an L sheet). The page when exactly one sheet fits."""
    tries = [sheet + "0"]
    prefix = re.match(r"[A-Z]+-?", (own_number or "").upper())
    if prefix and re.match(r"\d", sheet):
        tries += [prefix.group(0) + sheet, prefix.group(0) + sheet + "0"]
    hits = {pg for t in tries if (pg := _to_page(t, by_number)) is not None}
    return hits.pop() if len(hits) == 1 else None


def _is_view(detail, read_text, labels):
    """The detail names a labelled view: same label, or a named view the callout spells out
    ("TRAIL ACCESS PROFILE #1" for the view labelled "TRAIL ACCESS PROFILE NO.1")."""
    if norm(detail) in labels:
        return True
    said = norm(re.sub(r"#\s*", "NO", read_text or "", flags=re.I))
    return any(len(l) >= 6 and l in said for l in labels)


def _sheet_ref(r, detail, info, p, lines, pad, own, by_number, reads, labels, in_index, out):
    """One sheet/detail reference: set check, grounding, appended to out."""
    sheet = r["sheet"]
    if not sheet and detail:   # a section mark with no sheet number points to this sheet
        sheet, info["same_sheet"] = own.get(p["number"]), True
    if not sheet:
        return
    to = _to_page(sheet, by_number)
    typo = to is None
    if typo:
        to = _typo(sheet, own.get(p["number"]), by_number)
        info["in_index"] = plain(sheet) in in_index
    if to is None:
        status = "not_in_set"
    elif not detail or to not in reads:
        status = "number_typo" if typo else "sheet"
        if detail:
            info["detail_unchecked"] = True   # target sheet not read: the detail cannot be checked
    else:
        found = _is_view(detail, r["text"], labels[to])
        if typo:
            status, info["detail_found"] = "number_typo", found
        elif found:
            status = "view"
        else:   # no sheet printed and no such view here: the callout is unclear, not a missing detail
            status = "unclear" if info.get("same_sheet") else "detail_missing"
    line = ground(r["text"], r["box"], lines, pad, overlap=True) or ground(sheet, r["box"], lines, pad)
    g = _grounded(r, line)
    info.update(g, status=status)
    if g["grounded"] and any(o["page"] == p["number"] and o["box"] == g["box"] and o["sheet"] == sheet
                             and o["detail"] == detail for o in out):
        return   # the same callout listed twice
    out.append({"page": p["number"], "text": g["our_text"] or r["text"], "box": g["box"], "kind": r["kind"],
                "sheet": sheet, "detail": detail, "to_page": to, "resolved": status in ("view", "sheet"),
                "info": info})


def missed_references(pages, refs):
    """Recall check: lines our reference patterns match that no Gemini reference covers.
    Returns {page: [text, ...]}; flags only, never references."""
    v = vocab()
    out = {}
    for p in pages:
        boxes = [r["box"] for r in refs if r["page"] == p["number"]] + \
                [r["info"]["read_box"] for r in refs if r["page"] == p["number"]]
        pad = NEAR * max(p["width"], p["height"])
        for l in page_lines(p):
            t = clean(l["text"]).upper()
            if not (any(pat.search(t) for pat in v["refs_re"]) or v["discipline_re"].search(t)):
                continue
            if not any(_near(b, l["box"], pad) or _near(l["box"], b, pad) for b in boxes if b):
                out.setdefault(p["number"], []).append(clean(l["text"]))
    return out


# ---------------------------------------------------------------- notes

def _in_clip(clip, box):
    return clip[0] <= (box[0] + box[2]) / 2 <= clip[2] and clip[1] <= (box[1] + box[3]) / 2 <= clip[3]


def _find_start(note, lines, used):
    keys = [norm((note["label"] or "") + note["first_words"])[:START], norm(note["first_words"])[:START]]
    def starts(text, k):   # a short first line ("3. SEISMIC-BUILDING:") holds less than the key
        n = norm(text)
        return bool(k) and (n.startswith(k) or (len(n) >= 8 and k.startswith(n)))
    hits = [l for l in lines if id(l) not in used and any(starts(l["text"], k) for k in keys)]
    if not hits:   # a line holding the first words (label drawn apart, or OCR merged two lines)
        hits = [l for l in lines if id(l) not in used and keys[1] and keys[1] in norm(l["text"])]
    if not hits:
        return None
    return min(hits, key=lambda l: _dist(note["box"], l["box"]) if note["box"] else 0)


GAP = 2.5      # a note's lines follow each other within this many line heights


def _sheet_list(g, numbers):
    """A group whose labels are mostly the set's sheet numbers is a sheet list (an index), not notes."""
    labs = [plain(n["label"]) for n in g["notes"] if n["label"]]
    return len(labs) >= 3 and sum(l in numbers for l in labs) >= len(labs) / 2


def notes(page, region_reads, sheet_numbers=()):
    """Notes from region reads, with our text. region_reads: [(region, answer)] on this page.
    Returns [{page, heading, number, text, box, info}]; a note whose first line we do not have keeps
    Gemini's first words, source 'image'. Regions may overlap: a line starts one note only, and a
    note Gemini gave twice is kept once."""
    out, used = [], set()
    numbers = {plain(n) for n in sheet_numbers if n}
    all_lines = page_lines(page)
    for region, ans in region_reads:
        clip = ans["clip"]
        lines = [l for l in all_lines if _in_clip(clip, l["box"]) and tuple(l.get("dir") or [1, 0]) == (1, 0)]
        starts = []   # (line, note dict or None for a heading)
        for g in ans["groups"]:
            if _sheet_list(g, numbers):
                continue
            head = ground(g["heading"], clip, [l for l in lines if norm(l["text"]).startswith(norm(g["heading"]))],
                          0) if g["heading"] else None
            if head:
                used.add(id(head))
                starts.append((head, None))
            for n in g["notes"]:
                line = _find_start(n, lines, set())
                if line and id(line) in used:
                    continue   # this note was already read from another region
                if line:
                    used.add(id(line))
                elif any(norm(n["first_words"])[:START] in norm(o["text"]) for o in out if o["text"]):
                    continue   # already read from another region
                note = {"page": page["number"], "heading": clean(g["heading"]).rstrip(":") if g["heading"] else None,
                        "number": n["label"], "text": None, "box": None, "info": {}}
                starts.append((line, note))
                out.append(note)
                if not line:
                    note.update(text=n["first_words"], box=n["box"], info={"source": "image", "grounded": False})
        grounded = [(l, n) for l, n in starts if l]
        width = clip[2] - clip[0]
        body = {id(l): [l] for l, _ in grounded}
        for l in lines:
            if id(l) in used:
                continue
            owner = None
            for s, _ in grounded:
                right = [o["box"][0] for o, _ in grounded if o["box"][0] > s["box"][0] + COL_GAP * width]
                col_end = min(right) if right else clip[2]
                if s["box"][0] - 0.5 * s["size"] <= l["box"][0] < col_end and s["box"][1] <= l["box"][1] + 0.3 * l["size"]:
                    if owner is None or s["box"][1] > owner["box"][1]:
                        owner = s
            if owner is not None:
                body[id(owner)].append(l)
        for s, note in grounded:
            if note is None:
                continue
            ls = sorted(body[id(s)], key=lambda l: (l["box"][1], l["box"][0]))
            for i in range(1, len(ls)):   # stop at the first gap: lines further down belong to something else
                if ls[i]["box"][1] - ls[i - 1]["box"][3] > GAP * ls[i - 1]["size"]:
                    ls = ls[:i]
                    break
            text = clean(" ".join(l["text"] for l in ls))
            m = NUM_ITEM.match(text) or LET_ITEM.match(text)
            if m and note["number"] and norm(m.group(1)) == norm(note["number"]):
                text = m.group(2)
            note.update(text=text, box=[min(l["box"][0] for l in ls), ls[0]["box"][1], max(l["box"][2] for l in ls),
                                        max(l["box"][3] for l in ls)],
                        info={"source": s["source"], "grounded": s["source"] != "image"})
    grounded = [n for n in out if n["info"].get("grounded")]
    # a note read only as an image in one region but grounded from another is the same note
    return [n for n in out if n["info"].get("grounded")
            or not any(norm(n["text"])[:START] in norm(o["text"]) for o in grounded)]


def missed_notes(page, region_reads, notes_out):
    """Recall check: numbered/lettered lines outside every notes region read. Flags only."""
    clips = [a["clip"] for _, a in region_reads]
    out = []
    for l in page_lines(page):
        t = clean(l["text"])
        if (NUM_ITEM.match(t) or LET_ITEM.match(t)) and len(t) > 25 and not any(_in_clip(c, l["box"]) for c in clips):
            out.append(t)
    return out


# ---------------------------------------------------------------- tables

def table(page, ans):
    """A table read with each cell checked against our text inside the crop."""
    clip = ans["clip"]
    ours = norm(" ".join(l["text"] for l in page_lines(page) if _in_clip(clip, l["box"])))
    cells = [c for row in ans["header"] + ans["rows"] for c in row if norm(c)]
    found = sum(norm(c) in ours for c in cells)
    return {"page": page["number"], "title": ans["title"], "header": ans["header"], "rows": ans["rows"], "footnotes": ans["footnotes"],
            "box": ans["box"], "cells": len(cells), "cells_grounded": found}


def index_rows(tables, numbers):
    """The set's sheet index: {plain number: (number, title, page)} from the table whose first column holds
    the most of the set's sheet numbers (at least half of its rows are sheet numbers)."""
    v = vocab()
    have = {plain(n) for n in numbers if n}
    best, score = {}, 0
    for t in tables:
        rows = [r for r in t["rows"] if r and v["sheet_re"].match(clean(r[0]).upper())]
        hits = sum(plain(r[0]) in have for r in rows)
        if len(rows) >= max(5, len(t["rows"]) / 2) and hits > score:
            best = {plain(r[0]): (clean(r[0]).upper(), clean(" ".join(r[1:2])) or None, t["page"]) for r in rows}
            score = hits
    return best


# ---------------------------------------------------------------- sheet identity

def _same(a, b):
    a, b = norm(a).replace("AND", ""), norm(b).replace("AND", "")
    return bool(a and b) and (a in b or b in a)


def _title_box(title, lines, area):
    """Our lines in the title block that together spell the title: (box, share of the title covered)."""
    want = norm(title)
    parts = [l for l in lines if _in_clip(area, l["box"]) and len(norm(l["text"])) >= 3 and norm(l["text"]) in want]
    if not parts or not want:
        return None, 0.0
    got = sum(len(norm(l["text"])) for l in {norm(l["text"]): l for l in parts}.values())
    box = [min(l["box"][0] for l in parts), min(l["box"][1] for l in parts),
           max(l["box"][2] for l in parts), max(l["box"][3] for l in parts)]
    return box, min(1.0, got / len(want))


def sheets(reads, pages, outline=None, index=None):
    """Sheet identity from the sheet read's title block, checked against what is certain: our text
    (grounding), the sheet index and the PDF bookmarks. Returns one record per page:
    {page, number, title, number_box, title_box, sources, confidence, flags}."""
    marks = bookmark_reads(outline)
    index = index or {}
    out = []
    for p in pages:
        ans = reads.get(p["number"])
        tb = ans["title_block"] if ans else {}
        number, title = clean(tb.get("sheet_number") or "") or None, clean(tb.get("sheet_title") or "") or None
        lines = page_lines(p)
        blocks = [r["box"] for r in (ans or {}).get("regions", []) if r["kind"] == "title_block" and r["box"]]
        area = max(blocks, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if blocks else [0, 0, p["width"], p["height"]]
        hits = [l for l in lines if number and norm(l["text"]) == norm(number)]
        inside = [l for l in hits if _in_clip(area, l["box"])] or hits
        num_line = max(inside, key=lambda l: l["size"]) if inside else None
        title_box, covered = _title_box(title, lines, area) if title else (None, 0.0)
        bm, ix = marks.get(p["number"]), index.get(plain(number)) if number else None
        sources = {"read": {"number": number, "title": title},
                   "number_text": {"source": num_line["source"], "box": num_line["box"]} if num_line else None,
                   "title_covered": round(covered, 2),
                   "index": {"title": ix[1], "page": ix[2]} if ix else None,
                   "bookmark": {"number": bm[0], "title": bm[1]} if bm else None}
        flags = []
        if not ans:
            flags.append("sheet not read")
        if not number:
            flags.append("sheet number not found")
        elif not num_line:
            flags.append(f"sheet number {number} is not in the text (read from image)")
        if not title:
            flags.append("sheet title not found")
        if bm and number and plain(bm[0]) != plain(number):
            flags.append(f"bookmark says {bm[0]}")
        if ix and title and ix[1] and not _same(ix[1], title):
            flags.append(f"sheet index title: {ix[1]}")
        if index and number and not ix:
            flags.append(f"sheet {number} is not in the sheet index")
        number_ok = bool(num_line) or bool(bm and number and plain(bm[0]) == plain(number)) or bool(ix)
        title_ok = covered >= 0.8 or bool(ix and _same(ix[1], title)) or bool(bm and _same(bm[1], title))
        confidence = "low" if not number or not title else "high" if number_ok and title_ok else "medium"
        out.append({"page": p["number"], "number": number, "title": title,
                    "number_box": num_line["box"] if num_line else None, "title_box": title_box,
                    "sources": sources, "confidence": confidence, "flags": flags})
    dup = Counter(plain(s["number"]) for s in out if s["number"])
    for s in out:
        if s["number"] and dup[plain(s["number"])] > 1:
            s["flags"].append(f"sheet number {s['number']} used on {dup[plain(s['number'])]} pages")
            s["confidence"] = "low"
    return out
