"""Test 3: read hand-labeled report values from PDF text, using position, not reading order.

Usage: python test3_report_values.py <geotechnical.pdf> <labels.json>

This tests the text layer and locating values once the row or phrase is known. It doesn't test
an LLM finding those rows, which belongs to Part 4. Results: CORRECT, FLAGGED or WRONG.
"""
import json
import re
import sys

import pymupdf

ROW_TOLERANCE = 9
MATH_TOLERANCE = 0.005


def page_words(page):
    words = sorted(page.get_text("words"), key=lambda w: (w[5], w[6], w[7]))
    spans, parts, offset = [], [], 0
    for word in words:
        spans.append((offset, offset + len(word[4]), word))
        parts.append(word[4])
        offset += len(word[4]) + 1
    return " ".join(parts), spans


def words_for(spans, start, end):
    return [word for s, e, word in spans if s < end and e > start]


def read_table(page, anchor, pattern):
    """Take the value to the right of the label whose row center is closest to the label's."""
    text, spans = page_words(page)
    found = text.find(anchor)
    if found < 0:
        return None, None, "label not found"
    label = words_for(spans, found, found + len(anchor))[-1]
    center = (label[1] + label[3]) / 2
    candidates = []
    for word in page.get_text("words"):
        distance = abs((word[1] + word[3]) / 2 - center)
        if word[0] > label[2] and distance <= ROW_TOLERANCE and re.fullmatch(pattern.strip("^$"), word[4]):
            candidates.append((distance, word))
    if not candidates:
        return None, None, "no value in this row"
    candidates.sort(key=lambda item: item[0])
    if len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 2:
        return None, None, "two possible values"
    return candidates[0][1][4], pymupdf.Rect(candidates[0][1][:4]), None


def read_prose(page, pattern):
    text, spans = page_words(page)
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1:
        return None, None, f"{len(matches)} matches"
    match = matches[0]
    boxes = words_for(spans, match.start(1), match.end(1))
    return match.group(1), pymupdf.Rect(boxes[0][:4]), None


def number(value):
    return float(value.rstrip("g")) if value else None


def seismic_flags(values):
    """Each report's seismic table should agree with its own formulas."""
    rules = [
        ("SMS = Fa x Ss", "SMS", lambda v: v["Fa"] * v["Ss"]), ("SM1 = Fv x S1", "SM1", lambda v: v["Fv"] * v["S1"]),
        ("SDS = 2/3 SMS", "SDS", lambda v: 2 / 3 * v["SMS"]), ("SD1 = 2/3 SM1", "SD1", lambda v: 2 / 3 * v["SM1"]),
    ]
    flags = []
    for report, group in values.items():
        for name, target, formula in rules:
            try:
                expected = formula(group)
                if abs(expected - group[target]) > MATH_TOLERANCE:
                    flags.append(f"{report}: {name} gives {expected:.3f}, table says {group[target]:.3f}")
            except KeyError as error:
                flags.append(f"{report}: {name} not checked, {error.args[0]} unavailable")
    return flags


def main():
    doc = pymupdf.open(sys.argv[1])
    labels = json.load(open(sys.argv[2], encoding="utf-8"))
    rows, seismic = [], {}
    for group in labels["groups"]:
        page = doc[group["page"] - 1]
        for item in group["items"]:
            name, anchor, expected = item[:3]
            pattern = item[3] if len(item) > 3 else labels["seismic_pattern"]
            value, box, reason = read_table(page, anchor, pattern)
            rows.append((group["report"], group["page"], name, expected, value, box, reason))
            if value and pattern == labels["seismic_pattern"]:
                seismic.setdefault(group["report"], {})[name] = number(value)
    for report, page_number, name, pattern, expected in labels["prose"]:
        value, box, reason = read_prose(doc[page_number - 1], pattern)
        rows.append((report, page_number, name, expected, value, box, reason))
    tally = {"CORRECT": 0, "FLAGGED": 0, "WRONG": 0}
    for report, page_number, name, expected, value, box, reason in rows:
        located = box is not None and value in " ".join(doc[page_number - 1].get_text(clip=box + (-1, -1, 1, 1)).split())
        status = "FLAGGED" if value is None else "CORRECT" if value == expected and located else "WRONG"
        tally[status] += 1
        if status != "CORRECT":
            print(f"{status}: {report} p{page_number} {name}, expected {expected}, got {value} ({reason or 'location failed'})")
    print("total", len(rows), tally)
    print("self-check flags:", *(seismic_flags(seismic) or ["none"]), sep="\n  ")
    print("TEST 3:", "PASS" if tally["WRONG"] == 0 else "FAIL")
    return 0 if tally["WRONG"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
