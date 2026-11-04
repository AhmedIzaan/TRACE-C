"""Facts: one value with its type, unit, conditions and source (Part 4, format B).

Reports: Gemini reads each foundation paragraph into fields copied exactly as printed. It does no
arithmetic and no unit conversion; code does both. Every answer is then checked by rules: the quote
must be in the paragraph, the value and unit words must be in the quote, the type must be on the
fixed list and the unit must suit the type. Anything that fails goes to the reviewer.

Drawings: the S-101 bearing table and soil notes are read by rules (Test 9 table reader).
"""
import re

from pydantic import BaseModel

from .reports import DATE, iso, norm

# type: (unit after normalizing, what it means; the description is also given to the model)
TYPES = {
    "allowable_bearing": ("psf", "basic allowable soil bearing pressure"),
    "bearing_increase_depth": ("psf/ft", "increase of allowable bearing for each additional depth"),
    "bearing_increase_width": ("psf/ft", "increase of allowable bearing for each additional width"),
    "bearing_max": ("psf", "maximum allowable bearing pressure after increases"),
    "short_term_increase": ("ratio", "allowed increase of bearing for short-term loads such as wind or seismic"),
    "min_footing_depth": ("in", "footing depth the bearing value is based on, or minimum footing depth"),
    "min_footing_width": ("in", "footing width the bearing value is based on, or minimum footing width"),
    "passive_pressure": ("psf/ft", "passive earth pressure as equivalent fluid density"),
    "passive_max": ("psf", "maximum passive earth pressure"),
    "friction_coefficient": ("ratio", "coefficient of friction between soil and concrete"),
    "passive_reduction_combined": ("ratio", "reduction of passive pressure when combined with friction"),
    "site_class": ("text", "seismic site class"),
    "defers_to": ("text", "the paragraph tells the reader to take design values from another document"),
}
KEYWORDS = re.compile(r"bearing capacity|allowable bearing|passive (?:earth )?pressure|coefficient of friction|"
                      r"footing design|foundation width|foundation depth|site class", re.I)
SECTION = re.compile(r"(?:(?<=\s)|^)([1-9]\d?(?:\.\d{1,2})+)\s+(?=[A-Z])")  # 5.3.1.1, not 0.2 or 34.2299
WORD_NUMBERS = {"one-third": 1 / 3, "one third": 1 / 3, "one-half": 0.5, "one half": 0.5, "two-thirds": 2 / 3}
PROMPT = """Below are numbered paragraphs from a geotechnical report. List every foundation design value they give,
using only these types:
{types}
For each value copy, exactly as printed and without changing any word: the value (for example 3,000 or
one-third or 0.44), its unit words (for example pounds per square foot (psf)), and for an increase the words
saying per how much (for example each additional 12 inches in depth). Also give what footings or conditions
it applies to, any conditions or limits, and the full sentence it comes from as quote, copied exactly.
Do not calculate or convert anything. If a paragraph says design values should be taken from another
document, give type defers_to with that document's name as printed as the value. Skip everything else.

{paragraphs}"""


class Item(BaseModel):
    paragraph: int
    type: str
    value: str
    unit: str | None
    per: str | None
    applies_to: str | None
    conditions: list[str]
    quote: str


class Answer(BaseModel):
    facts: list[Item]


def squash(text):
    text = (text or "").replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return " ".join(text.lower().split())


def paragraphs(doc, report):
    """Foundation paragraphs of one report: page text cut at section numbers, kept if a keyword appears."""
    found = []
    for number in range(report["first_page"], report["last_page"] + 1):
        text = norm(doc[number - 1])
        cuts = [0] + [m.start() for m in SECTION.finditer(text)] + [len(text)]
        for a, b in zip(cuts, cuts[1:]):
            part = text[a:b].strip()
            m = SECTION.match(part)
            if part and KEYWORDS.search(part) and re.search(r"\d", part[len(m[0]) if m else 0:]):
                found.append({"page": number, "section": m[1] if m else None, "text": part})
    return found


def number(raw):
    raw = (raw or "").strip().lower()
    if raw in WORD_NUMBERS:
        return WORD_NUMBERS[raw]
    try:
        return float(raw.replace(",", ""))
    except ValueError:
        return None


def per_feet(per):
    """'each additional 12 inches in depth' -> 1.0 ft; 'foot of depth' -> 1.0; None if no length."""
    m = re.search(r"(\d+(?:\.\d+)?)?\s*(inch|inches|in\b|foot|feet|ft\b)", per or "", re.I)
    if not m:
        return None
    amount = float(m[1]) if m[1] else 1.0
    return amount / 12 if m[2].lower().startswith("in") else amount


def unit_of(unit, per):
    words = squash(unit)
    if re.search(r"psf|pounds per square foot", words):
        return "psf/ft" if re.search(r"per (?:foot|ft)", words) or per_feet(per) else "psf"
    if re.search(r"\binch|\bin\b", words):
        return "in"
    if re.search(r"\bfeet|\bfoot|\bft\b", words):
        return "ft"
    return "ratio" if not words else words


