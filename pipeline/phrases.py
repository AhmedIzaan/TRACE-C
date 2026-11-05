"""Group PDF text lines into phrases, and tag each phrase with what it is.

A line from the PDF is usually one CAD text line. A phrase is one label as a person reads it: lines
of the same size and direction, starting at the same place and stacked one under the next. Reference
bubbles (2 over S-202) are paired first. Every line ends up in exactly one phrase, and every phrase
gets a tag; "note" is the tag when nothing more specific fits. Boxes are in the PDF frame.
"""
import re

import pymupdf

from . import values
from .sheets import SHEET
from .text import find_fractions, text_dict

SCALE = re.compile(r"""^(\d+(?:\s+\d+/\d+|/\d+)?\s*["”]\s*=\s*\d+\s*['’](?:\s*-\s*\d+\s*["”])?|N\.?T\.?S\.?|NOT TO SCALE)$""", re.I)
LEVEL = re.compile(r"\b(TOF|TOS|TOW|TOC|BOF|EL|ELEV|T\.O\.[A-Z]+)\b")
DIMENSION_WORDS = {"TYP", "THK", "CLR", "MIN", "MAX", "OC", "EQ", "CL", "(TYP)", "O.C.", "DIA"}
TITLE_SIZE = 15


class Line:
    def __init__(self, text, box, direction, size, block=None, font=None, bold=False):
        self.text, self.box, self.size = " ".join(text.split()), pymupdf.Rect(box), size
        self.dir = (round(direction[0]), round(direction[1]))
        self.block = block   # index of the PDF text block holding this line; None for annotations
        self.font, self.bold = font, bold   # first span's font name; bold from flags or font name

    def along(self):
        """(start, end) along the reading direction."""
        dx, dy = self.dir
        ends = [x * dx + y * dy for x in (self.box.x0, self.box.x1) for y in (self.box.y0, self.box.y1)]
        return min(ends), max(ends)

    def across(self):
        """Center position across the reading direction; larger means further down the stack."""
        dx, dy = self.dir
        cx, cy = (self.box.x0 + self.box.x1) / 2, (self.box.y0 + self.box.y1) / 2
        return -cx * dy + cy * dx

    def height(self):
        return self.box.height if self.dir[1] == 0 else self.box.width


def lines(page):
    """Text lines with stacked fractions rebuilt in place, plus annotations as lines of their own."""
    # A fraction's pieces are replaced by word position, not by text. Each word goes to the smallest
    # line box holding its center; the words' own block and line numbers don't match the dict's.
    held = [(n, line) for n, b in enumerate(text_dict(page)["blocks"]) for line in b.get("lines", [])]
    all_lines = [line for _, line in held]
    boxes = [line["bbox"] for line in all_lines]
    texts = ["".join(span["text"] for span in line["spans"]).split() for line in all_lines]
    words = {}
    for w in page.get_text("words"):
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        # Text drawn twice in one place: each copy goes to a line still missing that word.
        holding = [
            (texts[i].count(w[4]) <= [x[4] for x in words.get(i, [])].count(w[4]), (b[2] - b[0]) * (b[3] - b[1]), i)
            for i, b in enumerate(boxes) if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]
        ]
        holding = [(area, i) for _, area, i in sorted(holding)]
        if not holding:
            holding = sorted((abs((b[0] + b[2]) / 2 - cx) + abs((b[1] + b[3]) / 2 - cy), i) for i, b in enumerate(boxes))
        words.setdefault(holding[0][1], []).append(w)
    replace, grow = {}, {}
    for fraction in find_fractions(page)[0]:
        if len(fraction["readings"]) == 1:
            lead, *rest = fraction["words"]
            replace[lead[5:8]] = fraction["readings"][0]
            replace.update({other[5:8]: "" for other in rest})
            grow[lead[5:8]] = [other[:4] for other in rest]
    found = []
    for number, line in enumerate(all_lines):
        dx, dy = line["dir"]
        parts = sorted(words.get(number, []), key=lambda w: (w[0] + w[2]) * dx + (w[1] + w[3]) * dy)
        text = " ".join(replace.get(w[5:8], w[4]) for w in parts)
        if not text.strip():
            continue
        span = line["spans"][0]
        bold = bool(span["flags"] & 16) or "bold" in span["font"].lower()
        found.append(Line(text, line["bbox"], line["dir"], round(span["size"], 1), held[number][0], span["font"], bold))
        for w in parts:
            for box in grow.get(w[5:8], []):
                found[-1].box |= pymupdf.Rect(box)
    for annot in page.annots() or []:
        content = " ".join(annot.info.get("content", "").split())
        if content:
            found.append(Line(content, annot.rect, (1, 0), round(annot.rect.height, 1)))
    return found


