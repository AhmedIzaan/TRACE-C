"""Step 3: structure of a drawing set, read from the stored page text (step 1 output).

- Sheet identity, references and notes come from Gemini (sheet_read, region_read) checked by
  grounding.py. Here: the vocabulary (data/sheets.yaml; the reference patterns only flag possible
  misses), PDF bookmarks naming sheets, and seals found from their ring letters.
- Citations: notes naming a report, matched to the reports in the project by date, then number.

Pure functions on page dicts ({number, width, height, blocks: [{source, lines: [{text, box, size, dir}]}]}).
Wording lives in data/sheets.yaml.
"""
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median

import yaml

from .doctype import clean, iso_dates, lines

DATA = Path(__file__).parent / "data" / "sheets.yaml"


@lru_cache(maxsize=1)
def vocab():
    v = yaml.safe_load(DATA.read_text(encoding="utf-8"))
    sheet, detail = v["sheet_number"], v["detail_id"]
    v["sheet_re"] = re.compile(rf"^{sheet}$")
    v["refs_re"] = [re.compile(p.format(sheet=sheet, detail=detail)) for p in v["references"]]
    v["discipline_re"] = re.compile(v["discipline_refs"].format(discipline="|".join(v["disciplines"])))
    v["detail_re"] = re.compile(rf"^{detail}$")
    v["cite_re"] = re.compile("|".join(re.escape(c) for c in v["citation_cues"]))
    v["unnamed_re"] = re.compile(v["unnamed_report"])
    return v


def plain(number):
    """C2 and C-2 name the same sheet."""
    return re.sub(r"[^A-Z0-9.]", "", number.upper()) if number else None


def norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def unique_lines(page):
    """Lines without exact repeats (some PDFs draw the same text twice)."""
    seen, out = set(), []
    for line in lines(page):
        key = (line["text"], tuple(round(v) for v in line["box"]))
        if key not in seen and line["text"].strip():
            seen.add(key)
            out.append(line)
    return out


# ---------------------------------------------------------------- bookmarks and seals

def bookmark_reads(outline):
    """{page: (number, title)} from the first bookmark on each page that names a sheet number."""
    v, out = vocab(), {}
    pat = re.compile(rf"(?<![A-Z0-9])({v['sheet_number']})(?![\d.])")
    for _, title, page in outline or []:
        m = pat.search(title.upper())
        if m and page not in out:
            rest = clean(re.sub(r"^[\W_]+|[\W_]+$", "", title[m.end():]))
            out[page] = (m.group(1), rest or None)
    return out


SEAL_MIN_CHARS = 10    # a professional seal's ring text is set as single letters placed around a circle
SEAL_ROUND = 0.2       # ...whose distances from the centre vary by at most this share


def _circle(points):
    """Least-squares circle through points: (cx, cy, r), or None."""
    n = len(points)
    sx = sum(x for x, _ in points); sy = sum(y for _, y in points)
    sxx = sum(x * x for x, _ in points); syy = sum(y * y for _, y in points); sxy = sum(x * y for x, y in points)
    sz = [x * x + y * y for x, y in points]
    bx = -sum(z * x for z, (x, _) in zip(sz, points)); by = -sum(z * y for z, (_, y) in zip(sz, points)); bz = -sum(sz)
    m = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]]
    det = lambda q: (q[0][0] * (q[1][1] * q[2][2] - q[1][2] * q[2][1]) - q[0][1] * (q[1][0] * q[2][2] - q[1][2] * q[2][0])
                     + q[0][2] * (q[1][0] * q[2][1] - q[1][1] * q[2][0]))
    d = det(m)
    if abs(d) < 1e-9:
        return None
    sol = []
    for k in range(3):
        q = [row[:] for row in m]
        for i, v in enumerate((bx, by, bz)):
            q[i][k] = v
        sol.append(det(q) / d)
    A, B, C = sol
    cx, cy = -A / 2, -B / 2
    r2 = cx * cx + cy * cy - C
    return (cx, cy, r2 ** 0.5) if r2 > 0 else None