def verify(item, paragraph):
    """Problems with one model answer, empty if it passes every rule; plus the normalized value and unit."""
    problems = []
    if item["type"] not in TYPES:
        return ["type not on the list"], None, None
    want = TYPES[item["type"]][0]
    quote = squash(item["quote"])
    if not quote or quote not in squash(paragraph["text"]):
        problems.append("quote not found in the paragraph")
    for field in ("value", "unit", "per"):
        if item.get(field) and squash(item[field]) not in quote:
            problems.append(f"{field} '{item[field]}' not in the quote")
    if want == "text":
        return problems, item["value"].strip(" \"“”'"), "text"
    value, unit = number(item["value"]), unit_of(item.get("unit"), item.get("per"))
    if value is None:
        problems.append(f"value '{item['value']}' is not a number")
    if unit == "psf/ft" and item.get("per") and value is not None:
        feet = per_feet(item["per"])
        value = value / feet if feet else None
    if unit != want:
        problems.append(f"unit {unit} does not suit {item['type']} ({want})")
    return problems, value, unit


def from_report(doc, report, gemini):
    """Facts from one report's foundation paragraphs: one Gemini call, then the rule checks."""
    found = paragraphs(doc, report)
    if not found:
        return [], found
    types = "\n".join(f"- {name}: {meaning}" for name, (_unit, meaning) in TYPES.items())
    listed = "\n\n".join(f"[{n}] (page {p['page']}) {p['text']}" for n, p in enumerate(found, 1))
    answer = gemini.ask(PROMPT.format(types=types, paragraphs=listed), schema=Answer, label=f"facts {report['id']}")
    if answer is None:
        return None, found
    facts = []
    for n, item in enumerate(answer["facts"], 1):
        paragraph = found[item["paragraph"] - 1] if 1 <= item["paragraph"] <= len(found) else {"text": "", "page": None, "section": None}
        problems, value, unit = verify(item, paragraph)
        facts.append({
            "id": f"report {report['id']} #{n}", "type": item["type"], "value": value, "unit": unit,
            "raw": item["value"] + (f" {item['unit']}" if item.get("unit") else "") + (f" per {item['per']}" if item.get("per") else ""),
            "applies_to": item["applies_to"], "conditions": item["conditions"],
            "source": {"doc": f"report {report['id']}", "title": report["title"], "page": paragraph["page"],
                       "section": paragraph["section"], "quote": item["quote"]},
            "read_by": gemini.model, "status": "needs review" if problems else "ok", "problems": problems,
        })
    return facts, found


# Drawing side, by rules. Header words -> fact type; a header split into parts gives one type per part.
TABLE_HEADERS = [
    (r"BASIC ALLOW", ["allowable_bearing"]),
    (r"MIN DEPT", ["min_footing_depth"]),
    (r"MIN WIDTH", ["min_footing_width"]),
    (r"INCREASE PER ADDITIONAL FT", None),   # parts named by the words after FT: DEPTH - WIDTH
    (r"MAXIMUM ALLOW", ["bearing_max"]),
]


def from_bearing_table(table, sheet, page):
    """Facts from a read bearing table (pipeline.tables.read_rows)."""
    facts = []
    for row in table["rows"]:
        for cell in row["cells"]:
            header = " ".join((cell["header"] or "").split()).upper()
            types = next((t for pattern, t in TABLE_HEADERS if re.search(pattern, header)), [])
            if types is None:
                words = header.split(" FT ", 1)[-1].split("-")
                part = int((cell.get("part") or "1 of 1").split()[0])
                kind = words[part - 1].strip() if part <= len(words) else ""
                types = {"DEPTH": ["bearing_increase_depth"], "WIDTH": ["bearing_increase_width"]}.get(kind, [])
            for kind in types:
                facts.append({
                    "id": f"{sheet} table {kind}", "type": kind, "value": cell["value"], "unit": TYPES[kind][0],
                    "raw": cell["raw"], "applies_to": row["label"], "conditions": [],
                    "source": {"doc": sheet, "page": page, "table": table["title"], "header": cell["header"]},
                    "read_by": "rule", "status": "ok", "problems": [],
                })
    return facts


def notes_facts(page_text, sheet, page):
    """Rules on drawing note text: the one-third increase footnote, and which geotechnical reports are cited."""
    text = " ".join(page_text.split())
    facts = []
    m = re.search(r"ONE[ -]THIRD INCREASE OF ALLOWABLE SOIL PRESSURE[^.]*\.", text, re.I)
    if m:
        facts.append({"id": f"{sheet} note short_term_increase", "type": "short_term_increase", "value": 1 / 3,
                      "unit": "ratio", "raw": m[0], "applies_to": "allowable soil pressure", "conditions": [],
                      "source": {"doc": sheet, "page": page, "quote": m[0]}, "read_by": "rule", "status": "ok", "problems": []})
    m = re.search(r"REFER TO GEOTECHNICAL REPORTS? BY:?(.{0,600}?)(?=\s\d+\.\s)", text, re.I)
    if m:
        for date in dict.fromkeys(re.findall(DATE, m[1].title())):  # the same date may be listed twice
            facts.append({"id": f"{sheet} cites {iso(date)}", "type": "cites_report", "value": iso(date), "unit": "date",
                          "raw": date, "applies_to": None, "conditions": [],
                          "source": {"doc": sheet, "page": page, "quote": m[0][:300]}, "read_by": "rule", "status": "ok", "problems": []})
    return facts
