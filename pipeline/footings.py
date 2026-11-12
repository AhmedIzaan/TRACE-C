"""PROTOTYPE (Oaks method trials, see docs/archive/AUDIT_STEP0.md): contains sample-fitted rules. Platform code must not import this.

Footing sizes from foundation plans and footing details, by rules, then checked against the minimums.

A foundation plan gives each footing's width (a dimension labeled FTG) and its top (TOF, from the
reference finish floor). The plan's reference bubbles point to the footing detail, which gives the
thickness (a dimension labeled THK). Depth of the bottom below the floor = thickness - TOF.
Where a plan labels no FTG width, the footing width is taken as the smaller of the plan's largest
horizontal and vertical dimensions, and the fact says so.
"""
import math
import re

from . import values
from .geometry import center, to_display
from .phrases import read_phrases

NEAR_LABEL = 35   # points from a dimension to its FTG label
NEAR_TOF = 30     # points from a -6" dimension to the TOF under it


def _distance(a, b):
    ca, cb = center(a), center(b)
    return math.hypot(ca.x - cb.x, ca.y - cb.y)


def _signed_inches(text):
    found = values.lengths(text)
    if not found:
        return None
    sign = -1 if text.strip().startswith("-") else 1
    return sign * found[0]["inches"]


def views_with_phrases(page, views):
    """Phrases with display boxes, each given to the smallest view box holding its center."""
    phrases = read_phrases(page)
    for p in phrases:
        p["display"] = to_display(page, p["box"])
    for v in views:
        v["phrases"] = []
    for p in phrases:
        holding = [v for v in views if v["box"].contains(center(p["display"]))]
        if holding:
            min(holding, key=lambda v: v["box"].get_area())["phrases"].append(p)
    return views


def read_plan(view, sheet, page_number):
    """Widths, tops of footing and referenced details from one foundation plan view."""
    phrases = view["phrases"]
    labels = [p for p in phrases if re.match(r"^FTG\b", p["text"].upper())]
    widths = []
    for p in phrases:
        if p["tag"] == "dimension" and p.get("inches") and labels and \
                min(_distance(p["display"], q["display"]) for q in labels) <= NEAR_LABEL:
            widths.append({"inches": p["inches"], "raw": p["text"], "how": "dimension labeled FTG"})
    if not widths:
        flat = [p for p in phrases if p["tag"] == "dimension" and p.get("inches")]
        across = [p for p in flat if p["dir"][1] == 0]
        up = [p for p in flat if p["dir"][1] != 0]
        if across and up:
            a, b = max(across, key=lambda p: p["inches"]), max(up, key=lambda p: p["inches"])
            w = min(a, b, key=lambda p: p["inches"])
            widths.append({"inches": w["inches"], "raw": f"{a['text']} x {b['text']}",
                           "how": "no FTG label; smaller of the plan's overall dimensions"})
    tops = []
    for p in phrases:
        text = p["text"].upper()
        if "TOF" not in text or len(text) > 20:
            continue
        own = _signed_inches(p["text"])
        if own is not None:
            tops.append({"inches": own, "raw": p["text"]})
            continue
        above = [q for q in phrases if q["tag"] == "dimension" and _distance(q["display"], p["display"]) <= NEAR_TOF]
        if above:
            q = min(above, key=lambda q: _distance(q["display"], p["display"]))
            tops.append({"inches": _signed_inches(q["text"]), "raw": f"{q['text']} TOF"})
    details = sorted({(p["detail"], p["sheet"]) for p in phrases if p["tag"] == "reference"})
    return {"sheet": sheet, "page": page_number, "view": view["title"], "widths": widths, "tops": tops, "details": details}


def read_detail(view):
    """Thickness from a footing detail: a dimension labeled THK."""
    return [{"inches": p["inches"], "raw": p["text"]} for p in view["phrases"]
            if p["tag"] == "dimension" and p.get("inches") and "THK" in p["text"].upper()]


