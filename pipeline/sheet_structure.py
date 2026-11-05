"""Step 3: structure of a drawing set, read from the stored page text (step 1 output).

- Sheet identity. The title block is found by repetition: the labels that recur on the edge of most
  sheets. Sets with several consultants' borders give several groups of sheets, each with its own
  title block. The sheet number is the number-shaped text that sits at the same spot on most sheets
  of a group; the title is the large text in the title block that changes from sheet to sheet.
  The sheet index (a cover-sheet table) and the PDF bookmarks are second sources; agreement sets the
  confidence, disagreement is flagged, never guessed away.
- Cross-references: written ones (SEE DETAIL A, L-2.50; 3/S-501; REFER TO SHEET S-101) and bubbles
  (a detail id stacked over a sheet number), resolved to the page of that sheet.
- Notes: headed groups of numbered notes become statements (heading, note label, text, box).
- Citations: notes naming a report, matched to the reports in the project by date, then number.

Pure functions on page dicts ({number, width, height, blocks: [{source, lines: [{text, box, size, dir}]}]}).
Wording lives in data/sheets.yaml.
"""
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median

import yaml

from .doctype import clean, iso_dates, lines

DATA = Path(__file__).parent / "data" / "sheets.yaml"
LABEL_SHARE = 0.5      # text on at least this share of a group's sheets is a title-block label, not content
GROUP_MATCH = 0.35     # a sheet joins a group when it carries this share of the group's labels
NUMBER_NEAR = 0.04     # a sheet number must sit within this share of the page from the group's usual spot
TITLE_SIZE_TOL = 0.15  # title lines: within this share of the group's title text size
INDEX_MIN = 5          # a page listing at least this many of the set's sheet numbers is a sheet index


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


def rel(page, line):
    x0, y0, x1, y1 = line["box"]
    return (x0 + x1) / 2 / page["width"], (y0 + y1) / 2 / page["height"]


def on_edge(page, line):
    x, y = rel(page, line)
    return x >= vocab()["edge_right"] or y >= vocab()["edge_bottom"]


def is_number(text):
    return bool(vocab()["sheet_re"].match(clean(text).upper()))


# ---------------------------------------------------------------- title blocks and sheet identity

def _edge_texts(page):
    return {norm(l["text"]) for l in unique_lines(page) if on_edge(page, l) and len(norm(l["text"])) >= 3
            and not is_number(l["text"])}


def border_groups(pages):
    """Sheets that share a title block, by the edge labels they share. [(pages, labels)]"""
    sigs = {p["number"]: _edge_texts(p) for p in pages}
    common = Counter(t for s in sigs.values() for t in s)
    groups = []  # [pages, labels]
    for p in pages:
        sig = {t for t in sigs[p["number"]] if common[t] >= 2}
        best = max(groups, key=lambda g: len(sig & g[1]) / (len(g[1]) or 1), default=None)
        if best and best[1] and len(sig & best[1]) / len(best[1]) >= GROUP_MATCH:
            best[0].append(p)
            counts = Counter(t for q in best[0] for t in sigs[q["number"]] & {u for u in common if common[u] >= 2})
            best[1] = {t for t, c in counts.items() if c >= max(2, LABEL_SHARE * len(best[0]))}
        else:
            groups.append([[p], sig])
    return [(g, labels) for g, labels in groups]


CONNECTORS = {"&", "AND", "-", "+", "/"}


def _inside(page, line, areas):
    x, y = rel(page, line)
    return any(a[0] <= x <= a[2] and a[1] <= y <= a[3] for a in areas)


def _spot(page, line):
    x, y = rel(page, line)
    return round(x / 0.02), round(y / 0.02)


def _centre(page, box):
    return (box[0] + box[2]) / 2 / page["width"], (box[1] + box[3]) / 2 / page["height"]


def _same_title(a, b):
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 6 and (a in b or b in a)))


