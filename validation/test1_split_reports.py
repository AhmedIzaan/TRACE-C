"""Test 1: split a combined geotechnical PDF and report cited documents that are absent.

Usage: python test1_split_reports.py <geotechnical.pdf>
Runs twice: with bookmarks, and with text signals only. Shared code is in ../pipeline/reports.py.
"""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.reports import cited_reports, from_bookmarks, from_text  # noqa: E402

EXPECTED = [(1, "2016-10-11"), (40, "2019-09-11"), (90, "2020-07-01")]
EXPECTED_MISSING = "2019-10-22"


def score(name, found):
    wrong = sorted(set(found) ^ set(EXPECTED))
    print(f"{name}: {found}")
    print(f"  {'PASS' if not wrong else 'FAIL, differences: ' + str(wrong)}")
    return not wrong


def main():
    doc = pymupdf.open(sys.argv[1])
    results = [score("bookmarks", from_bookmarks(doc)), score("text only", from_text(doc))]
    cited = cited_reports(doc)
    present = {date for _start, date in from_text(doc)}
    missing = {date: source for date, source in cited.items() if date not in present}
    print(f"cited reports: {cited}\nmissing: {missing}")
    results.append(EXPECTED_MISSING in missing)
    print(f"  {'PASS' if results[-1] else 'FAIL'}: {EXPECTED_MISSING} reported missing")
    print("TEST 1:", "PASS" if all(results) else "FAIL")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
