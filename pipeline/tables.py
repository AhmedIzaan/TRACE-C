"""Ruled tables on drawings, built from the drawn lines; cell text comes from PDF words.

PyMuPDF's table finder misses some drawing tables (S-101's bearing table came out as one cell), so
the grid is built here: horizontal and vertical segments that touch form one table, and each word
falls in the cell bounded by the nearest lines that actually reach it. Merged cells come out right
because a line that stops short doesn't split the cell it doesn't reach. Boxes are in the PDF frame.
"""
import re

import pymupdf

TOUCH = 2.0


def segments(page):
    """Horizontal (y, x0, x1) and vertical (x, y0, y1) line segments drawn on the page."""
    horizontal, vertical = [], []
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] == "l":
                pairs = [(item[1], item[2])]
            elif item[0] == "re":
                r = item[1]
                pairs = [(r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)]
            else:
                continue
            for a, b in pairs:
                if abs(a.y - b.y) < 0.5 and abs(a.x - b.x) > 5:
                    horizontal.append((a.y, min(a.x, b.x), max(a.x, b.x)))
                elif abs(a.x - b.x) < 0.5 and abs(a.y - b.y) > 5:
                    vertical.append((a.x, min(a.y, b.y), max(a.y, b.y)))
    return horizontal, vertical


def _touch(h, v):
    return h[1] - TOUCH <= v[0] <= h[2] + TOUCH and v[1] - TOUCH <= h[0] <= v[2] + TOUCH


def table_at(page, point):
    """The connected set of ruled lines whose outline holds the point, or None."""
    horizontal, vertical = segments(page)
    lines = [("h", s) for s in horizontal] + [("v", s) for s in vertical]
    parent = list(range(len(lines)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (ki, si) in enumerate(lines):
        for j in range(i + 1, len(lines)):
            kj, sj = lines[j]
            if ki != kj and _touch(si if ki == "h" else sj, sj if ki == "h" else si):
                parent[root(i)] = root(j)
    groups = {}
    for i, line in enumerate(lines):
        groups.setdefault(root(i), []).append(line)
    best = None
    for group in groups.values():
        hs = [s for k, s in group if k == "h"]
        vs = [s for k, s in group if k == "v"]
        if len(hs) < 3 or len(vs) < 2:
            continue
        box = pymupdf.Rect(min(s[1] for s in hs), min(s[0] for s in hs), max(s[2] for s in hs), max(s[0] for s in hs))
        if box.contains(point) and (best is None or box.get_area() < best[0].get_area()):
            best = (box, hs, vs)
    return best


def cells(page, table):
    """Cells as {box, text} from the words inside the table, by the nearest reaching lines."""
    box, hs, vs = table
    found = {}
    for w in page.get_text("words"):
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        if not box.contains(pymupdf.Point(cx, cy)):
            continue
        above = max((s[0] for s in hs if s[0] <= cy and s[1] - TOUCH <= cx <= s[2] + TOUCH), default=box.y0)
        below = min((s[0] for s in hs if s[0] >= cy and s[1] - TOUCH <= cx <= s[2] + TOUCH), default=box.y1)
        left = max((s[0] for s in vs if s[0] <= cx and s[1] - TOUCH <= cy <= s[2] + TOUCH), default=box.x0)
        right = min((s[0] for s in vs if s[0] >= cx and s[1] - TOUCH <= cy <= s[2] + TOUCH), default=box.x1)
        found.setdefault((round(above, 1), round(below, 1), round(left, 1), round(right, 1)), []).append(w)
    result = []
    for (y0, y1, x0, x1), words in found.items():
        words.sort(key=lambda w: (round(w[1] / 4), w[0]))
        result.append({"box": pymupdf.Rect(x0, y0, x1, y1), "text": " ".join(w[4] for w in words)})
    return sorted(result, key=lambda c: (c["box"].y0, c["box"].x0))


def read_rows(page, table):
    """Body rows: each cell with its row label, the header text above it, and which part of a wider header it is."""
    all_cells = cells(page, table)
    bands = sorted({(c["box"].y0, c["box"].y1) for c in all_cells})
    body_top = bands[-1][0]
    headers = [c for c in all_cells if c["box"].y1 <= body_top + 0.5]
    rows = []
    for band in [b for b in bands if b[0] >= body_top - 0.5]:
        row = sorted([c for c in all_cells if (c["box"].y0, c["box"].y1) == band], key=lambda c: c["box"].x0)
        label, rest = row[0]["text"], row[1:]
        out = []
        for c in rest:
            over = [h for h in headers if min(h["box"].x1, c["box"].x1) - max(h["box"].x0, c["box"].x0) > 1]
            # The nearest header above names the column; a full-width title row is not a header.
            named = [h for h in over if h["box"].width < table[0].width * 0.95]
            header = max(named, key=lambda h: h["box"].y0) if named else None
            entry = {"header": header["text"] if header else None, "raw": c["text"], "value": number(c["text"]), "box": c["box"]}
            if header:
                parts = [o for o in rest if min(header["box"].x1, o["box"].x1) - max(header["box"].x0, o["box"].x0) > 1]
                if len(parts) > 1:
                    entry["part"] = f"{parts.index(c) + 1} of {len(parts)}"
            out.append(entry)
        rows.append({"label": label, "cells": out})
    title = [h["text"] for h in headers if h["box"].width >= table[0].width * 0.95]
    return {"title": title[0] if title else None, "rows": rows}


def number(text):
    m = re.fullmatch(r"\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*", text)
    return float(m[1].replace(",", "")) if m else None
