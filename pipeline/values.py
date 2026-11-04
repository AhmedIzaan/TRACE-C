"""Parse values out of drawing text. The raw text is always kept next to the parsed value."""
import re

# 1'-2", 1' - 2 1/2", 3-3/4", 1 1/2", 1/4", 9"
LENGTH = re.compile(
    r"""(?<![\d#/.])(?:(?P<ft>\d+)\s*['’]\s*(?:-\s*)?)?"""
    r"""(?:(?P<inch>\d+)(?:(?:\s+|-)(?P<num>\d+)/(?P<den>\d+))?|(?P<num0>\d+)/(?P<den0>\d+))\s*["”]"""
)
FEET_ONLY = re.compile(r"""(?<![\d#/.])(?P<ft>\d+)\s*['’](?!\s*-?\s*\d)""")
# 3-3/4" DIA BOLTS is three bolts of 3/4", not 3.75". A count comes before a dash only ahead of DIA.
COUNT_DIA = re.compile(r"""(?<![\d/])(?P<count>\d+)\s*-\s*(?P<size>\d+(?:/\d+)?)\s*["”]\s*(?:DIA|Ø)""", re.I)
BAR_COUNT = re.compile(r"(?<![\d])(\d+)\s*-\s*#(\d{1,2})\b")
BAR = re.compile(r"(?<![\w])#(\d{1,2})\b")
BAR_SIZES = range(3, 19)
SPACING = re.compile(r"(?:\bAT\b|@)\s*(.+)", re.I)
SEE = re.compile(r"\bSEE\s+([A-Z0-9][A-Z0-9 .\-/]*?)(?=,|$|\s+(?:FOR|AT|TOF|TOS)\b)")


def lengths(text):
    """Every length in the text as {raw, inches}, in order."""
    found, taken = [], []
    for m in COUNT_DIA.finditer(text):
        size = m["size"].split("/")
        inches = int(size[0]) / int(size[1]) if len(size) == 2 else int(size[0])
        found.append((m.start(), {"raw": m.group(0).strip(), "inches": inches, "count": int(m["count"]), "what": "diameter"}))
        taken.append(range(m.start(), m.end()))
    for m in LENGTH.finditer(text):
        if any(m.start() in r for r in taken):
            continue
        inches = int(m["ft"] or 0) * 12 + int(m["inch"] or 0)
        num, den = m["num"] or m["num0"], m["den"] or m["den0"]
        if num:
            inches += int(num) / int(den)
        found.append((m.start(), {"raw": m.group(0).strip(), "inches": inches}))
        taken.append(range(m.start(), m.end()))
    for m in FEET_ONLY.finditer(text):
        if not any(m.start() in r for r in taken):
            found.append((m.start(), {"raw": m.group(0), "inches": int(m["ft"]) * 12}))
    return [value for _, value in sorted(found, key=lambda item: item[0])]


def is_rebar(text):
    """Bar sizes run #3 to #18, so NORTH #215 is an address, not a bar."""
    return any(int(m[1]) in BAR_SIZES for m in BAR.finditer(text))


def rebar(text):
    """Bar count, size and spacing, such as 4-#6 CONT T&B or #4 AT 9" OC T&B."""
    result = {}
    count = BAR_COUNT.search(text)
    if count:
        result["count"], result["bar"] = int(count[1]), int(count[2])
    elif BAR.search(text):
        result["bar"] = int(BAR.search(text)[1])
    spacing = SPACING.search(text)
    if spacing and lengths(spacing[1]):
        result["spacing_inches"] = lengths(spacing[1])[0]["inches"]
    upper = text.upper()
    if "T&B" in upper:
        result["layers"] = "top and bottom"
    if "EW" in upper.split() or "E.W." in upper:
        result["layers"] = "each way"
    if "CONT" in upper.split():
        result["continuous"] = True
    return result


def see(text):
    """What a note sends the reader to: SEE PLAN, SEE CIVIL, SEE LANDSCAPE DWGS."""
    m = SEE.search(text.upper())
    return m[1].strip() if m else None


def flags(text):
    words = set(re.findall(r"[A-Z]+", text.upper()))
    return sorted(words & {"TYP", "UNO", "SIM", "NTS", "EQ", "MIN", "MAX", "CLR"})
