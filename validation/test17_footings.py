"""Test 17: footing sizes on S-201 to S-203 against the S-101 minimums, by rules. No new model calls.

Usage: python test17_footings.py <Plans.pdf>

View boxes come from the Test 7 results (Gemini, cached on disk as results/test7_regions.json).
"""
import json
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import facts, footings  # noqa: E402
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.geometry import from_box_2d  # noqa: E402
from pipeline.sheets import identify  # noqa: E402
from pipeline.tables import read_rows, table_at  # noqa: E402

HERE = Path(__file__).resolve().parent
PAGES = [33, 34, 35]   # S-201, S-202, S-203


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    labels = json.loads((HERE / "labels" / "test17_footings.json").read_text(encoding="utf-8"))
    regions = json.loads((HERE / "results" / "test7_regions.json").read_text(encoding="utf-8"))
    names = identify(doc, Gemini(offline=True))
    pages = []
    for n in PAGES:
        page = doc[n - 1]
        views = [{"number": v.get("number"), "title": v.get("title"), "box": from_box_2d(page, v["box_2d"])}
                 for v in regions[str(n)] if v["kind"] == "view"]
        pages.append((page, names[n], views))
    plans = footings.footings(pages)

    s101 = doc[30]
    hits = s101.search_for("ALLOW SOIL BEARING PRESSURES")
    table = read_rows(s101, table_at(s101, (hits[0].tl + hits[0].br) / 2))
    drawing = facts.from_bearing_table(table, "S-101", 31) + footings.grade_facts(s101.get_text(), "S-101", 31)
    minimums = {f["type"]: f["value"] for f in drawing if f["type"] in labels["minimums"]}
    print("minimums from S-101:", minimums)

    note = ("Depth is measured from the reference finish floor. S-101 note 4 asks for 1'-0\" below finish grade or floor, "
            "whichever is lower; exterior grade is on the civil drawings (not read), so confirm grade is not below the floor.")
    result = footings.check(plans, drawing, note)
    right, total = 0, 0
    for row, plan in zip(result["rows"], plans):
        print(f"{row['where']}: width {row['width']} ({'; '.join(row['width_how'])}), tops {row['tops']}, "
              f"thickness {row['thickness']} from {row['details']}, bottom {row['depth_below_floor']}\" below floor, "
              f"allowable {row.get('allowable_psf')} psf")
        want = labels["plans"].get(plan["view"].upper())
        if not want:
            continue
        got = {"width": row["width"], "thickness": row["thickness"], "top": max(t["inches"] for t in plan["tops"]) if plan["tops"] else None,
               "depth": row["depth_below_floor"], "details": row["details"], "allowable_psf": row.get("allowable_psf")}
        for key, value in want.items():
            ok = got[key] == value
            right, total = right + ok, total + 1
            if not ok:
                print(f"   WRONG {key}: want {value}, got {got[key]}")
    ok_min = minimums == labels["minimums"]
    right, total = right + ok_min, total + 1
    problems = [f for f in result["findings"] if f["severity"] == "problem"]
    for f in result["findings"]:
        print(f"  [{f['severity']}] {f['message']}")
    passed = right == total and len(problems) == labels["expected_problems"]
    print(f"TEST 17: {'PASS' if passed else 'FAIL'} | {right}/{total} labeled values | problems {len(problems)}")
    (HERE / "results" / "test17_footings.json").write_text(
        json.dumps({"plans": plans, **result}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