def _bubbles(found):
    """A short mark centered over a sheet number, same size: a reference bubble such as 2 over S-202."""
    pairs, used = [], set()
    for top in found:
        if len(top.text) > 4 or not top.text.replace(".", "").isalnum() or id(top) in used:
            continue
        for bottom in found:
            if bottom is top or id(bottom) in used or bottom.dir != top.dir or abs(bottom.size - top.size) > 0.3:
                continue
            if not (SHEET.match(bottom.text) and "-" in bottom.text):
                continue
            (a0, a1), (b0, b1) = top.along(), bottom.along()
            gap = bottom.across() - top.across()
            if abs((a0 + a1) / 2 - (b0 + b1) / 2) <= 4 and 0 < gap <= 1.8 * top.height():
                pairs.append([top, bottom])
                used |= {id(top), id(bottom)}
                break
    return pairs, used


def _stacked(upper, lower):
    if upper.dir != lower.dir or abs(upper.size - lower.size) > 0.3:
        return False
    gap = lower.across() - upper.across()
    return abs(upper.along()[0] - lower.along()[0]) <= 3 and 0.6 * upper.height() <= gap <= 1.6 * upper.height()


def group(found):
    """Phrases as lists of lines, top line first."""
    pairs, used = _bubbles(found)
    rest = sorted((line for line in found if id(line) not in used), key=lambda line: (line.dir, line.across()))
    phrases = [{"lines": pair, "bubble": True} for pair in pairs]
    open_phrases = []
    for line in rest:
        for phrase in open_phrases:
            if _stacked(phrase["lines"][-1], line):
                phrase["lines"].append(line)
                break
        else:
            phrase = {"lines": [line], "bubble": False}
            open_phrases.append(phrase)
            phrases.append(phrase)
    return phrases


def tag(phrase):
    """Add text, box, tag and parsed values to a phrase. The raw text stays as printed."""
    lines_ = phrase["lines"]
    text = " ".join(line.text for line in lines_)
    box = pymupdf.Rect(lines_[0].box)
    for line in lines_[1:]:
        box |= line.box
    upper = text.upper()
    leftover = LEVEL.sub("", values.LENGTH.sub("", upper)).split()
    result = {"text": text, "box": box, "size": lines_[0].size, "dir": lines_[0].dir}
    if phrase["bubble"]:
        result.update(tag="reference", detail=lines_[0].text, sheet=lines_[1].text)
    elif not re.search(r"[A-Za-z0-9]", text):
        result["tag"] = "symbol"
    elif SCALE.match(text):
        result["tag"] = "scale"
    elif lines_[0].size >= TITLE_SIZE:
        result["tag"] = "title"
    elif values.is_rebar(text):
        result.update(tag="rebar", **values.rebar(text))
    elif LEVEL.search(upper):
        result["tag"] = "level"
    elif values.lengths(text) and all(word in DIMENSION_WORDS or word == "-" for word in leftover):
        result["tag"] = "dimension"
    elif re.search(r"\bGRID\b|^C/?L\b", upper):
        result["tag"] = "grid"
    elif re.fullmatch(r"\d+/\d+", text):
        result["tag"] = "weld"
    elif re.fullmatch(r"[A-Z]", text) and lines_[0].size >= 12:
        result["tag"] = "section_cut"
    else:
        result["tag"] = "note"
    found = values.lengths(text)
    if found and result["tag"] != "scale":
        result["lengths"] = found
        if result["tag"] == "dimension" and len(found) == 1:
            result["inches"] = found[0]["inches"]
    if values.see(text):
        result["see"] = values.see(text)
    if values.flags(text):
        result["flags"] = values.flags(text)
    return result


def _attach_qualifiers(phrases):
    """A lone TYP, THK or CLR beside a dimension belongs to it, even across the dimension line (1'-2" | THK)."""
    tagged = [(phrase, tag(phrase)) for phrase in phrases]
    dimensions = [(phrase, t) for phrase, t in tagged if t["tag"] == "dimension"]
    keep = []
    for phrase, t in tagged:
        line = phrase["lines"][0]
        if len(phrase["lines"]) == 1 and t["text"].upper() in DIMENSION_WORDS:
            best = None
            for owner, d in dimensions:
                last = owner["lines"][-1]
                if last.dir != line.dir or abs(last.size - line.size) > 0.3:
                    continue
                (a0, a1), (b0, b1) = last.along(), line.along()
                overlap = min(a1, b1) - max(a0, b0)
                gap = line.across() - last.across()
                if overlap > 0 and 0 < gap <= 2.2 * last.height() and (best is None or gap < best[0]):
                    best = (gap, owner)
            if best is not None:
                best[1]["lines"].append(line)
                continue
        keep.append(phrase)
    return keep


def read_phrases(page):
    """Tagged phrases. Text drawn twice in the same place is kept once, with copies counted."""
    kept = []
    for p in (tag(phrase) for phrase in _attach_qualifiers(group(lines(page)))):
        same = next((k for k in kept if k["text"] == p["text"] and all(abs(a - b) <= 2 for a, b in zip(k["box"], p["box"]))), None)
        if same is not None:
            same["copies"] = same.get("copies", 1) + 1
        else:
            kept.append(p)
    return kept