def footings(pages):
    """pages: [(page, sheet name, views)] where views are [{number, title, box}]. One record per foundation plan."""
    details, plans = {}, []
    for page, sheet, views in pages:
        for v in views_with_phrases(page, views):
            title = (v.get("title") or "").upper()
            if "FOOTING DETAIL" in title and v.get("number"):
                details[(str(v["number"]), sheet)] = {"title": v["title"], "thickness": read_detail(v)}
            elif "FOUNDATION PLAN" in title:
                plans.append(read_plan(v, sheet, page.number + 1))
    for plan in plans:
        plan["footing_details"] = [{"ref": f"{d}/{s}", **details[(d, s)]} for d, s in plan["details"] if (d, s) in details]
        thick = [t["inches"] for d in plan["footing_details"] for t in d["thickness"]]
        plan["thickness"] = min(thick) if thick else None
        tops = [t["inches"] for t in plan["tops"] if t["inches"] is not None]
        # The shallowest footing governs the depth check: highest top of footing.
        plan["bottom_below_floor"] = plan["thickness"] - max(tops) if thick and tops else None
    return plans


def allowable(basic, per_ft_depth, per_ft_width, cap, min_depth, min_width, depth, width):
    """Allowable bearing for a footing size, counting whole extra feet only (the reports say 'each additional 12 inches')."""
    extra_depth = max(0, math.floor((depth - min_depth) / 12))
    extra_width = max(0, math.floor((width - min_width) / 12))
    return min(cap, basic + per_ft_depth * extra_depth + per_ft_width * extra_width)


def check(plans, drawing_facts, grade_note=None):
    """Footing width and depth against the S-101 minimums (table and note); allowable bearing per footing as info."""
    get = {f["type"]: f["value"] for f in drawing_facts}
    min_width, min_depth = get.get("min_footing_width"), get.get("min_footing_depth")
    note_depth = get.get("min_depth_below_grade")
    rows, findings = [], []
    for plan in plans:
        where = f"{plan['view']} ({plan['sheet']})"
        width = min((w["inches"] for w in plan["widths"]), default=None)
        depth = plan["bottom_below_floor"]
        need_depth = max(d for d in (min_depth, note_depth) if d is not None) if (min_depth or note_depth) else None
        row = {"where": where, "width": width, "depth_below_floor": depth, "thickness": plan["thickness"],
               "tops": [t["raw"] for t in plan["tops"]], "details": [d["ref"] for d in plan["footing_details"]],
               "width_how": sorted({w["how"] for w in plan["widths"]})}
        for name, have, need in (("width", width, min_width), ("depth below floor", depth, need_depth)):
            if have is None:
                findings.append({"check": "footing size", "severity": "review", "message": f"{where}: footing {name} not found"})
            elif need is not None and have < need:
                findings.append({"check": "footing size", "severity": "problem",
                                 "message": f"{where}: footing {name} {have:g}\" is less than the {need:g}\" minimum"})
        if None not in (width, depth) and all(k in get for k in ("allowable_bearing", "bearing_increase_depth",
                                                                   "bearing_increase_width", "bearing_max")):
            row["allowable_psf"] = allowable(get["allowable_bearing"], get["bearing_increase_depth"], get["bearing_increase_width"],
                                             get["bearing_max"], min_depth or 12, min_width or 12, depth, width)
        rows.append(row)
    if grade_note is not None:
        findings.append({"check": "footing size", "severity": "review", "message": grade_note})
    return {"rows": rows, "findings": findings}


def grade_facts(page_text, sheet, page_number):
    """S-101 note 4: footings extend at least 1'-0" below finish grade or floor line, whichever is lower."""
    text = " ".join(page_text.split())
    m = re.search(r"FOOTINGS SHALL [^.]*?EXTEND AT LEAST\s*([0-9' \-\"]+?)\s*BELOW FINISH GRADE[^.]*\.", text)
    if not m:
        return []
    inches = values.lengths(m[1])
    return [{"id": f"{sheet} note min_depth_below_grade", "type": "min_depth_below_grade",
             "value": inches[0]["inches"] if inches else None, "unit": "in", "raw": m[0], "applies_to": "footings",
             "conditions": ["below finish grade or floor line, whichever is lower"],
             "source": {"doc": sheet, "page": page_number, "quote": m[0]}, "read_by": "rule", "status": "ok", "problems": []}]