def title_block_reads(group, labels, index=None):
    """{page number: {number, number_box, title, title_box}} for one border group.

    Number: the largest number-shaped text on the edge, at the group's usual number spot.
    Title: a run of stacked lines on the edge that changes from sheet to sheet, at the group's usual
    offset from the number. The offset is learned from sheets whose title the sheet index confirms;
    without an index, from the largest varying run next to the number."""
    index = index or {}
    v = vocab()
    out = {p["number"]: {"number": None, "number_box": None, "title": None, "title_box": None} for p in group}
    # Labels are judged by spot, not by text alone: a title can also appear as a label elsewhere
    # (a revision row naming the sheet's building).
    page_lines = {p["number"]: [l for l in unique_lines(p) if on_edge(p, l)] for p in group}
    # Text at the same spot on most sheets of the group (project name, firm, job number) is border.
    spots = Counter(k for p in group for k in {(norm(l["text"]), _spot(p, l)) for l in page_lines[p["number"]]})
    fixed = lambda p, l: len(group) > 2 and spots[(norm(l["text"]), _spot(p, l))] > LABEL_SHARE * len(group)

    # Sheet number
    nums = {p["number"]: [l for l in page_lines[p["number"]] if is_number(l["text"]) and not fixed(p, l)
                          and norm(l["text"]) not in labels] for p in group}
    top = [(_spot(p, max(nums[p["number"]], key=lambda l: l["size"])), p) for p in group if nums[p["number"]]]
    if top:
        (qx, qy), _ = Counter(s for s, _ in top).most_common(1)[0]
        sx, sy = qx * 0.02, qy * 0.02
        for p in group:
            near = [l for l in nums[p["number"]] if abs(rel(p, l)[0] - sx) <= NUMBER_NEAR and abs(rel(p, l)[1] - sy) <= NUMBER_NEAR]
            if near:
                best = max(near, key=lambda l: (l["size"], -abs(rel(p, l)[0] - sx) - abs(rel(p, l)[1] - sy)))
                out[p["number"]].update(number=clean(best["text"]).upper(), number_box=best["box"], number_size=best["size"])

    # Title
    # Runs are built from all non-label lines; a run is border when the whole run repeats at one spot
    # (a title's first line may repeat on sheets of the same building while the run as a whole does not).
    every = {}
    for p in group:
        r = out[p["number"]]
        cands = [l for l in page_lines[p["number"]] if l["box"] != r["number_box"] and _title_text(l)
                 and not (norm(l["text"]) in labels and fixed(p, l))]
        every[p["number"]] = _title_runs(p, cands)
    run_key = lambda p, r: (norm(r[0]), tuple(round(c / 0.02) for c in _centre(p, r[1])))
    run_count = Counter(k for p in group for k in {run_key(p, r) for r in every[p["number"]]})
    runs = {p["number"]: ([r for r in every[p["number"]] if len(group) <= 2 or run_count[run_key(p, r)] <= LABEL_SHARE * len(group)],
                          every[p["number"]]) for p in group}
    anchor = lambda p: out[p["number"]]["number_box"]
    offsets, sizes = [], []
    for p in group:
        ix = index.get(plain(out[p["number"]]["number"])) if out[p["number"]]["number"] else None
        if ix and anchor(p):
            hit = [r for r in runs[p["number"]][1] if _same_title(r[0], ix[0])]
            if hit:
                h = max(hit, key=lambda r: r[2])
                (nx, ny), (tx, ty) = _centre(p, anchor(p)), _centre(p, h[1])
                offsets.append((tx - nx, ty - ny)); sizes.append(h[2])
    if not offsets:  # no index: the largest varying run nearest the number
        for p in group:
            rs = runs[p["number"]][0]
            if rs and anchor(p):
                big = max(r[2] for r in rs)
                (nx, ny) = _centre(p, anchor(p))
                h = min([r for r in rs if r[2] >= (1 - TITLE_SIZE_TOL) * big],
                        key=lambda r: abs(_centre(p, r[1])[0] - nx) + abs(_centre(p, r[1])[1] - ny))
                (tx, ty) = _centre(p, h[1])
                offsets.append((tx - nx, ty - ny)); sizes.append(h[2])
    if not offsets:
        return out
    ox, oy = median(o[0] for o in offsets), median(o[1] for o in offsets)
    size = median(sizes)
    for p in group:
        varying, every = runs[p["number"]]
        if anchor(p):
            nx, ny = _centre(p, anchor(p))
        else:  # no number found: the group's usual number spot
            nx, ny = (sx, sy) if top else (None, None)
        if nx is None:
            continue
        want = (nx + ox, ny + oy)
        dist = lambda r: abs(_centre(p, r[1])[0] - want[0]) + abs(_centre(p, r[1])[1] - want[1])
        for pool in (varying, every):  # a title repeated on every sheet (one-building sets) is still a title
            ok = [r for r in pool if abs(r[2] - size) <= 0.35 * size and dist(r) <= 0.08]
            if ok:
                text, box, _ = min(ok, key=dist)
                out[p["number"]].update(title=text, title_box=box)
                break
    return out


