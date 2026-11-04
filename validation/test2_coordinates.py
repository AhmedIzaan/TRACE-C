"""Test 2: do stored coordinates crop the right place on rotated and unrotated sheets?

Usage: python test2_coordinates.py <Plans.pdf> <output.png>
Builds a labeled contact sheet, which a person checks by eye. A red outline marks the target.
Text and annotation rectangles come back in the unrotated page frame, so each is converted
to display coordinates before cropping.
"""
import sys

import pymupdf

DPI = 200
SCALE = DPI / 72
PAD = 26
TEXT_TARGETS = [
    (4, "CONSTRUCTION LEGEND"), (5, "TYP."), (6, "OUTSIDE EDGE"), (7, "STONE FACING"),
    (8, "VERTICAL BENT"), (9, "9'-21"), (10, "ROUGH SAWN"), (17, "SITE LOCATION"),
    (28, "WASHED AGGREGATE"), (29, "CORRUGAED"), (31, "3,000"), (31, "5,000"),
    (33, "W12X26"), (34, "TYP FOOTING DETAIL"), (35, "KIOSK FOUNDATION PLAN"),
]
ANNOTATION_TARGETS = [(4, "1790"), (18, "1795.1"), (19, "1802.9"), (44, "OAKS STAIRWAY")]
RED = (255, 0, 0)


def to_display(page, rect):
    """Convert an unrotated-frame rectangle to the frame of the page as displayed."""
    turned = rect * page.rotation_matrix
    turned.normalize()
    return turned


def crop(page, rect, cache):
    """Render the page as displayed, outline the target, then cut around it."""
    if page.number not in cache:
        cache[page.number] = page.get_pixmap(dpi=DPI)
    full = cache[page.number]
    left, top = int(rect.x0 * SCALE), int(rect.y0 * SCALE)
    right, bottom = int(rect.x1 * SCALE) + 1, int(rect.y1 * SCALE) + 1
    box = pymupdf.IRect(
        max(0, int((rect.x0 - PAD) * SCALE)), max(0, int((rect.y0 - PAD) * SCALE)),
        min(full.width, int((rect.x1 + PAD) * SCALE)), min(full.height, int((rect.y1 + PAD) * SCALE)),
    )
    if box.is_empty:
        return None
    part = pymupdf.Pixmap(full.colorspace, box)
    part.copy(full, box)
    for strip in (
        pymupdf.IRect(left - 3, top - 3, right + 3, top - 1), pymupdf.IRect(left - 3, bottom + 1, right + 3, bottom + 3),
        pymupdf.IRect(left - 3, top - 3, left - 1, bottom + 3), pymupdf.IRect(right + 1, top - 3, right + 3, bottom + 3),
    ):
        part.set_rect(strip & box, RED)
    return part


def main():
    doc = pymupdf.open(sys.argv[1])
    items, cache, failures = [], {}, 0
    for number, query in TEXT_TARGETS:
        page = doc[number - 1]
        hits = page.search_for(query)
        if hits:
            items.append((page, to_display(page, hits[0]), f"{len(items) + 1}. p{number} rot{page.rotation} {query}"))
        else:
            failures += 1
            print("NOT FOUND", number, query)
    for number, query in ANNOTATION_TARGETS:
        page = doc[number - 1]
        match = next((a for a in page.annots() or [] if a.info.get("content", "").startswith(query)), None)
        if match:
            items.append((page, to_display(page, match.rect), f"{len(items) + 1}. p{number} rot{page.rotation} annot {query}"))
        else:
            failures += 1
            print("NOT FOUND annotation", number, query)
    out = pymupdf.open()
    sheet = out.new_page(width=1200, height=160 * ((len(items) + 4) // 5) + 10)
    for index, (page, rect, label) in enumerate(items):
        x, y = 5 + (index % 5) * 238, 5 + (index // 5) * 160
        part = crop(page, rect, cache)
        sheet.insert_text((x, y + 10), label[:44], fontsize=8, color=(0, 0, 1))
        if part is None:
            failures += 1
            print("EMPTY CROP", label)
            continue
        sheet.insert_image(pymupdf.Rect(x, y + 14, x + 230, y + 150), stream=part.tobytes("png"))
    sheet.get_pixmap(dpi=110).save(sys.argv[2])
    print(f"tiles: {len(items)}, automatic failures: {failures}")


if __name__ == "__main__":
    main()