def seals(page):
    """Seal stamps found from their ring of letters: [{box, chars}]. A seal drawn as an image has no
    letters in the text layer; those sheets are left to a vision read."""
    import math
    ch = [l for l in unique_lines(page) if len(clean(l["text"])) == 1 and clean(l["text"]).isalnum()
          and "conf" not in l]
    cen = [((l["box"][0] + l["box"][2]) / 2, (l["box"][1] + l["box"][3]) / 2) for l in ch]
    parent = list(range(len(ch)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(ch)):
        for j in range(i + 1, len(ch)):
            if math.dist(cen[i], cen[j]) <= 2 * max(ch[i]["size"], ch[j]["size"]):
                parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i in range(len(ch)):
        groups[find(i)].append(i)
    out = []
    for g in groups.values():
        if len(g) < SEAL_MIN_CHARS:
            continue
        size = median(ch[i]["size"] for i in g)
        fit = _circle([cen[i] for i in g])
        if not fit or not 2 * size <= fit[2] <= 20 * size:
            continue
        cx, cy, R = fit
        r = [math.dist(cen[i], (cx, cy)) for i in g]
        spread = max(abs(x - R) for x in r) / R
        angles = sorted(math.atan2(cen[i][1] - cy, cen[i][0] - cx) for i in g)
        gaps = [b - a for a, b in zip(angles, angles[1:])] + [angles[0] + 2 * math.pi - angles[-1]]
        if spread <= 2 * SEAL_ROUND and max(gaps) <= 1.5 * math.pi:  # letters along a quarter of the circle or more
            R = max(r) + size
            out.append({"box": [cx - R, cy - R, cx + R, cy + R], "chars": len(g)})
    return out


# ---------------------------------------------------------------- note line shapes (recall check, citations)

NUM_ITEM = re.compile(r"^(\d{1,2})[.)]\s+(.*)")
LET_ITEM = re.compile(r"^\(?([a-z])[.)]\s+(.*)")


def _text(line):
    t = clean(line["text"])
    return re.sub(r"^((?:[A-Z] ){3,}[A-Z])$", lambda m: m.group(1).replace(" ", ""), t)  # spaced capitals


# ---------------------------------------------------------------- citations of reports

def cited_paragraphs(pages, statements):
    """Statements plus paragraphs that name a report but sit in no note group (a lone note, a note whose
    label is missing from the text): the cue line and the lines that follow it in the same column."""
    v = vocab()
    have = defaultdict(str)
    for st in statements:
        have[st["page"]] += " " + norm(st["text"])
    out = list(statements)
    for p in pages:
        ls = [l for l in unique_lines(p) if tuple(l.get("dir") or [1, 0]) == (1, 0)]
        for l in ls:
            t = _text(l).upper()
            body = (NUM_ITEM.match(t) or LET_ITEM.match(t.lower()) and LET_ITEM.match(t.lower()))
            body = t[len(t) - len(body.group(2)):] if body else t
            if not v["cite_re"].search(t) or norm(body) in have[p["number"]]:
                continue
            para, last = [l], l
            while len(para) < 8:
                nxt = [o for o in ls if 0 <= o["box"][1] - last["box"][3] <= 0.8 * o["size"]
                       and abs(o["box"][0] - l["box"][0]) <= 3 * l["size"] and o is not last]
                if not nxt:
                    break
                last = min(nxt, key=lambda o: o["box"][1])
                if NUM_ITEM.match(_text(last)) or LET_ITEM.match(_text(last)):
                    break
                para.append(last)
            text = clean(" ".join(_text(x) for x in para))
            box = [min(x["box"][0] for x in para), para[0]["box"][1], max(x["box"][2] for x in para), para[-1]["box"][3]]
            have[p["number"]] += " " + norm(text)
            out.append({"page": p["number"], "heading": None, "number": None, "text": text, "box": box, "inferred": True})
    return out


def _report_number(text):
    return set(re.findall(r"\b[A-Z]{0,3}-?\d{3,6}(?:-\d{1,3})?-?[A-Z]{1,3}\b|\b[A-Z]{2}-\d{4,6}-\d{2}\b", text.upper()))


def citations(statements, reports):
    """Notes citing reports, one citation per cited date: [{page, text, box, target, to_report, resolved}].
    reports: [{key, firm, date, number, kind}] for the project's report documents."""
    v = vocab()
    firms = [norm(r["firm"])[:12] for r in reports if r.get("firm")]
    out = []
    for s in statements:
        text = s["text"].upper()
        if not (v["cite_re"].search(text) or v["unnamed_re"].search(text) or any(f and f in norm(text) for f in firms)):
            continue
        # Split at each date: the text up to a date names one report.
        parts, start = [], 0
        for m in re.finditer(r"(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d{1,2},\s*\d{4}|\b\d{1,2}/\d{1,2}/\d{2,4}\b", text):
            parts.append((text[start:m.end()], iso_dates(m.group(0))))
            start = m.end()
        if not parts:
            parts = [(text, [])]
        merged = {}
        for seg, dates in parts:
            k = dates[0] if dates else None
            merged[k] = (merged[k][0] + " " + seg if k in merged else seg)
        for d, seg in merged.items():
            seg = clean(seg)
            if not (v["cite_re"].search(seg) or v["unnamed_re"].search(seg) or any(f and f in norm(seg) for f in firms)) and not d:
                continue
            hit = [r for r in reports if d and r.get("date") == d] if d else []
            if not hit and not d:
                nums = _report_number(seg)
                hit = [r for r in reports if r.get("number") and r["number"].upper() in nums]
                if not hit and len(reports) == 1 and v["unnamed_re"].search(seg):
                    hit = reports
            to = hit[0]["key"] if len(hit) == 1 else None
            out.append({"page": s["page"], "text": seg, "box": s["box"], "target": {"date": d, "numbers": sorted(_report_number(seg))},
                        "to_report": to, "resolved": to is not None})
    return out