def _title_text(line):
    t = clean(line["text"])
    if t.upper() in CONNECTORS:
        return True
    return len(norm(t)) >= 3 and not is_number(t) and not iso_dates(t) and not t.endswith(":") \
        and not re.search(r"\b(?:SCALE|DATE|DRAWN|CHECKED|JOB|PROJECT NO|SHEET NO)\b", t.upper())


def _size_bands(ls):
    """Lines split into bands of similar text size (neighbours within TITLE_SIZE_TOL)."""
    ls = sorted(ls, key=lambda l: l["size"])
    bands, band = [], []
    for l in ls:
        if band and l["size"] > band[-1]["size"] * (1 + TITLE_SIZE_TOL):
            bands.append(band)
            band = []
        band.append(l)
    return bands + ([band] if band else [])


def _title_runs(page, cands):
    """Groups of same-size lines stacked together (a title over two or three lines): [(text, box, size)].
    PDF text is preferred over OCR text when both are there (OCR can pick up drawing content).
    A connector line ('&') joins the run it sits in whatever its size."""
    if any("conf" not in l for l in cands):
        cands = [l for l in cands if "conf" not in l]
    conn = [l for l in cands if clean(l["text"]).upper() in CONNECTORS]
    words = [l for l in cands if clean(l["text"]).upper() not in CONNECTORS]
    out = []
    by_dir = defaultdict(list)
    for l in words:
        by_dir[tuple(l.get("dir") or [1, 0])].append(l)
    for d, dl in by_dir.items():
        across = 0 if d[0] == 0 else 1  # vertical text stacks along x, horizontal along y
        along = 1 - across
        for band in _size_bands(dl):
            size = median(l["size"] for l in band)
            ls = band + [c for c in conn if tuple(c.get("dir") or [1, 0]) == d]
            parent = list(range(len(ls)))

            def find(i):
                while parent[i] != i:
                    parent[i] = parent[parent[i]]
                    i = parent[i]
                return i
            for i, a in enumerate(ls):
                for j in range(i + 1, len(ls)):
                    b = ls[j]
                    gap = max(a["box"][across], b["box"][across]) - min(a["box"][across + 2], b["box"][across + 2])
                    ov = min(a["box"][along + 2], b["box"][along + 2]) - max(a["box"][along], b["box"][along])
                    short = min(a["box"][along + 2] - a["box"][along], b["box"][along + 2] - b["box"][along])
                    if gap <= 0.8 * size and ov >= 0.3 * short:
                        parent[find(i)] = find(j)
            groups = defaultdict(list)
            for i, l in enumerate(ls):
                groups[find(i)].append(l)
            for run in groups.values():
                if all(clean(l["text"]).upper() in CONNECTORS for l in run):
                    continue
                run.sort(key=lambda l: -l["box"][0] if d == (0, 1) else l["box"][across])
                text = clean(" ".join(l["text"] for l in run))
                box = [min(l["box"][0] for l in run), min(l["box"][1] for l in run),
                       max(l["box"][2] for l in run), max(l["box"][3] for l in run)]
                out.append((text, box, size))
    out.sort(key=lambda r: -r[2])
    return out


