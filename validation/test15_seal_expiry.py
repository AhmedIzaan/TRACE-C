"""Test 15: seal expiry on all 44 sheets with as few Gemini calls as possible.

Usage: python test15_seal_expiry.py <Plans.pdf> [--dry]
--dry shows which sheets would go to Gemini and makes no call.

Sheets already read in Test 11 come from the cache. The rest: renewal dates printed as text are read by
rules; sheets with no text, and one sheet per distinct stamp image, go to Gemini in one labeled call.
"""
import json
import re
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import seals, title_block  # noqa: E402
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.sheets import identify  # noqa: E402

HERE = Path(__file__).resolve().parent
SHEET_DATE = re.compile(r"\bDATE:\s+((?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.?\s+(?:\d{1,2}\s+)?\d{4})")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    dry = "--dry" in sys.argv
    doc = pymupdf.open(sys.argv[1])
    labels = json.loads((HERE / "labels" / "test15_seals.json").read_text(encoding="utf-8"))
    names = identify(doc, Gemini(offline=True))
    cached = Gemini(offline=True)
    by_page, sheet_dates, how = {}, {}, {}
    for page in doc:
        n = page.number + 1
        block = title_block.read(page, cached)
        if block is not None:
            by_page[n], sheet_dates[n], how[n] = block["seals"], block["date_iso"], "Test 11 cache"
    print(f"from Test 11 cache: {len(by_page)} sheets")

    send, shared = seals.plan(doc, names, skip=set(by_page))
    for page in doc:
        n = page.number + 1
        if n in by_page:
            continue
        text = " ".join(t for t, _ in seals._words(page))
        m = SHEET_DATE.search(text.upper())
        sheet_dates[n] = title_block.iso_date(m[1]) if m else None
        by_page[n], how[n] = seals.from_text(page), "text rules"
    print(f"by text rules: {sum(1 for v in how.values() if v == 'text rules')} sheets")
    print(f"to Gemini in one call: {[names[n] for n in send]}")
    print(f"sharing a stamp image already sent: {({names[n]: names[m] for n, m in shared.items()})}")
    if dry:
        return 0

    got, problems = seals.read_batch(doc, names, send, Gemini()) if send else ({}, [])
    for p in problems:
        print("  batch problem:", p)
    got = got or {}
    for n, m in list(shared.items()) + [(n, n) for n in send]:
        for seal in got.get(m, []):
            if any(s.get("expires_iso") == seal["expires_iso"] for s in by_page[n]):
                continue  # the same seal already read from text
            by_page[n].append({**seal, "shared_from": names[m]} if n != m else seal)
        how[n] = how.get(n, "") + (" + vision" if n == m else f" + vision via {names[m]}")

    set_date = sheet_dates[1]
    print(f"set date (TS-00): {set_date}")
    for n in sorted(by_page):
        found = "; ".join(f"{s.get('discipline')} {s.get('license')} exp {s.get('expires_iso')} [{s.get('source')}]"
                          for s in by_page[n]) or "no seal found"
        print(f"  {names[n]:9} ({how[n]}): {found}")
    findings = seals.expiry(by_page, names, set_date, sheet_dates)
    print("findings:")
    for f in findings:
        print(f"  [{f['severity']}] {f['message']} | {len(f['sheets'])} sheets: {', '.join(map(str, f['sheets']))} | {f['sources']}")

    right = 0
    for want in labels["expired"]:
        ok = any(want["sheet"] in f["sheets"] and want["expires"] in f["message"] for f in findings)
        right += ok
        print(f"  {'ok   ' if ok else 'MISS '} expired {want['sheet']} {want['discipline']} {want['expires']}")
    for want in labels["valid"]:
        ok = not any(want["sheet"] in f["sheets"] for f in findings) and \
            any(s.get("expires_iso") == want["expires"] for n, ss in by_page.items() if names[n] == want["sheet"] for s in ss)
        right += ok
        print(f"  {'ok   ' if ok else 'WRONG'} valid {want['sheet']} {want['discipline']} {want['expires']}")
    out = HERE / "results" / "test15_seals.json"
    out.write_text(json.dumps({"seals": {names[n]: v for n, v in by_page.items()}, "how": {names[n]: v for n, v in how.items()},
                               "findings": findings, "batch_problems": problems}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"labels {right}/{len(labels['expired']) + len(labels['valid'])} | Gemini calls this run: {1 if send else 0} | saved {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
