"""Test 6: identify every sheet from its title block, bookmarks and the drawing index.

Usage: python test6_sheet_identity.py <Plans.pdf> <output_dir> [--no-gemini]

Reads sheet numbers from PDF text and annotations in the bottom-right corner, as displayed. Sheets
with no text go to Gemini, one request each, cached. Sources that disagree are flagged, and sheets
the index lists but the set doesn't contain are reported. Writes a contact sheet of title block
corners for a person to check. The shared code is in ../pipeline.
"""
import sys
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.sheets import bookmark_numbers, corner_crop, find_index, plain, repeated_in_corners, title_block_number  # noqa: E402
from pipeline.text import text_pieces  # noqa: E402

PROMPT = "This is the corner of a drawing's title block. Reply with only the sheet number, exactly as drawn, or null if none is visible."


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    print("bookmarks:", len(doc.get_toc()))

    all_pieces = {page.number + 1: text_pieces(page, split_annotations=True) for page in doc}
    skip = repeated_in_corners(doc, all_pieces)
    print("ignored as project numbers:", sorted(skip))
    bookmarks = bookmark_numbers(doc)
    print("first bookmarks:", doc.get_toc()[:6])
    identities, sources, no_text = {}, {}, {}
    for page in doc:
        number = page.number + 1
        identity, candidates = title_block_number(page, all_pieces[number], skip)
        identities[number], sources[number] = identity, "pdf" if identity else None
        if not identity:
            no_text[number] = corner_crop(page, dpi=200)
        if len(candidates) > 1:
            print(f"  p{number}: several candidates {candidates}, chose {identity}")
    print("sheets sent to Gemini:", sorted(no_text))
    if "--no-gemini" not in sys.argv:
        gemini = Gemini()
        for number, part in no_text.items():
            answer = gemini.ask(PROMPT, [part], label=f"p{number}")
            if answer and answer.lower() != "null":
                identities[number], sources[number] = answer, "gemini"

    for number in sorted(identities):
        mark = bookmarks.get(number)
        note = "" if not mark or plain(mark) == plain(identities[number]) else f" | BOOKMARK SAYS {mark}"
        print(f"p{number}: {identities[number]} ({sources[number]}){note}")
    repeats = [sheet for sheet, count in Counter(identities.values()).items() if count > 1]
    print("no identity:", [n for n, sheet in identities.items() if not sheet])
    print("same number on several pages:", repeats)

    index_page, listed = find_index(all_pieces)
    present = {plain(sheet) for sheet in identities.values() if sheet}
    listed = {plain(sheet) for sheet in listed}
    print(f"index taken from p{index_page}, naming {len(listed)} sheets")
    print("listed but not in the set:", sorted(listed - present))
    print("in the set but not listed:", sorted(present - listed))

    sheet = pymupdf.open().new_page(width=1160, height=1000)
    for index, page in enumerate(doc):
        x, y = 4 + (index % 9) * 128, 4 + (index // 9) * 198
        sheet.insert_text((x, y + 8), f"p{page.number + 1} {identities[page.number + 1]}", fontsize=8, color=(0, 0, 1))
        sheet.insert_image(pymupdf.Rect(x, y + 11, x + 124, y + 194), stream=corner_crop(page, dpi=60).tobytes("png"))
    sheet.get_pixmap(dpi=130).save(out / "test6_title_blocks.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