def sheet_index(pages, numbers):
    """{plain number: (title, page)} from pages that list many of the set's sheet numbers in a table."""
    known = {plain(n) for n in numbers if n}
    found = {}
    for p in pages:
        ls = unique_lines(p)
        hits = [l for l in ls if is_number(l["text"]) and plain(clean(l["text"])) in known]
        if len({plain(clean(l["text"])) for l in hits}) < INDEX_MIN:
            continue
        for h in hits:
            cy, hgt = (h["box"][1] + h["box"][3]) / 2, h["box"][3] - h["box"][1]
            right = [l for l in ls if l is not h and l["box"][0] >= h["box"][2] - 1 and abs((l["box"][1] + l["box"][3]) / 2 - cy) <= 0.6 * hgt
                     and not is_number(l["text"]) and l["box"][0] - h["box"][2] < 40 * hgt]
            if right:
                t = min(right, key=lambda l: l["box"][0])
                found.setdefault(plain(clean(h["text"])), (clean(t["text"]), p["number"]))
    return found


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


def sheets(pages, outline=None):
    """One record per drawing page: number, title, boxes, what each source says, confidence, flags."""
    groups = border_groups(pages)
    marks = bookmark_reads(outline)
    first = [r["number"] for g, labels in groups for r in title_block_reads(g, labels).values()]
    index = sheet_index(pages, first + [m[0] for m in marks.values()])
    reads = {}
    for group, labels in groups:
        for n, r in title_block_reads(group, labels, index).items():
            r["group_size"] = len(group)
            reads[n] = r
    out = []
    for p in pages:
        r, flags = reads[p["number"]], []
        bm = marks.get(p["number"])
        ix = index.get(plain(r["number"])) if r["number"] else None
        sources = {"title_block": {"number": r["number"], "title": r["title"]},
                   "index": {"title": ix[0], "page": ix[1]} if ix else None,
                   "bookmark": {"number": bm[0], "title": bm[1]} if bm else None}
        number, title = r["number"], r["title"]
        if not number and bm:
            number, flags = bm[0], flags + ["sheet number from bookmark only"]
        if not title and ix:
            title, flags = ix[0], flags + ["title from sheet index only"]
        agree = sum(1 for s in (bm and bm[0], ix and r["number"]) if s and plain(s) == plain(number))
        if bm and number and plain(bm[0]) != plain(number):
            flags.append(f"bookmark says {bm[0]}")
        if ix and title and norm(ix[0]) != norm(title):
            flags.append(f"sheet index title: {ix[0]}")
        if not number:
            flags.append("sheet number not found")
        if not title:
            flags.append("sheet title not found")
        if r["group_size"] == 1:
            flags.append("title block not confirmed by other sheets")
        confidence = "low" if not number or not title else "high" if agree >= 1 and len(flags) == 0 else "medium"
        out.append({"page": p["number"], "number": number, "title": title, "number_box": r["number_box"],
                    "title_box": r["title_box"], "sources": sources, "confidence": confidence, "flags": flags})
    dup = Counter(plain(s["number"]) for s in out if s["number"])
    for s in out:
        if s["number"] and dup[plain(s["number"])] > 1:
            s["flags"].append(f"sheet number {s['number']} used on {dup[plain(s['number'])]} pages")
            s["confidence"] = "low"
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


# ---------------------------------------------------------------- cross-references

