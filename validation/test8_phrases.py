"""Test 8: group words into phrases and tag them, with no model.

Usage: python test8_phrases.py <Plans.pdf> <output_dir> [page]

Checks the footing detail on S-202 (p34) against labels/test8_footing.json, written by hand before
the code. Then lists every phrase on the sheet, view by view (views from Test 7's saved boxes), and
draws an overlay colored by tag for a person to check the rest. Shared code is in ../pipeline.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.geometry import center, from_box_2d, to_display  # noqa: E402
from pipeline.phrases import lines, read_phrases  # noqa: E402

HERE = Path(__file__).resolve().parent
FIELDS = ["see", "inches", "count", "bar", "spacing_inches", "detail", "sheet"]
COLORS = {"note": (0.4, 0.4, 0.4), "dimension": (1, 0, 0), "rebar": (0, 0.6, 0), "reference": (0, 0, 1), "title": (0.6, 0, 0.6),
          "scale": (1, 0.5, 0), "level": (0, 0.6, 0.6), "grid": (0.6, 0.4, 0), "weld": (1, 0, 1), "section_cut": (0, 0, 0.5), "symbol": (0.8, 0.8, 0)}


def plain(text):
    return " ".join(text.split())


def check_labels(found):
    labels = json.loads((HERE / "labels" / "test8_footing.json").read_text(encoding="utf-8"))
    remaining = list(found)
    right = 0
    for want in labels["phrases"]:
        match = next((p for p in remaining if plain(p["text"]) == plain(want["text"])), None)
        if match is None:
            print(f"  MISSING  {want['text']!r}")
            continue
        remaining.remove(match)
        wrong = [f"{k}: want {want.get(k)!r} got {match.get(k)!r}" for k in ["tag"] + FIELDS if k in want and want[k] != match.get(k)]
        wrong += [f"{k}: unexpected {match[k]!r}" for k in FIELDS if k in match and k not in want]
        right += not wrong
        print(f"  {'ok   ' if not wrong else 'WRONG'}    {want['text']!r} [{match['tag']}] {'; '.join(wrong)}")
    for p in remaining:
        print(f"  EXTRA    {p['text']!r} [{p['tag']}]")
    print(f"footing detail: {right}/{len(labels['phrases'])} phrases right, {len(remaining)} extra")


def overlay(page, phrases, path, dpi=45):
    pix = page.get_pixmap(dpi=dpi)
    scale = dpi / 72
    canvas = pymupdf.open().new_page(width=pix.width, height=pix.height)
    canvas.insert_image(canvas.rect, pixmap=pix)
    for p in phrases:
        canvas.draw_rect(to_display(page, p["box"]) * scale, color=COLORS[p["tag"]], width=1.2)
    y = 14
    for name, color in COLORS.items():
        canvas.insert_text((8, y), name, fontsize=11, color=color)
        y += 13
    canvas.get_pixmap().save(path)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    number = int(sys.argv[3]) if len(sys.argv) > 3 else 34
    page = doc[number - 1]
    phrases = read_phrases(page)
    print(f"p{number}: {len(lines(page))} lines -> {len(phrases)} phrases; tags {dict(Counter(p['tag'] for p in phrases))}")
    print("lines used:", sum(len(p["text"]) > 0 for p in phrases), "| empty phrases:", sum(not p["text"] for p in phrases))

    saved = json.loads((HERE / "results" / "test7_regions.json").read_text(encoding="utf-8")).get(str(number), [])
    regions = [(r, from_box_2d(page, r["box_2d"], pad=4)) for r in saved]
    by_region = {}
    for p in phrases:
        point = center(to_display(page, p["box"]))
        inside = [i for i, (_, rect) in enumerate(regions) if rect.contains(point)]
        key = min(inside, key=lambda i: regions[i][1].get_area()) if inside else None
        by_region.setdefault(key, []).append(p)
    if number == 34:
        footing = next(i for i, (r, _) in enumerate(regions) if r["number"] == "2")
        check_labels(by_region.get(footing, []))
    for key, group in by_region.items():
        name = "outside every box" if key is None else f"{regions[key][0]['kind']} {regions[key][0]['number']} {regions[key][0]['title']}"
        print(f"-- {name}")
        for p in sorted(group, key=lambda p: (p["box"].y0, p["box"].x0)):
            extra = {k: p[k] for k in FIELDS + ["flags"] if k in p}
            if p["tag"] == "note" and "lengths" in p:
                extra["lengths"] = [(v["raw"], v["inches"]) + ((v["count"],) if "count" in v else ()) for v in p["lengths"]]
            print(f"   [{p['tag']}] {p['text']!r} {extra if extra else ''}")
    overlay(page, phrases, out / f"test8_p{number}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
