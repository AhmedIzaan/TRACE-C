"""Test 7: find the views on a sheet with Gemini, and check them against exact PDF text.

Usage: python test7_view_finding.py <Plans.pdf> <output_dir> [--reuse]

For each sheet, Gemini returns boxes for views, notes, schedules and the title block. Two checks
need no model: every scale label should fall inside exactly one view, and every text piece should
fall inside some box. Leftover text is listed, never dropped. Overlays are written for a person to
count missed and extra views. Answers are saved, and --reuse rereads them instead of calling again.
The key is loaded from ../.env and never printed.
"""
import json
import re
import sys
from pathlib import Path

import pymupdf
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.geometry import center, from_box_2d, to_display  # noqa: E402
from pipeline.text import text_pieces  # noqa: E402

PAGES = [6, 7, 8, 9, 10, 14, 24, 25, 27, 28, 29, 30, 31, 32, 33, 34, 35, 40, 41, 42]
LONG_SIDE = 3072
PAD = 4
PROMPT = (
    "This is a whole construction drawing sheet. Find every separate region: each drawing view "
    "(plan, section, elevation or detail, including its labels, dimensions, title and number bubble), "
    "each notes block, each table or schedule, each legend, and the title block. Give each region a kind "
    "(view, notes, table, legend, title_block), its number and title as printed or null, its scale as "
    "printed or null, and its bounding box as box_2d [ymin, xmin, ymax, xmax] normalized to 0-1000."
)


class Region(BaseModel):
    kind: str
    number: str | None
    title: str | None
    scale: str | None
    box_2d: list[int]


class Regions(BaseModel):
    regions: list[Region]


def scale_labels(page):
    """Scale labels such as 1" = 1'-0", read from whole lines because each part is its own word."""
    pattern = re.compile(r"""(\d+(?:/\d+)?\s*["”]\s*=\s*\d+\s*['’](?:\s*-\s*\d+\s*["”])?|\bN\.?T\.?S\b\.?|\bNOT TO SCALE\b)""", re.I)
    lines = {}
    for w in page.get_text("words"):
        lines.setdefault((w[5], w[6]), []).append(w)
    found = []
    for words in lines.values():
        text = " ".join(w[4] for w in words)
        if pattern.search(text):
            box = pymupdf.Rect(words[0][:4])
            for w in words[1:]:
                box |= pymupdf.Rect(w[:4])
            found.append((text, to_display(page, box)))
    for annot in page.annots() or []:
        content = " ".join(annot.info.get("content", "").split())
        if pattern.search(content):
            found.append((content, to_display(page, annot.rect)))
    return found

def ask(gemini, page):
    zoom = LONG_SIDE / max(page.rect.width, page.rect.height)
    image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    answer = gemini.ask(PROMPT, [image], schema=Regions, label=f"p{page.number + 1}", pause=5)
    return answer["regions"] if answer else None


def to_rect(page, region):
    return from_box_2d(page, region["box_2d"], pad=PAD)


def overlay(page, regions, labels, leftovers, path):
    pix = page.get_pixmap(dpi=40)
    scale = 40 / 72
    doc = pymupdf.open()
    canvas = doc.new_page(width=pix.width, height=pix.height)
    canvas.insert_image(canvas.rect, pixmap=pix)
    colors = {"view": (1, 0, 0), "notes": (0, 0.5, 0), "table": (0, 0, 1), "legend": (0.6, 0, 0.6), "title_block": (0.5, 0.5, 0.5)}
    for region, rect in regions:
        color = colors.get(region["kind"], (1, 0.5, 0))
        canvas.draw_rect(rect * scale, color=color, width=1)
        canvas.insert_text((rect.x0 * scale + 2, rect.y0 * scale + 9), f"{region['kind'][:5]} {region['number'] or ''}", fontsize=8, color=color)
    for _, box in labels:
        canvas.draw_circle(center(box) * scale, 3, color=(1, 0.5, 0), width=1.5)
    for _, box in leftovers:
        canvas.draw_rect(box * scale, color=(1, 0, 1), fill=(1, 0, 1))
    canvas.insert_text((6, 14), f"p{page.number + 1}", fontsize=12, color=(0, 0, 1))
    canvas.get_pixmap().save(path)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    saved_path = out / "test7_regions.json"
    saved = json.loads(saved_path.read_text(encoding="utf-8")) if saved_path.exists() else {}
    gemini = None if "--reuse" in sys.argv else Gemini()

    totals = {"views": 0, "labels": 0, "label_in_one_view": 0, "label_in_none": 0, "label_in_several": 0, "pieces": 0, "leftover": 0}
    for number in PAGES:
        page = doc[number - 1]
        if str(number) not in saved and gemini:
            regions = ask(gemini, page)
            if regions is None:
                continue
            saved[str(number)] = regions
            saved_path.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
        if str(number) not in saved:
            continue
        regions = [(r, to_rect(page, r)) for r in saved[str(number)]]
        views = [rect for r, rect in regions if r["kind"] == "view"]
        pieces = text_pieces(page)
        labels = scale_labels(page)
        inside = [sum(rect.contains(center(box)) for rect in views) for _, box in labels]
        leftovers = [(t, b) for t, b in pieces if not any(rect.contains(center(b)) for _, rect in regions)]
        totals["views"] += len(views)
        totals["labels"] += len(labels)
        totals["label_in_one_view"] += inside.count(1)
        totals["label_in_none"] += inside.count(0)
        totals["label_in_several"] += sum(n > 1 for n in inside)
        totals["pieces"] += len(pieces)
        totals["leftover"] += len(leftovers)
        kinds = {}
        for r, _ in regions:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        print(f"p{number}: {kinds}; scale labels {len(labels)}, in one view {inside.count(1)}, none {inside.count(0)}, several {sum(n > 1 for n in inside)}; text leftover {len(leftovers)}/{len(pieces)} {[t for t, _ in leftovers][:6]}")
        overlay(page, regions, labels, leftovers, out / f"test7_p{number}.png")
        missing = [t for (t, b), n in zip(labels, inside) if n != 1]
        if missing:
            print("   scale labels not in exactly one view:", missing)
    print("totals:", totals)
    return 0


if __name__ == "__main__":
    sys.exit(main())
