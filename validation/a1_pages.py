"""A1 check (step 1, pages, text, OCR, search), through the API, for any project.

Usage: python validation/a1_pages.py <project id> [api url]

Checks that hold for every project (no sample knowledge):
1. Every file has as many stored pages as it has PDF pages.
2. Every page has text, or a note saying why it has none.
3. OCR pages: how many, and how many words were kept.
Then runs general search queries a reviewer would use and prints the top hits, so they can be
checked by eye against the page previews.
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from devlogin import headers  # noqa: E402  logs in as the dev admin (scripts/seed_dev.py)

QUERIES = ["allowable bearing pressure", "site class", "general notes", "special inspection",
           "concrete compressive strength", "groundwater", "seismic design category", "\"see detail\""]


def main():
    project = sys.argv[1]
    api = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8002"
    h = headers(api)
    detail = requests.get(f"{api}/projects/{project}", headers=h, timeout=30).json()
    pages = requests.get(f"{api}/projects/{project}/pages", headers=h, timeout=60).json()
    print(f"{detail['name']}")
    problems = 0
    for f in detail["files"]:
        mine = [p for p in pages if p["file_id"] == f["id"]]
        ok = len(mine) == f["pages"]
        problems += not ok
        ocr = [p for p in mine if p["ocr"] in ("full", "images")]
        empty = [p["number"] for p in mine if p["pdf_words"] == 0 and p["ocr_words"] == 0]
        silent = [p["number"] for p in mine if p["pdf_words"] == 0 and p["ocr_words"] == 0 and not p["notes"]]
        problems += bool(silent)
        print(f"  {'ok ' if ok else 'BAD'} {f['name']}: {len(mine)}/{f['pages']} pages stored; "
              f"OCR on {len(ocr)} ({sum(p['ocr_words'] for p in ocr)} words); no text at all: {empty or 'none'}"
              + (f"; NO NOTE on {silent}" if silent else ""))
    print(f"  structural checks: {'all passed' if not problems else f'{problems} failed'}")
    for q in QUERIES:
        hits = requests.get(f"{api}/projects/{project}/search", params={"q": q, "limit": 5}, headers=h, timeout=60).json()
        print(f"\n  search {q!r}: top {len(hits)}")
        for h in hits:
            snippet = " ".join(h["snippet"].split())[:150]
            print(f"     {h['file_name']} p{h['page']} [{h['source']}] {snippet}")
    return problems


if __name__ == "__main__":
    sys.exit(main())
