"""Test 4: can plain PDF data find report headings and tables, with no model?

Usage: python test4_report_structure.py <geotechnical.pdf> <labels.json>

Headings: bold or larger text that starts with section numbering or is all capitals.
Tables: PyMuPDF's ruled-line table finder gives the grid, PDF words give the text, and a row split
across a page break is joined.
Table check: each hand-labeled seismic value must sit in the same row as its label.
Heading check: compare with each report's own table of contents, including the printed page.
Reports with no contents page have their headings printed for a person to compare.
"""
import json
import re
import sys
from collections import Counter

import pymupdf

NUMBERED = re.compile(r"^(\d+(\.\d+)*\.?|[A-Z]\.)\s+\S")
TABLE_PAGES = [10, 48, 49, 93]
REPORTS = [(1, 39, "2016"), (40, 89, "2019"), (90, 111, "2020")]
BODY_END = {"2020": 95}


def lines_of(page):
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if text:
                yield text, line["spans"][0]["size"], bool(line["spans"][0]["flags"] & 16) or "Bold" in line["spans"][0]["font"], line["bbox"][1]


def headings(doc, first, last):
    sizes = Counter()
    for number in range(first - 1, last):
        for text, size, _, _ in lines_of(doc[number]):
            sizes[round(size, 1)] += len(text)
    body = sizes.most_common(1)[0][0] if sizes else 0
    found = []
    for number in range(first - 1, last):
        page = doc[number]
        for text, size, bold, top in lines_of(page):
            if top < 50 or top > page.rect.height - 50 or len(text) > 90 or text.endswith((",", ";")):
                continue
            styled = bold or size > body + 0.5
            looks = NUMBERED.match(text) or (text.isupper() and len(text) > 4) or (bold and len(text.split()) <= 9 and not text.endswith("."))
            if styled and looks:
                found.append((number + 1, text))
    return body, found


def table_rows(doc, number):
    """Rows of every ruled table on a page, plus whether a table reaches the page bottom."""
    page = doc[number - 1]
    rows, reaches_bottom = [], False
    words = page.get_text("words", sort=True)
    for table in page.find_tables(strategy="lines").tables:
        # The finder supplies the grid only. Its own cell text dropped decimal points (0.976g became 0976g).
        for row in table.rows:
            rows.append([cell_text(words, cell) for cell in row.cells if cell])
        reaches_bottom = reaches_bottom or table.bbox[3] > page.rect.height * 0.8
    return rows, reaches_bottom


def cell_text(words, cell):
    x0, y0, x1, y1 = cell
    return " ".join(w[4] for w in words if x0 <= (w[0] + w[2]) / 2 <= x1 and y0 <= (w[1] + w[3]) / 2 <= y1)


def joined_rows(doc, number):
    """Rows of a page, repairing a row split across a page break in either direction.

    A row is split when the table reaches the page bottom and the next page's table starts with
    a row whose value cell is empty.
    """
    rows, bottom = table_rows(doc, number)
    if bottom and number < len(doc):
        following = table_rows(doc, number + 1)[0]
        if following and rows and len(following[0]) == len(rows[-1]) and not following[0][-1]:
            rows[-1] = [" ".join(pair).strip() for pair in zip(rows[-1], following[0])]
    if number > 1 and rows and len(rows[0]) > 1 and not rows[0][-1]:
        before, before_bottom = table_rows(doc, number - 1)
        if before_bottom and before and len(before[-1]) == len(rows[0]):
            rows[0] = [" ".join(pair).strip() for pair in zip(before[-1], rows[0])]
    return rows


def underlined(page):
    """Text lines with a thin horizontal rule directly beneath them."""
    rules = []
    for drawing in page.get_drawings():
        box = drawing["rect"]
        if box.height <= 2 and box.width > 10:
            rules.append(box)
    found = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            x0, _, x1, y1 = line["bbox"]
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if text and any(abs(r.y0 - y1) <= 3 and r.x0 <= x0 + 3 and r.x1 >= x0 + (x1 - x0) * 0.5 for r in rules):
                found.append(text)
    return found


def check_values(doc, labels):
    tally = {"same row": 0, "not found": 0, "wrong row": 0}
    for group in labels["groups"]:
        if group["page"] not in TABLE_PAGES:
            continue
        rows = joined_rows(doc, group["page"])
        for item in group["items"]:
            name, anchor, expected = item[:3]
            label_rows = [r for r in rows if any(anchor in c or name in c for c in r)]
            if not label_rows:
                tally["not found"] += 1
                print(f"  NOT FOUND p{group['page']} {name}")
            elif any(expected in " ".join(r) for r in label_rows):
                tally["same row"] += 1
            else:
                tally["wrong row"] += 1
                print(f"  WRONG ROW p{group['page']} {name}: expected {expected}, got {label_rows[0]}")
    return tally


def printed_page(page):
    match = re.search(r"\bPage (\d+|[ivx]+)\b", page.get_text()[:400])
    return match.group(1) if match else None


def contents_entries(doc, first, last):
    entries = []
    for number in range(first - 1, last):
        text = " ".join(doc[number].get_text().split())
        if "TABLE OF CONTENTS" in text:
            entries += re.findall(r"(\d+(?:\.\d+)*\.?)\s+([A-Za-z][^.]*?)\s*\.{3,}\s*(\d+)", text)
    return entries


def simple(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def compare_contents(doc, first, last, found):
    entries = contents_entries(doc, first, last)
    if not entries:
        return None
    by_page = {}
    for number, text in found:
        by_page.setdefault(printed_page(doc[number - 1]), []).append(simple(text))
    wrong = [e for e in entries if not any(simple(e[1]) in h for h in by_page.get(e[2], []))]
    titles = {simple(e[1]) for e in entries}
    extras = [(n, t) for n, t in found if not any(x in simple(t) for x in titles)]
    return len(entries), wrong, extras


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    labels = json.load(open(sys.argv[2], encoding="utf-8"))
    for first, last, name in REPORTS:
        body, found = headings(doc, first, last)
        print(f"\n=== {name} report, body size {body}, {len(found)} heading candidates")
        result = compare_contents(doc, first, last, found)
        if result is None:
            print("  no contents page; candidates:")
            for number, text in found:
                if number <= BODY_END.get(name, last):
                    print(f"  p{number}: {text}")
            print("  underlined lines:")
            for number in range(first - 1, BODY_END.get(name, last)):
                for text in underlined(doc[number]):
                    print(f"    p{number + 1}: {text}")
            continue
        total, wrong, extras = result
        print(f"  contents entries {total}, found on the printed page {total - len(wrong)}")
        print("  missed:", wrong)
        print(f"  extra candidates {len(extras)}; first 25:", extras[:25])
    print("\n=== tables")
    for number in TABLE_PAGES:
        rows, bottom = table_rows(doc, number)
        print(f"p{number}: {len(rows)} rows, reaches page bottom: {bottom}")
    print("\n=== labeled values")
    print(check_values(doc, labels))
    return 0


if __name__ == "__main__":
    sys.exit(main())