def references(pages, sheet_list):
    """Callouts on each page: [{page, text, box, kind, sheet, detail, to_page, resolved}]."""
    v = vocab()
    by_number = {plain(s["number"]): s["page"] for s in sheet_list if s["number"]}
    own = {s["page"]: s.get("number_box") for s in sheet_list}
    out = []

    def add(page, text, box, kind, sheet, detail):
        to = by_number.get(plain(sheet)) if sheet else None
        if sheet and to is None:  # OCR reads 0 as O inside a number (CO.01): accepted only if it then resolves
            to = by_number.get(plain(re.sub(r"(?<=[A-Z])O(?=[.\-]?\d)", "0", sheet.upper())))
        out.append({"page": page, "text": text, "box": box, "kind": kind, "sheet": sheet, "detail": detail,
                    "to_page": to, "resolved": to is not None})

    for p in pages:
        ls = unique_lines(p)
        for l in ls:
            if l["box"] == own.get(p["number"]):
                continue
            text, taken = clean(l["text"]).upper(), []
            for pat in v["refs_re"]:
                for m in pat.finditer(text):
                    if any(a <= m.start() < b for a, b in taken):
                        continue
                    taken.append((m.start(), m.end()))
                    d = m.groupdict()
                    add(p["number"], m.group(0), l["box"], "text", d["sheet"], d.get("detail"))
            for m in v["discipline_re"].finditer(text):
                if not any(a <= m.start() < b for a, b in taken):
                    add(p["number"], m.group(0), l["box"], "discipline", None, None)
            # A reference wrapped over two lines ('... SEE' / 'SHEET L-2.52 FOR ...'): the end of the line
            # just above, in the same column, is put in front; only matches that cross the break count.
            up = _line_above(l, ls)
            if up:
                head = " ".join(clean(up["text"]).upper().split()[-3:]) + " "
                joined = head + text
                for pat in v["refs_re"]:
                    for m in pat.finditer(joined):
                        if m.start() < len(head) <= m.end() - 1 and m.end() > len(head) + 1:
                            d = m.groupdict()
                            box = [min(up["box"][0], l["box"][0]), up["box"][1], max(up["box"][2], l["box"][2]), l["box"][3]]
                            add(p["number"], m.group(0), box, "text", d["sheet"], d.get("detail"))
        # Bubbles: a detail id with a sheet number right under it, centred on it.
        ids = [l for l in ls if v["detail_re"].match(clean(l["text"]).upper())]
        nums = [l for l in ls if is_number(l["text"]) and l["box"] != own.get(p["number"])]
        for i in ids:
            h = i["box"][3] - i["box"][1]
            cx = (i["box"][0] + i["box"][2]) / 2
            under = [n for n in nums if 0 <= n["box"][1] - i["box"][3] <= 0.8 * h
                     and abs((n["box"][0] + n["box"][2]) / 2 - cx) <= 0.8 * h and abs(n["size"] - i["size"]) <= 0.3 * i["size"]]
            if under:
                n = under[0]
                box = [min(i["box"][0], n["box"][0]), i["box"][1], max(i["box"][2], n["box"][2]), n["box"][3]]
                add(p["number"], f"{clean(i['text'])} {clean(n['text'])} (bubble)", box, "bubble", clean(n["text"]).upper(), clean(i["text"]).upper())
    return out


def _line_above(line, ls):
    """The line right above, in the same column (starts within a few characters, gap under one line)."""
    x0, y0, s_ = line["box"][0], line["box"][1], line["size"]
    up = [o for o in ls if o is not line and 0 <= y0 - o["box"][3] <= 0.8 * s_ and abs(o["box"][0] - x0) <= 3 * s_
          and tuple(o.get("dir") or [1, 0]) == tuple(line.get("dir") or [1, 0]) == (1, 0)]
    return max(up, key=lambda o: o["box"][3]) if up else None


# ---------------------------------------------------------------- notes

NUM_ITEM = re.compile(r"^(\d{1,2})[.)]\s+(.*)")
LET_ITEM = re.compile(r"^\(?([a-z])[.)]\s+(.*)")
NUM_HEAD = re.compile(r"^(\d{1,2})[.)]\s+([A-Z][A-Z0-9 ,&/()'\-]{2,60})$")


