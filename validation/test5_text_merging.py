"""Test 5: merge PDF text and annotation text, and rebuild stacked fractions, without losing anything.

Usage: python test5_text_merging.py <Plans.pdf> <output_dir> [--gemini]

Every reading keeps its source, page and display-frame box. A stacked fraction is stored as two PDF
words such as 9'-21 and 4". The merge never replaces those words: it adds a reading linked to them.
When digits can be split two ways (1'-115 over 16"), the reading is flagged rather than guessed.
Writes a contact sheet for a person to check. With --gemini, Gemini also reads each crop, once.
The shared code is in ../pipeline.
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.geometry import crop, to_display  # noqa: E402
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.text import annotation_readings, find_fractions  # noqa: E402

ANNOTATION_SAMPLE = 20
FRACTION_SAMPLE = 200
SEED = 5
PROMPT = "Read the text at the center of this drawing crop exactly. Write stacked fractions like 2 1/4. Reply with the text only."


def contact_sheet(items, path):
    out = pymupdf.open()
    columns, width, height = 9, 150, 92
    sheet = out.new_page(width=columns * width + 10, height=height * ((len(items) + columns - 1) // columns) + 10)
    for index, (label, part) in enumerate(items):
        x, y = 5 + (index % columns) * width, 5 + (index // columns) * height
        sheet.insert_text((x, y + 9), label[:50], fontsize=7, color=(0, 0, 1))
        sheet.insert_image(pymupdf.Rect(x, y + 13, x + width - 8, y + height - 4), stream=part.tobytes("png"))
    sheet.get_pixmap(dpi=120).save(path)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    annotations, fractions, unpaired = [], [], []
    for page in doc:
        annotations += annotation_readings(page)
        found, missing = find_fractions(page)
        fractions += found
        unpaired += [(page.number + 1, m[4]) for m in missing]

    print("annotations kept:", len(annotations), "| empty:", sum(not a["text"] for a in annotations))
    lengths = Counter(min(len(a["text"]), 5) for a in annotations)
    print("by length (5 = 5 or more):", sorted(lengths.items()))
    singles = Counter(a["page"] for a in annotations if len(a["text"]) == 1)
    print("single-character annotations by page:", singles.most_common(8))
    print("fractions paired:", len(fractions), "| one reading:", sum(len(f["readings"]) == 1 for f in fractions))
    print("  ambiguous or impossible:", [(f["page"], f["parts"], f["readings"]) for f in fractions if len(f["readings"]) != 1])
    paired = {(f["page"], f["parts"][0]) for f in fractions}
    impossible = [
        (page.number + 1, w[4]) for page in doc for w in page.get_text("words")
        if (m := re.match(r"^\d+'-(\d+)", w[4])) and int(m.group(1)) >= 12 and (page.number + 1, w[4]) not in paired
    ]
    print("  impossible inches left unpaired (must be empty):", impossible)
    seen = Counter((a["page"], a["text"], tuple(round(v) for v in a["box"])) for a in annotations)
    print("  exact duplicate annotations:", sum(c - 1 for c in seen.values()))
    print("  denominators with no partner:", Counter(p for p, _ in unpaired).most_common(), [t for _, t in unpaired][:12])

    rng = random.Random(SEED)
    longer = [a for a in annotations if len(a["text"]) >= 3]
    chosen = rng.sample(longer, ANNOTATION_SAMPLE) if "--gemini" in sys.argv else []
    picked = sorted(rng.sample(fractions, min(FRACTION_SAMPLE, len(fractions))), key=lambda f: f["page"])
    cache, items, expected = {}, [], {}
    for a in chosen:
        label = f"A{len(items) + 1} p{a['page']} {a['text'][:34]}"
        page = doc[a["page"] - 1]
        items.append((label, crop(page, to_display(page, a["box"]), cache=cache)))
        expected[label] = a["text"]
    for f in picked:
        label = f"F{len(items) + 1} p{f['page']} {' | '.join(f['readings'] or f['parts'])}"
        page = doc[f["page"] - 1]
        items.append((label, crop(page, to_display(page, f["box"]), cache=cache)))
        expected[label] = f["readings"]
    contact_sheet(items, out / "test5_contact_sheet.png")
    (out / "test5_expected.json").write_text(json.dumps(expected, indent=1, ensure_ascii=False), encoding="utf-8")
    if "--gemini" in sys.argv:
        gemini = Gemini()
        answers = {label: gemini.ask(PROMPT, [part], label=label) for label, part in items}
        (out / "test5_gemini.json").write_text(json.dumps(answers, indent=1, ensure_ascii=False), encoding="utf-8")
        for label, _ in items:
            print(f"{label} => {answers[label]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
