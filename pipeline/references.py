"""References between details and sheets, both ways: where each callout points, and who calls each detail.

A callout is a bubble (4 over S-202) or written text (SEE DETAIL A, L-2.50; DETAIL B/S-1.50;
S-102 DETAIL SG2; SEE SHEET L-2.52). SEE DETAIL E with no sheet means this sheet. A detail exists on
a sheet when the sheet shows its mark: a large title letter such as A above the detail title, or
its own bubble beside a title or scale. Nothing is decided here; each callout gets a status.
"""
import re

import pymupdf

from .sheets import plain

SHEET_NO = r"[A-Z]{1,3}-?\d+(?:\.\d+)?"
# A detail id is one letter or letters with digits (A, SG2), so DETAIL IN or DETAIL OR are words, not ids.
ID = r"(?:[A-Z]{1,2}\d{1,2}|[A-Z])(?![A-Z0-9])"
IDS = rf"{ID}(?:\s*(?:,|&|AND)\s*(?:DETA?IL\s+)?{ID})*"
DETAIL_THEN_SHEET = re.compile(rf"\bDETA?ILS?\s+({IDS})(?:\s*\([^)]{{0,40}}\))?\s*(?:[,/]\s*|\s+)(?:SHEET\s+|ON\s+)?({SHEET_NO})\b")
SHEET_THEN_DETAIL = re.compile(rf"\b({SHEET_NO})\s+DETA?ILS?\s+({IDS})")
DETAIL_ONLY = re.compile(rf"\bDETA?ILS?\s+({IDS})")
SHEET_ONLY = re.compile(rf"\bSEE\s+(?:SHEET\s+)?({SHEET_NO})\b")


def ids(group):
    return re.findall(ID, re.sub(r"\bDETA?IL\b|\bAND\b", " ", group))


def callouts(phrases, this_sheet):
    found = []
    for p in phrases:
        if p["tag"] == "reference":
            found.append({"detail": p["detail"], "sheet": p["sheet"], "raw": p["text"], "kind": "bubble", "box": p["box"]})
            continue
        text = p["text"].upper()
        taken = []
        for m in DETAIL_THEN_SHEET.finditer(text):
            found += [{"detail": d, "sheet": m[2], "raw": m[0], "kind": "text", "box": p["box"]} for d in ids(m[1])]
            taken.append(range(m.start(), m.end()))
        for m in SHEET_THEN_DETAIL.finditer(text):
            if not any(m.start() in r for r in taken):
                found += [{"detail": d, "sheet": m[1], "raw": m[0], "kind": "text", "box": p["box"]} for d in ids(m[2])]
                taken.append(range(m.start(), m.end()))
        for m in DETAIL_ONLY.finditer(text):
            if not any(m.start() in r for r in taken):
                found += [{"detail": d, "sheet": this_sheet, "raw": m[0], "kind": "text, this sheet", "box": p["box"]} for d in ids(m[1])]
        for m in SHEET_ONLY.finditer(text):
            if not any(m.start() in r for r in taken):
                found.append({"detail": None, "sheet": m[1], "raw": m[0], "kind": "sheet only", "box": p["box"]})
    return found


def detail_marks(phrases, this_sheet):
    """Detail ids shown on this sheet, with the phrase that shows each."""
    marks = {}
    titles = [p for p in phrases if p["tag"] in ("title", "scale")]
    for p in phrases:
        text = p["text"].strip()
        # A large lone mark such as A or SG1 that has a title close below or beside it.
        if p["size"] >= 15 and re.fullmatch(ID, text):
            near = [t for t in titles if t is not p and len(t["text"]) > 3 and _gap(p["box"], t["box"]) < 60]
            if near:
                marks.setdefault(text, f"title mark beside {near[0]['text'][:40]!r}")
        # A typical-detail bubble with a dash for its sheet (SG1 over -), beside an underlined title.
        if re.fullmatch(ID, text) and p["size"] < 15:
            dash = [d for d in phrases if d["text"].strip() in ("-", "—") and _gap(p["box"], d["box"]) < 25]
            near = [t for t in titles if len(t["text"]) > 3 and _gap(p["box"], t["box"]) < 110]
            # The dash is sometimes a drawn line, not text; an id like SG2 right beside a title is enough.
            close = [t for t in near if _gap(p["box"], t["box"]) < 60] if re.search(r"\d", text) else []
            if near and (dash or close):
                marks.setdefault(text, f"dash bubble beside {near[0]['text'][:40]!r}")
        # The detail's own bubble, beside its title or scale.
        if p["tag"] == "reference" and plain(p["sheet"]) == plain(this_sheet):
            near = [t for t in titles if _gap(p["box"], t["box"]) < 40]
            if near:
                marks.setdefault(p["detail"], f"own bubble beside {near[0]['text'][:40]!r}")
    return marks


def _gap(a, b):
    dx = max(0, max(a.x0, b.x0) - min(a.x1, b.x1))
    dy = max(0, max(a.y0, b.y0) - min(a.y1, b.y1))
    return max(dx, dy)


def resolve(all_callouts, marks, identities, has_text):
    """Give every callout a status. identities: page -> sheet; marks: sheet -> {detail: how}."""
    by_sheet = {plain(s): page for page, s in identities.items() if s}
    for c in all_callouts:
        page = by_sheet.get(plain(c["sheet"]))
        if page is None:
            c["status"] = "sheet not in set"
        elif c["detail"] is None:
            c["status"] = "ok (sheet)"
        elif not has_text[page]:
            c["status"] = "can't check: target sheet has no text"
        elif c["detail"] in marks.get(plain(c["sheet"]), {}):
            c["status"] = "ok"
        else:
            c["status"] = "detail not found on sheet"
        c["target_page"] = page
    return all_callouts