def _text(line):
    t = clean(line["text"])
    return re.sub(r"^((?:[A-Z] ){3,}[A-Z])$", lambda m: m.group(1).replace(" ", ""), t)  # spaced capitals


def _caps_heading(t):
    return 2 < len(t) <= 60 and t == t.upper() and re.search(r"[A-Z]{3}", t) and not t.endswith((".", ","))         and not re.match(r"^[\d(]", t) and not re.search(r"[|=]|:.", t)         and not NUM_ITEM.match(t) and not LET_ITEM.match(t) and len(t.split()) <= 8


def _first_label(line, others, gap=10):
    """The first numbered or lettered line under this one in the same column (a lead-in may come first)."""
    x0, y1, s = line["box"][0], line["box"][3], line["size"]
    under = [o for o in others if o is not line and 0 <= o["box"][1] - y1 <= gap * s and -2 * s <= o["box"][0] - x0 <= 6 * s
             and (NUM_ITEM.match(_text(o)) or LET_ITEM.match(_text(o)))]
    return min(under, key=lambda o: o["box"][1]) if under else None


def notes(pages):
    """Headed, numbered notes: [{page, heading, number, text, box}].

    Two layouts: a heading in capitals over notes 1, 2, 3...; or a numbered heading (1. GENERAL) over
    notes a, b, c... Lines are matched by position, since stored line order does not follow columns.
    Labels must run in order; a line that only looks like the next label (a wrapped 'GRADE 33.') or a
    sub-list inside a note is part of the note."""
    out = []
    for p in pages:
        ls = [l for l in unique_lines(p) if tuple(l.get("dir") or [1, 0]) == (1, 0)]
        heads = []
        for l in ls:
            t = _text(l)
            nxt = _first_label(l, ls)
            nt = _text(nxt) if nxt else ""
            nh = NUM_HEAD.match(t)
            if nh and LET_ITEM.match(nt) and LET_ITEM.match(nt).group(1) in "ab":
                heads.append((l, nh.group(2), True))
            elif _caps_heading(t) and LET_ITEM.match(nt) and LET_ITEM.match(nt).group(1) == "a":
                heads.append((l, t.rstrip(":"), True))
            elif _caps_heading(t) and NUM_ITEM.match(nt) and NUM_ITEM.match(nt).group(1) == "1":
                heads.append((l, t.rstrip(":"), False))
        if not heads:
            continue
        # On a notes sheet, a heading whose labels are not in the text layer (drawn as graphics): a short
        # line in capitals with an indented paragraph under it. Its notes are its paragraphs.
        style = any(h[2] is True for h in heads)  # the sheet's main notes are lettered under numbered headings
        taken = {id(h[0]) for h in heads}
        for l in ls:
            t = _text(l)
            if not style or id(l) in taken or not _caps_heading(t) or NUM_HEAD.match(t) or re.search(r"\d", t):
                continue
            s_ = l["size"]
            under = [o for o in ls if 0 <= o["box"][1] - l["box"][3] <= 4.5 * s_ and 0.8 * s_ <= o["box"][0] - l["box"][0] <= 4 * s_]
            over = [o for o in ls if 0 <= l["box"][1] - o["box"][3] <= 1.2 * s_ and abs(o["box"][0] - l["box"][0]) <= 4 * s_]
            if under and not over and not (NUM_ITEM.match(_text(under[0])) or LET_ITEM.match(_text(under[0]))):
                heads.append((l, t.rstrip(":"), "paragraphs:" + ("let" if style else "num")))
        head_lines = {id(h[0]) for h in heads}
        groups = defaultdict(list)
        for l in ls:
            if id(l) in head_lines:
                continue
            x0, y0, s = l["box"][0], l["box"][1], l["size"]
            above = [h for h in heads if h[0]["box"][3] <= y0 + 1 and -6 * s <= x0 - h[0]["box"][0] <= 6 * s]
            if above:
                groups[id(min(above, key=lambda h: y0 - h[0]["box"][3])[0])].append((0, y0, l))
            else:
                # No heading above in this column: the notes may continue from the column to the left,
                # under that column's lowest heading.
                left = [h for h in heads if h[0]["box"][0] < x0 - 20 * s]
                if left:
                    h = max(left, key=lambda h: (round(h[0]["box"][0] / (20 * s)), h[0]["box"][1]))
                    groups[id(h[0])].append((1, y0, l))
        for h, heading, lettered in heads:
            col = _reading_order(groups[id(h)])
            if isinstance(lettered, str):  # unlabeled: one note per paragraph, labels counted in print order
                _paragraph_notes(p["number"], heading, col, lettered.endswith("let"), out)
                continue
            last, cur = 0, None
            first = next((LET_ITEM.match(_text(l)).group(1) for l in col if LET_ITEM.match(_text(l))), "a") if lettered else "1"
            for l in col:
                t = _text(l)
                m = (LET_ITEM if lettered else NUM_ITEM).match(t)
                want = chr(ord(first) + last) if lettered else str(last + 1)
                if m and m.group(1) == want and (cur is None or l["box"][0] <= cur["x0"] + l["size"] or l["box"][1] < cur["box"][1]):
                    last += 1
                    cur = {"page": p["number"], "heading": heading, "number": m.group(1), "text": m.group(2),
                           "box": list(l["box"]), "x0": l["box"][0]}
                    out.append(cur)
                elif cur and -1.2 * l["size"] <= l["box"][1] - cur["box"][3] <= 2.5 * l["size"] and abs(l["box"][0] - cur["x0"]) <= 8 * l["size"]:
                    cur["text"] += " " + t
                    b = cur["box"]
                    cur["box"] = [min(b[0], l["box"][0]), b[1], max(b[2], l["box"][2]), max(b[3], l["box"][3])]
    for n in out:
        n.pop("x0", None)
    return out


