"""Test 16: site class and seismic values, S-101 against the geotechnical reports. No new model calls.

Usage: python test16_seismic.py <geotechnical.pdf> <Plans.pdf>

Report seismic tables and S-101 notes are read by rules. Report paragraph facts (which hold the
"defers to" fact and a site class) come from the Test 14 cache only.
"""
import json
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import checks, facts  # noqa: E402
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.reports import reports  # noqa: E402

HERE = Path(__file__).resolve().parent


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    geo, plans = pymupdf.open(sys.argv[1]), pymupdf.open(sys.argv[2])
    labels = json.loads((HERE / "labels" / "test16_seismic.json").read_text(encoding="utf-8"))
    cached = Gemini(offline=True)
    found_reports, report_facts, right, total = reports(geo), {}, 0, 0
    for r in found_reports:
        paragraph_facts, _ = facts.from_report(geo, r, cached)
        table_facts = facts.seismic_from_report(geo, r)
        report_facts[r["id"]] = (paragraph_facts or []) + table_facts
        want = labels["reports"].get(r["id"], {})
        for kind, value in want.items():
            got = [f["value"] for f in table_facts if f["type"] == kind]
            ok = any(checks.same(g, value) for g in got)
            right, total = right + ok, total + 1
            if not ok:
                print(f"  MISS report {r['id']} {kind}: want {value}, got {got}")
        print(f"report {r['id']}: {len(table_facts)} seismic facts by rules "
              f"({', '.join(f['type'] + '=' + checks.show(f['value']) for f in table_facts)})")

    page = plans[30]
    drawing = facts.seismic_from_notes(page.get_text(), "S-101", 31) + facts.notes_facts(page.get_text(), "S-101", 31)
    for kind, value in labels["drawing"].items():
        got = [f["value"] for f in drawing if f["type"] == kind]
        ok = any(checks.same(g, value) for g in got)
        right, total = right + ok, total + 1
        if not ok:
            print(f"  MISS S-101 {kind}: want {value}, got {got}")
    print(f"S-101: {', '.join(f['type'] + '=' + checks.show(f['value']) for f in drawing if f['type'] != 'cites_report')}")
    print(f"facts read by rules: {right}/{total} labeled values right")

    missing = {m["missing"] for m in checks.cited_reports_present(found_reports, drawing, report_facts)}
    result = checks.seismic(found_reports, drawing, report_facts, missing)
    print(f"governing report: {result['governing']}")
    for row in result["rows"]:
        print(f"  {row['result']:12} {row['type']}: drawing {checks.show(row['drawing'])}, governing "
              f"{[checks.show(v) for v in row['report']]}, others "
              f"{({k: [checks.show(v) for v in vs] for k, vs in row['other_reports'].items()})}")
    for f in result["findings"]:
        print(f"  [{f['severity']}] {f['message']}")
    exp = labels["expected"]
    matching = sum(row["result"] == "match" for row in result["rows"])
    passed = (result["governing"] == exp["governing"] and matching == exp["matching"]
              and any(exp["newer_report_differs"] in f["message"] and f["severity"] == "problem" for f in result["findings"])
              and right == total)
    print(f"TEST 16: {'PASS' if passed else 'FAIL'} | rows matching {matching}/{len(result['rows'])}")
    out = HERE / "results" / "test16_seismic.json"
    out.write_text(json.dumps({"report_facts": report_facts, "drawing_facts": drawing, **result},
                              indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
