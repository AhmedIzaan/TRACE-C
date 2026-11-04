"""Test 9: read the allowable soil bearing table on S-101 into the right cells, with no model.

Usage: python test9_bearing_table.py <Plans.pdf>

Finds the table from its title, builds the grid from drawn lines, takes cell text from PDF words,
and compares with labels/test9_bearing_table.json. Shared code is in ../pipeline.
"""
import json
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.tables import read_rows, table_at  # noqa: E402

HERE = Path(__file__).resolve().parent


def plain(text):
    return " ".join((text or "").split())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    label = json.loads((HERE / "labels" / "test9_bearing_table.json").read_text(encoding="utf-8"))
    page = pymupdf.open(sys.argv[1])[label["page"] - 1]
    hits = page.search_for(label["anchor"])
    print("anchor found:", len(hits))
    table = table_at(page, (hits[0].tl + hits[0].br) / 2)
    if table is None:
        print("no ruled table at the anchor")
        return 1
    print("table box:", [round(v) for v in table[0]], "| lines h/v:", len(table[1]), len(table[2]))
    result = read_rows(page, table)
    print("title:", result["title"])
    for row in result["rows"]:
        print("row", repr(row["label"]))
        for c in row["cells"]:
            print(f"   {c['header']!r} {c.get('part', '')} -> {c['raw']!r} = {c['value']}")
    row = next((r for r in result["rows"] if r["label"] == label["row"]), None)
    right = 0
    for want in label["cells"]:
        got = next((c for c in (row or {}).get("cells", []) if plain(c["header"]) == want["header"] and c.get("part") == want.get("part")), None)
        ok = got is not None and got["raw"] == want["raw"] and got["value"] == want["value"]
        right += ok
        print(f"  {'ok   ' if ok else 'WRONG'} {want['header']} {want.get('part', '')}: want {want['raw']} got {got and got['raw']}")
    print(f"bearing table: {right}/{len(label['cells'])} cells right")
    return 0


if __name__ == "__main__":
    sys.exit(main())