def _reading_order(entries):
    """(part, y, line) entries in reading order: part (own column first, then continued), then rows
    top to bottom, left to right within a row (a bullet and its text share a row)."""
    out = []
    for part in sorted({e[0] for e in entries}):
        ls = sorted((e[2] for e in entries if e[0] == part), key=lambda l: l["box"][1])
        row = []
        for l in ls:
            if row and l["box"][1] - row[0]["box"][1] > 0.5 * min(l["size"], row[0]["size"]):
                out += sorted(row, key=lambda o: o["box"][0])
                row = []
            row.append(l)
        out += sorted(row, key=lambda o: o["box"][0])
    return out


def _paragraph_notes(page, heading, col, lettered, out):
    """Notes whose labels are not in the text: split the column at blank-line gaps; stop at the next heading."""
    if not col:
        return
    pitch = median([b["box"][1] - a["box"][1] for a, b in zip(col, col[1:]) if 0 < b["box"][1] - a["box"][1] < 3 * a["size"]] or [col[0]["size"] * 1.5])
    x_body = min(l["box"][0] for l in col[:3])
    paras, cur, prev = [], None, None
    for l in col:
        if l["box"][0] < x_body - 0.5 * l["size"]:
            break  # outdented: a new heading or another block
        if prev is not None and l["box"][1] - prev["box"][1] > 4 * pitch:
            break
        if prev is None or l["box"][1] - prev["box"][1] > 1.5 * pitch:
            cur = {"page": page, "heading": heading, "text": _text(l), "box": list(l["box"]), "inferred": True}
            paras.append(cur)
        else:
            cur["text"] += " " + _text(l)
            b = cur["box"]
            cur["box"] = [min(b[0], l["box"][0]), b[1], max(b[2], l["box"][2]), max(b[3], l["box"][3])]
        prev = l
    for i, para in enumerate(paras):
        para["number"] = chr(ord("a") + i) if lettered else str(i + 1)
        out.append(para)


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
