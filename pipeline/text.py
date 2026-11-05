"""Exact text from the PDF: words, annotations and rebuilt stacked fractions. Nothing is dropped."""
import re

import pymupdf

from .geometry import to_display

LEADING = re.compile(r"^(.*?)(\d+)$")
PIECE = re.compile(r'^(2|4|8|16|32|64)"(.*)$')


def text_dict(page, textpage=None):
    """Text blocks and lines only. The default "dict" also copies every embedded image's bytes, which
    took 4 s on a sheet with large photos and is never used."""
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    return page.get_text("dict", flags=flags, textpage=textpage)


def text_pieces(page, split_annotations=False):
    """(text, display box) for every PDF word and every annotation. Annotations can be split into words."""
    pieces = [(w[4], to_display(page, w[:4])) for w in page.get_text("words")]
    for annot in page.annots() or []:
        content = " ".join(annot.info.get("content", "").split())
        if not content:
            continue
        box = to_display(page, annot.rect)
        pieces += [(part, box) for part in content.split()] if split_annotations else [(content, box)]
    return pieces


def annotation_readings(page):
    return [
        {"page": page.number + 1, "text": " ".join(a.info.get("content", "").split()), "box": pymupdf.Rect(a.rect)}
        for a in page.annots() or []
    ]


def word_directions(page):
    """Map each word box to its text direction, which words alone don't report."""
    lines = [(tuple(line["bbox"]), line["dir"]) for block in text_dict(page)["blocks"] for line in block.get("lines", [])]
    known = {}

    def direction(word):
        # Plain comparisons with PyMuPDF's rule (x0 <= x < x1); Rect.contains here took 100 s on a dense sheet.
        key = tuple(word[:4])
        if key not in known:
            cx, cy = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
            known[key] = next((d for (x0, y0, x1, y1), d in lines if x0 <= cx < x1 and y0 <= cy < y1), (1.0, 0.0))
        return known[key]
    return direction


def split_options(digits, denominator, has_feet):
    """Ways to split digits into whole inches and a reduced numerator. '215' over 16 gives (2, 15)."""
    options = []
    for cut in range(0, len(digits)):
        whole, numerator = digits[:cut], digits[cut:]
        if numerator.startswith("0") or (whole.startswith("0") and whole != "0"):
            continue
        n = int(numerator)
        if not 0 < n < denominator or n % 2 == 0 or (whole and has_feet and int(whole) >= 12):
            continue
        # After feet, AutoCAD always writes the whole inches, so 4'-5/16" can't be a real reading.
        if has_feet and not whole:
            continue
        options.append((whole, numerator))
    return options


def along_across(word, reference, dx, dy):
    """Center offset of a word from a reference word, along and across the text direction."""
    x = (word[0] + word[2] - reference[0] - reference[2]) / 2
    y = (word[1] + word[3] - reference[1] - reference[3]) / 2
    return x * dx + y * dy, x * -dy + y * dx


def word_before(word, words, direction, dx, dy):
    """The word ending in a digit directly before this one, if any. A stacked numerator sits higher than the whole number. Rebar marks don't count."""
    length = abs(word[2] - word[0]) * abs(dx) + abs(word[3] - word[1]) * abs(dy)
    for other in words:
        if other is word or not other[4][-1:].isdigit() or other[4].startswith("#") or direction(other) != (dx, dy):
            continue
        shift, offset = along_across(other, word, dx, dy)
        other_length = abs(other[2] - other[0]) * abs(dx) + abs(other[3] - other[1]) * abs(dy)
        if shift < 0 and abs(offset) <= 8 and -shift - (length + other_length) / 2 <= 8:
            return other
    return None


def find_fractions(page):
    """Pair each denominator word with the word beside it, and with its numerator if that is separate.

    Depending on how the CAD text was exported, the numerator is either the last digits of the
    leading word (9'-21 over 4") or its own word (4'-5, 9, 16"). Boxes are in the PDF frame.
    """
    words = page.get_text("words")
    direction = word_directions(page)
    results, unpaired = [], []
    for piece in words:
        match = PIECE.match(piece[4])
        if not match:
            continue
        dx, dy = direction(piece)
        best = None
        for word in words:
            if word is piece or not LEADING.match(word[4]):
                continue
            if word[0] > piece[2] + 30 or word[2] < piece[0] - 30 or word[1] > piece[3] + 30 or word[3] < piece[1] - 30:
                continue
            if direction(word) != (dx, dy):
                continue
            word_end = word[2] * dx + word[3] * dy if dx + dy > 0 else word[0] * dx + word[1] * dy
            piece_start = piece[0] * dx + piece[1] * dy if dx + dy > 0 else piece[2] * dx + piece[3] * dy
            along = word_end - piece_start
            across = abs(along_across(word, piece, dx, dy)[1])
            if -2 <= along <= 20 and 1.5 <= across <= 9 and (best is None or across < best[0]):
                best = (across, word)
        if best is None:
            unpaired.append(piece)
            continue
        word = best[1]
        side = along_across(word, piece, dx, dy)[1]
        separate = None
        for other in words:
            if other is word or other is piece or not other[4].isdigit():
                continue
            shift, offset = along_across(other, piece, dx, dy)
            if abs(shift) <= 9 and abs(offset) > abs(side) + 1.5 and abs(offset) <= 18 and offset * side > 0:
                separate = other
                break
        lead = LEADING.match(word[4])
        prefix, digits = lead.group(1), lead.group(2)
        denominator, suffix = int(match.group(1)), match.group(2)
        has_feet = prefix.endswith("'-")
        used = [word] + ([separate] if separate is not None else []) + [piece]
        if separate is not None:
            n = int(separate[4])
            valid = 0 < n < denominator and n % 2 == 1 and (not has_feet or int(digits) < 12)
            readings = [f'{prefix}{digits} {n}/{denominator}"{suffix}'] if valid else []
        else:
            readings = [
                f'{prefix}{w + " " if w else ""}{n}/{denominator}"{suffix}'
                for w, n in split_options(digits, denominator, has_feet)
            ]
            # The whole number can be its own word, as in 1 1/2" or 5 5/8"x5. Without it, 1 1/2" reads as 1/2".
            if not prefix and len(readings) == 1 and "/" in readings[0].split()[0]:
                before = word_before(word, words, direction, dx, dy)
                if before is not None:
                    readings = [f"{before[4]} {readings[0]}"]
                    used = [before] + used
                    word = before
        box = pymupdf.Rect(word[:4]) | pymupdf.Rect(piece[:4])
        parts = [word[4]] + ([separate[4]] if separate is not None else []) + [piece[4]]
        results.append({"page": page.number + 1, "parts": parts, "readings": readings, "box": box, "words": used})
    return results, unpaired
