"""PROTOTYPE (Oaks method trials, see docs/archive/AUDIT_STEP0.md): contains sample-fitted rules. Platform code must not import this.

Checks compare facts and give findings. Code decides; nothing here calls a model.

A finding says what is wrong, how sure we are, and which facts it rests on, so the reviewer can see
the source of each value. Only facts with status "ok" are compared; others are listed for review.
"""
import re

BEARING = ["allowable_bearing", "min_footing_depth", "min_footing_width", "bearing_increase_depth",
           "bearing_increase_width", "bearing_max", "short_term_increase"]
SEISMIC = ["site_class", "ss", "s1", "fa", "fv", "sds", "sd1", "seismic_design_category"]


def same(a, b):
    if isinstance(a, str) or isinstance(b, str):
        return str(a).strip().upper() == str(b).strip().upper()
    return a is not None and b is not None and abs(a - b) <= 0.005 * max(abs(a), abs(b), 1e-9)


def show(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:,.0f}" if value >= 10 and float(value).is_integer() else f"{value:.4g}"
    return str(value)


def cited_reports_present(reports, drawing_facts, report_facts):
    """Every report cited by a drawing, or by another report, or deferred to, is in the PDF."""
    present = {r["date"] for r in reports}
    missing = {}
    for f in drawing_facts:
        if f["type"] == "cites_report" and f["value"] not in present:
            missing.setdefault(f["value"], []).append(f"{f['source']['doc']} cites it")
    for r in reports:
        for key, c in r["citations"].items():
            if c["date"] not in present:
                missing.setdefault(c["date"], []).append(f"report {r['id']} lists it as {key} (p{c['page']}): {c['title'][:70]}")
        for f in report_facts.get(r["id"], []):
            if f["type"] == "defers_to" and f["status"] == "ok":
                for key in re.findall(r"\d{4}[a-z]?", f["value"]):
                    c = r["citations"].get(key)
                    if c and c["date"] not in present:
                        missing.setdefault(c["date"], []).append(
                            f"report {r['id']} p{f['source']['page']} says to take design values from {key}: \"{f['source']['quote'][:120]}\"")
    return [{"check": "cited report present", "severity": "problem", "missing": date,
             "message": f"Report dated {date} is cited but not in the geotechnical PDF", "because": why}
            for date, why in sorted(missing.items())]


def against_governing(check, types, reports, drawing_facts, report_facts, missing_dates=()):
    """Drawing values against the governing report: the latest report cited by the drawing that gives them.

    Every other report giving a different value is listed for the reviewer, saying whether it is older,
    or newer and not cited by the drawing (the stronger case).
    """
    cited = {f["value"] for f in drawing_facts if f["type"] == "cites_report"}
    giving = [r for r in reports if any(f["type"] in types and f["status"] == "ok" for f in report_facts.get(r["id"], []))]
    pool = [r for r in giving if r["date"] in cited] or giving
    if not pool:
        return {"governing": None, "rows": [], "findings": [{"check": check, "severity": "review",
                                                            "message": f"No report gives {check} values"}]}
    governing = max(pool, key=lambda r: r["date"])
    rows, findings, newer = [], [], {}
    for d in (f for f in drawing_facts if f["type"] in types):
        ok = [f for f in report_facts[governing["id"]] if f["type"] == d["type"] and f["status"] == "ok"]
        doubtful = [f for f in report_facts[governing["id"]] if f["type"] == d["type"] and f["status"] != "ok"]
        if any(same(d["value"], f["value"]) for f in ok):
            result = "match"
        elif ok:
            result = "differs"
            findings.append({"check": check, "severity": "problem",
                             "message": f"{d['source']['doc']} {d['type']} = {show(d['value'])} but report {governing['id']} "
                                        f"gives {', '.join(show(f['value']) for f in ok)}",
                             "facts": [d["id"]] + [f["id"] for f in ok]})
        else:
            result = "needs review" if doubtful else "not in report"
            findings.append({"check": check, "severity": "review",
                             "message": f"{d['type']} on {d['source']['doc']}: report {governing['id']} value "
                                        f"{'failed the rule checks' if doubtful else 'not found'}",
                             "facts": [d["id"]] + [f["id"] for f in doubtful]})
        others = {r["id"]: [f["value"] for f in report_facts[r["id"]] if f["type"] == d["type"] and f["status"] == "ok"]
                  for r in giving if r is not governing}
        rows.append({"type": d["type"], "drawing": d["value"], "report": [f["value"] for f in ok], "result": result,
                     "other_reports": others})
        for rid, vals in others.items():
            if not vals or any(same(d["value"], v) for v in vals):
                continue
            if rid > governing["id"] and rid not in cited:
                shown = ", ".join(dict.fromkeys(show(v) for v in vals))
                newer.setdefault(rid, []).append(f"{d['type']} {shown} (drawing {show(d['value'])})")
            else:
                findings.append({"check": check, "severity": "review",
                                 "message": f"{d['type']}: older report {rid} gives {', '.join(show(v) for v in vals)}; "
                                            f"drawing follows report {governing['id']}. Confirm {governing['id']} governs.",
                                 "facts": [d["id"]]})
    for rid, diffs in newer.items():
        findings.append({"check": check, "severity": "problem",
                         "message": f"Newer report {rid}, not cited by the drawing, differs: {'; '.join(diffs)}. "
                                    f"Drawing follows {governing['id']}. Confirm which report governs."})
    if missing_dates:
        findings.append({"check": check, "severity": "review",
                         "message": f"Cited report(s) {', '.join(sorted(missing_dates))} are missing and may change these values; "
                                    f"{check} cannot be fully confirmed."})
    return {"governing": governing["id"], "rows": rows, "findings": findings}


def bearing(reports, drawing_facts, report_facts, missing_dates=()):
    return against_governing("bearing", BEARING, reports, drawing_facts, report_facts, missing_dates)


def seismic(reports, drawing_facts, report_facts, missing_dates=()):
    return against_governing("seismic", SEISMIC, reports, drawing_facts, report_facts, missing_dates)

