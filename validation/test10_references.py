"""Test 10: resolve every detail and sheet reference, and record where each detail is called from.

Usage: python test10_references.py <Plans.pdf> <output_dir>

No model calls: civil sheet numbers come from Test 6's cached Gemini answers. Every callout gets a
status; anything other than ok is listed for a person to check on the drawing. Shared code is in ../pipeline.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.phrases import read_phrases  # noqa: E402
from pipeline.references import callouts, detail_marks, resolve  # noqa: E402
from pipeline.sheets import identify, plain  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    identities = identify(doc, Gemini(offline=True))
    print("sheets identified:", sum(bool(s) for s in identities.values()), "of", len(doc))
    has_text = {page.number + 1: bool(page.get_text("words")) for page in doc}

    marks, found = {}, []
    for page in doc:
        number = page.number + 1
        sheet = identities[number]
        phrases = read_phrases(page)
        marks[plain(sheet)] = detail_marks(phrases, sheet)
        for c in callouts(phrases, sheet):
            c["from_page"], c["from_sheet"] = number, sheet
            found.append(c)
    resolve(found, marks, identities, has_text)

    print("\ndetails found per sheet:")
    for number, sheet in identities.items():
        if marks.get(plain(sheet)):
            print(f"  {sheet}: {sorted(marks[plain(sheet)])}")
    print("sheets with no text (not checked):", [identities[n] for n, t in has_text.items() if not t])

    print(f"\ncallouts: {len(found)}; by kind {dict(Counter(c['kind'] for c in found))}")
    print("by status:", dict(Counter(c["status"] for c in found)))
    problems = Counter((c["from_sheet"], c["raw"], c["status"]) for c in found if not c["status"].startswith("ok"))
    for (sheet, raw, status), count in sorted(problems.items()):
        print(f"  {status}: {raw!r} on {sheet}{f' x{count}' if count > 1 else ''}")

    callers = {}
    for c in found:
        if c["detail"] and c["status"] == "ok":
            callers.setdefault(f"{c['detail']}/{c['sheet']}", set()).add(c["from_sheet"])
    print("\ncalled from (detail -> sheets that call it):")
    for key in sorted(callers):
        print(f"  {key}: {sorted(callers[key])}")
    uncalled = [f"{d}/{s}" for s, ds in marks.items() for d in ds if f"{d}/{s}" not in {k.replace(k.split('/')[1], plain(k.split('/')[1])) for k in callers}]
    print("details no sheet calls (fine for typical details; listed only):", sorted(uncalled))

    for c in found:
        c["box"] = list(c["box"])
    (out / "test10_references.json").write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
