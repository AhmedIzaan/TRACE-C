"""Test 11: read title-block fields on every sheet, check four against hand labels, and list findings.

Usage: python test11_title_blocks.py <Plans.pdf> <output_dir>

One Gemini request per sheet (cached in FYP/cache). Findings are for a reviewer to confirm, not
decisions: seals that expire before the set date, sheets dated differently from the rest, and
revision lists that differ. Shared code is in ../pipeline.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.title_block import compact, iso_date, read  # noqa: E402

HERE = Path(__file__).resolve().parent
FIELDS = ["sheet_number", "sheet_title", "drawn_by", "checked_by", "project_no"]


def same_name(a, b):
    a, b = compact(a), compact(b)
    return bool(a and b) and (a in b or b in a)


def check(number, want, got):
    wrong = [f"{k}: want {want[k]!r} got {got.get(k)!r}" for k in FIELDS if k in want and compact(want[k]) != compact(got.get(k))]
    if "date" in want and want["date"] != got["date_iso"]:
        wrong.append(f"date: want {want['date']} got {got['date']!r} -> {got['date_iso']}")
    if "revisions" in want:
        w = Counter((d, compact(t)) for d, t in want["revisions"])
        g = Counter((r["date_iso"], compact(r["description"])) for r in got["revisions"])
        if w != g:
            wrong.append(f"revisions: want {sorted(w.elements())} got {sorted(g.elements())}")
    for firm in want.get("firms", []):
        if not any(same_name(firm, f["name"]) for f in got["firms"]):
            wrong.append(f"firm missing: {firm} (read {[f['name'] for f in got['firms']]})")
    for seal in want.get("seals", []):
        match = next((s for s in got["seals"] if same_name(seal["name"], s["name"])), None)
        if match is None:
            wrong.append(f"seal missing: {seal['name']} (read {[s['name'] for s in got['seals']]})")
            continue
        if seal["discipline"].split()[0] not in (match["discipline"] or "").lower():
            wrong.append(f"seal {seal['name']} discipline: {match['discipline']!r}")
        if "license" in seal and compact(seal["license"]) != compact(match["license"]):
            wrong.append(f"seal {seal['name']} license: want {seal['license']} got {match['license']!r}")
        if seal["expires"] != match["expires_iso"]:
            wrong.append(f"seal {seal['name']} expires: want {seal['expires']} got {match['expires']!r}")
        if "signed" in seal and seal["signed"] != match["signed"]:
            wrong.append(f"seal {seal['name']} signed: want {seal['signed']} got {match['signed']}")
    print(f"  p{number}: {'ok' if not wrong else 'WRONG'}")
    for line in wrong:
        print("     ", line)
    return not wrong


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    gemini = Gemini()
    blocks = {}
    for page in doc:
        blocks[page.number + 1] = read(page, gemini)
    (out / "test11_title_blocks.json").write_text(json.dumps(blocks, indent=1, ensure_ascii=False), encoding="utf-8")
    failed = [n for n, b in blocks.items() if b is None]
    print("sheets read:", len(blocks) - len(failed), "of", len(blocks), "| failed:", failed)

    labels = json.loads((HERE / "labels" / "test11_title_blocks.json").read_text(encoding="utf-8"))["sheets"]
    print("hand-labeled sheets:")
    read_labels = [n for n in labels if blocks.get(int(n))]
    right = sum(check(int(n), labels[n], blocks[int(n)]) for n in read_labels)
    print(f"  {right}/{len(read_labels)} read sheets fully right; not read yet: {[n for n in labels if n not in read_labels]}")

    print("all sheets: number | title | date | by/chk | revisions | seals (expiry) | sources not in PDF text")
    for n, b in blocks.items():
        if b is None:
            continue
        seals = "; ".join(f"{s['name']} {s['discipline']} {s['license'] or '-'} exp {s['expires_iso'] or s['expires']}{'' if s['signed'] else ' UNSIGNED' if s['signed'] is False else ''}" for s in b["seals"])
        vision = [k for k, v in b["sources"].items() if v == "vision only"]
        print(f"  p{n}: {b['sheet_number']} | {b['sheet_title']} | {b['date_iso'] or b['date']} | {b['drawn_by']}/{b['checked_by']} | {len(b['revisions'])} | {seals} | {vision}")

    dates = Counter(b["date_iso"] for b in blocks.values() if b and b["date_iso"])
    set_date = max(d for d in dates if len(d) == 10) if dates else None
    print("\nfindings for the reviewer (to confirm by eye):")
    print(f"  sheet dates: {dict(dates)}; set date taken as the latest full date, {set_date}")
    expired = {}
    for n, b in blocks.items():
        for s in (b or {}).get("seals", []):
            if s["expires_iso"] and set_date and s["expires_iso"] < set_date:
                expired.setdefault((s["name"], s["license"], s["expires_iso"]), []).append(b["sheet_number"] or f"p{n}")
    for (name, license_, expiry), sheets in expired.items():
        print(f"  seal expired before the set date: {name} {license_ or ''} exp {expiry} on {len(sheets)} sheets {sheets}")
    revision_sets = Counter(tuple(sorted((r["date_iso"], compact(r["description"])) for r in b["revisions"])) for b in blocks.values() if b)
    common = revision_sets.most_common(1)[0][0]
    odd = [b["sheet_number"] for b in blocks.values() if b and tuple(sorted((r["date_iso"], compact(r["description"])) for r in b["revisions"])) != common]
    print(f"  revision list differs from the usual {len(common)}-row list on {len(odd)} sheets: {odd}")
    unsigned = [(b["sheet_number"], s["name"]) for b in blocks.values() if b for s in b["seals"] if s["signed"] is False]
    print(f"  seals read as unsigned: {unsigned}")
    print(f"  firms: {Counter(f['name'] for b in blocks.values() if b for f in b['firms']).most_common()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
