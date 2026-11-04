"""Test 14: report paragraphs to facts (Gemini reads, rules verify), then the first two checks.

Usage: python test14_report_facts.py <geotechnical.pdf> <Plans.pdf> [--dry]
--dry lists the paragraphs that would be sent and makes no Gemini call.

1. Rule checks on deliberately wrong answers (no model).
2. One Gemini call per report; facts scored against labels/test14_report_facts.json.
3. S-101 facts by rules (bearing table, one-third note, cited reports).
4. Checks: cited reports present, bearing values against the governing report.
"""
import json
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import checks, facts  # noqa: E402
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.reports import reports  # noqa: E402
from pipeline.tables import read_rows, table_at  # noqa: E402

HERE = Path(__file__).resolve().parent
PARAGRAPH = {"page": 53, "section": "5.3.1.1", "text": (
    "5.3.1.1 An allowable bearing capacity of 3,000 pounds per square foot (psf) may be used for design of "
    "continuous and perimeter footings 12 inches deep and 12 inches wide. This value may be increased by 1,000 "
    "pounds per square foot for each additional 12 inches in depth to a maximum value of 5,000 psf.")}
GOOD = {"paragraph": 1, "type": "bearing_increase_depth", "value": "1,000", "unit": "pounds per square foot",
        "per": "each additional 12 inches in depth", "applies_to": None, "conditions": [],
        "quote": "This value may be increased by 1,000 pounds per square foot for each additional 12 inches in depth to a maximum value of 5,000 psf."}
BAD = [
    ("number not printed", {**GOOD, "value": "1,500"}),
    ("quote made up", {**GOOD, "quote": "This value may be increased by 1,000 psf per foot."}),
    ("type not on the list", {**GOOD, "type": "bearing_bonus"}),
    ("wrong unit for type", {**GOOD, "type": "min_footing_depth"}),
    ("value not a number", {**GOOD, "value": "per", "quote": GOOD["quote"]}),
]


def rule_checks():
    problems, value, unit = facts.verify(GOOD, PARAGRAPH)
    passed = not problems and checks.same(value, 1000) and unit == "psf/ft"
    print(f"  {'ok   ' if passed else 'WRONG'} good answer accepted: {value} {unit} {problems}")
    for name, item in BAD:
        caught = bool(facts.verify(item, PARAGRAPH)[0])
        passed &= caught
        print(f"  {'ok   ' if caught else 'WRONG'} {name}: {facts.verify(item, PARAGRAPH)[0]}")
    return passed


def score(found, labels):
    right, total, used = 0, 0, set()
    for want in labels:
        total += 1
        hits = [f for f in found if f["type"] == want["type"] and f["status"] == "ok"
                and (checks.same(f["value"], want["value"]) if "value" in want
                     else all(k in str(f["value"]) for k in want["contains"]))]
        used |= {f["id"] for f in hits}
        right += bool(hits)
        print(f"    {'ok   ' if hits else 'MISS '} {want['type']} {want.get('value', want.get('contains'))}")
    extras = [f for f in found if f["id"] not in used]
    for f in extras:
        print(f"    extra {f['type']} = {f['value']} {f['unit']} [{f['status']}] {f['problems'] or ''} raw: {f['raw']}")
    return right, total, extras


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    dry = "--dry" in sys.argv
    geo, plans = pymupdf.open(sys.argv[1]), pymupdf.open(sys.argv[2])
    labels = json.loads((HERE / "labels" / "test14_report_facts.json").read_text(encoding="utf-8"))

    print("1. rule checks on model answers")
    rules_ok = rule_checks()

    print("2. report facts")
    found_reports = reports(geo)
    gemini = Gemini()
    report_facts, right, total = {}, 0, 0
    for r in found_reports:
        paras = facts.paragraphs(geo, r)
        print(f"  report {r['id']} p{r['first_page']}-{r['last_page']} '{r['title']}' {r['project_no']}: "
              f"{len(paras)} paragraphs, cites {sorted(r['citations'])}")
        for p in paras:
            print(f"    p{p['page']} {p['section']}: {p['text'][:90]}...")
        if dry:
            continue
        got, _ = facts.from_report(geo, r, gemini)
        if got is None:
            print("    no answer (offline or out of credit)")
            continue
        report_facts[r["id"]] = got
        a, b, _ = score(got, labels["reports"].get(r["id"], []))
        right, total = right + a, total + b
        print(f"    {a}/{b} labeled facts")
    if dry:
        return 0

    print("3. S-101 facts by rules")
    page = plans[30]
    hits = page.search_for("ALLOW SOIL BEARING PRESSURES")
    table = read_rows(page, table_at(page, (hits[0].tl + hits[0].br) / 2))
    drawing = facts.from_bearing_table(table, "S-101", 31) + facts.notes_facts(page.get_text(), "S-101", 31)
    for f in drawing:
        print(f"    {f['type']} = {f['value']} {f['unit']}  raw: {f['raw'][:60]}")

    print("4. checks")
    missing = checks.cited_reports_present(found_reports, drawing, report_facts)
    result = checks.bearing(found_reports, drawing, report_facts, {m["missing"] for m in missing})
    print(f"  governing report: {result['governing']}")
    for row in result["rows"]:
        print(f"    {row['result']:12} {row['type']}: drawing {checks.show(row['drawing'])}, report "
              f"{[checks.show(v) for v in row['report']]}, others {({k: [checks.show(v) for v in vs] for k, vs in row['other_reports'].items()})}")
    for f in missing + result["findings"]:
        print(f"  [{f['severity']}] {f['message']}")
        for why in f.get("because", []):
            print(f"        because {why}")

    out = HERE / "results" / "test14_report_facts.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"reports": found_reports, "report_facts": report_facts, "drawing_facts": drawing,
                               "findings": missing + result["findings"], "bearing_rows": result["rows"]},
                              indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    matched = sum(row["result"] == "match" for row in result["rows"])
    print(f"rule checks: {'pass' if rules_ok else 'FAIL'} | labeled facts {right}/{total} | "
          f"bearing rows matching: {matched}/{len(result['rows'])} | saved {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
