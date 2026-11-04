"""Build the reviewer's findings page for one project. No new Gemini calls: cached answers only.

Usage: python make_findings.py <geotechnical.pdf> <Plans.pdf> [out.html]
"""
import json
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from pipeline.review import run, write_html  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    geo, plans = pymupdf.open(sys.argv[1]), pymupdf.open(sys.argv[2])
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "output" / "findings_oaks.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    regions_file = ROOT / "validation" / "results" / "test7_regions.json"
    regions = json.loads(regions_file.read_text(encoding="utf-8")) if regions_file.exists() else {}
    findings, passed = run(geo, plans, regions)
    counts = write_html(findings, passed, {"geo": geo, "plans": plans}, out, "Oaks Stairway & Overlook: review findings")
    for f in sorted(findings, key=lambda f: f["severity"] != "problem"):
        print(f"[{f['severity']}] {f['check']}: {f['title']} ({len(f['places'])} pictures)")
    print(f"{counts.get('problem', 0)} problems, {counts.get('review', 0)} to review, {len(passed)} passed -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
