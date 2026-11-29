"""Step 5: typed facts (bearing pressure, footing size, seismic values, f'c, code edition...) from drawing
notes, drawing tables and report pages, each tied to the exact text that states it.

Gemini reads the text (never images here) and copies each fact as printed: value, unit, "per" (for rates),
condition and the shortest quote. Rules only check: the quote must be in our text, the value must be in
the quote, the topic must be on the list (pipeline/data/fact_topics.yaml) and the unit must suit the topic.
Numbers are parsed and converted to the topic's unit here, in code. Then compare() puts drawing values
next to each report's values.
"""
import re
from pathlib import Path

import yaml
from pydantic import BaseModel

DATA = yaml.safe_load((Path(__file__).parent / "data" / "fact_topics.yaml").read_text(encoding="utf-8"))
TOPICS = DATA["topics"]
UNITS = sorted(DATA["units"].items(), key=lambda kv: -len(kv[0]))
WORDS = DATA["words"]
ALIASES = sorted(((k.lower(), v.lower()) for k, v in (DATA.get("aliases") or {}).items()), key=lambda kv: -len(kv[0]))
REPORT_PARTS = DATA.get("report_parts", ["front", "body"])
BUDGET = 16000      # characters of text per call
PERCENT_SUFFIX = r"\s*(?:%|percent\b|per\s+cent\b)"
QUOTED_PERCENT = re.compile(r"(?<![\d.,])([-+]?(?:\d[\d,]*(?:\.\d+)?|\.\d+))" + PERCENT_SUFFIX, re.IGNORECASE)
TOLERANCE = 0.005   # numbers within 0.5% are the same


class Fact(BaseModel):
    unit_id: str               # the [id] of the text the fact is in
    topic: str
    value: str                 # exactly as printed: "3,000", "one-third", "1'-0\"", "B", "ASTM A615 GRADE 60"
    unit: str | None           # as printed: "psf", "pounds per square foot", "g"; null if none printed
    per: str | None            # rates only, as printed: "12 inches in depth", "foot of depth"
    condition: str | None      # what it applies to, if stated: "continuous footings", "engineered fill"
    quote: str                 # the shortest exact text that states it, copied from the unit


class FactsRead(BaseModel):
    facts: list[Fact]


PROMPT = """Below are pieces of text from a construction project (drawing notes, drawing tables, pages of
geotechnical reports). Each piece starts with its id in square brackets.

Find every statement of a value for these topics:
{topics}

For each one return: unit_id = the id of the piece; topic; value exactly as printed (do not convert,
do not round: "3,000", "one-third", "1'-0\\"", "B"); unit exactly as printed or null; per = for a rate,
the length it is per, as printed ("12 inches in depth", "foot of depth"), else null; condition = what the
value applies to if the text says (e.g. "continuous footings", "pad footings", "footings on engineered
fill", "foundation concrete"), else null; quote = the shortest exact run of text from that piece that
states the value (copy it character for character; for a table, a cell with its row and column words).

A value in a table: use the column header for the topic and unit. Give one fact per value (a note that
lists Ss, S1, Fa, Fv gives four facts). A value that is only an example, a test result of one sample, or a
code minimum quoted for comparison is not a design value: leave it out. Do not invent anything."""


def _topics():
    return "\n".join(f"- {k} ({v['unit']}): {v['what']}" for k, v in TOPICS.items())


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


# ---- units of text ---------------------------------------------------------------------------------

def drawing_units(statements, tables):
    """statements: [{id, page, heading, number, text, box}] (notes); tables: [{id, page, title, header, rows,
    footnotes, box}]. One unit per note and per table."""
    units = []
    for s in statements:
        head = " ".join(x for x in (s.get("heading"), s.get("number")) if x)
        units.append({"id": f"n{len(units)}", "kind": "note", "page": s["page"], "ref": s["id"], "box": s["box"],
                      "label": head, "text": s["text"]})
    for t in tables:
        rows = [" | ".join(r) for r in t["header"]] + [" | ".join(r) for r in t["rows"]] + list(t.get("footnotes") or [])
        units.append({"id": f"t{len(units)}", "kind": "table", "page": t["page"], "ref": t["id"], "box": t["box"],
                      "label": t.get("title") or "", "text": "\n".join(x for x in [t.get("title") or ""] + rows if x)})
    return units


def report_units(pages, parts, tag):
    """One unit per page of the report's front and body parts (all pages when the parts are unknown).
    pages: [{number, blocks:[{source, lines}]}]."""
    keep = [p for p in parts if p["kind"] in REPORT_PARTS]
    units = []
    for p in pages:
        if keep and not any(k["first_page"] <= p["number"] <= k["last_page"] for k in keep):
            continue
        lines = [l for b in p["blocks"] if b["source"] in ("pdf", "ocr") for l in b["lines"] if l["text"].strip()]
        if any(b["source"] == "pdf" for b in p["blocks"]):
            lines = [l for b in p["blocks"] if b["source"] == "pdf" for l in b["lines"] if l["text"].strip()]
        if lines:
            units.append({"id": f"{tag}p{p['number']}", "kind": "page", "page": p["number"], "ref": p["id"],
                          "box": None, "label": "", "lines": lines, "text": "\n".join(l["text"] for l in lines)})
    return units


def batches(units, budget=BUDGET):
    out, cur, size = [], [], 0
    for u in units:
        n = len(u["text"]) + len(u["label"]) + 20
        if cur and size + n > budget:
            out.append(cur); cur, size = [], 0
        cur.append(u); size += n
    return out + ([cur] if cur else [])


def _render(batch):
    return "\n\n".join(f"[{u['id']}]{' ' + u['label'] if u['label'] else ''}\n{u['text']}" for u in batch)


def read(gemini, batch, tag=""):
    """Ask once for one batch. Returns the raw facts (or None when the call failed)."""
    ans = gemini.ask(PROMPT.format(topics=_topics()), [_render(batch)], schema=FactsRead, label=f"facts {tag}")
    return ans and ans["facts"]


# ---- checks ----------------------------------------------------------------------------------------

def number(text):
    """A printed number: "3,000", "0.44", "1/3", "one-third", "1'-0\"" (in inches). None if not a number."""
    t = str(text or "").strip().lower()
    for w, v in WORDS.items():
        if t == w:
            return v
    m = re.fullmatch(r"(\d+)\s*'\s*-?\s*(\d+(?:\.\d+)?)?\s*\"?", t)
    if m:
        return int(m[1]) * 12 + float(m[2] or 0)
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", t)
    if m and int(m[2]):
        return int(m[1]) / int(m[2])
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    m = re.fullmatch(r"[-+]?\d*\.?\d+", t.rstrip("g%").strip())
    return float(m[0]) if m else None


def _unit(text):
    t = str(text or "").lower().strip()
    for word, (canon, factor) in UNITS:
        if t == word:
            return canon, factor
    for word, (canon, factor) in UNITS:   # "psf (pounds per square foot)"
        if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", t):
            return canon, factor
    return None, None


def _length_in(per):
    """Inches in a printed "per" length: "12 inches in depth" -> 12, "foot of depth" -> 12, "ft" -> 12."""
    before = None   # the number printed just before the length word, if any
    for tok in re.findall(r"\d+(?:\.\d+)?|[a-z]+|['\"]", str(per or "").lower()):
        if tok[0].isdigit():
            before = float(tok); continue
        canon, factor = _unit(tok)
        if canon == "in":
            return (before or 1.0) * factor
        before = None
    return None


def convert(topic, value, unit, per, quote=""):
    """(number in the topic's unit, problem or None)."""
    want = TOPICS[topic]["unit"]
    if want == "text":
        return None, None
    if want == "ratio":
        plain = re.sub(PERCENT_SUFFIX + r"\s*$", "", str(value or ""), flags=re.IGNORECASE)
        n = number(plain)
        if n is None:
            return None, "value is not a number"
        explicit_percent = plain != str(value or "") or re.fullmatch(PERCENT_SUFFIX, str(unit or "").strip(), re.IGNORECASE)
        quoted_percent = any(number(match.group(1)) == n for match in QUOTED_PERCENT.finditer(quote or ""))
        return (n / 100 if explicit_percent or quoted_percent else n), None
    n = number(value)
    if n is None:
        return None, "value is not a number"
    u = " ".join(str(unit or "").lower().split())
    canon, factor = _unit(u)
    if want.endswith("/ft") and canon != want:
        rate = None
        if canon != want.split("/")[0]:        # "psf per foot", "psf/ft" not on the list
            base, rate = u.split(" per ", 1) if " per " in u else u.split("/", 1) if "/" in u else (u, None)
            canon, factor = _unit(base)
        if canon != want.split("/")[0]:
            return None, f"unit {unit!r} does not suit {want}"
        # the length as given, else the words after "per" in the quote ("INCREASE PER ADDITIONAL FT DEPTH")
        after = re.search(r"\bper\b(.{0,30})", " ".join(str(quote).split()), re.I)
        length = _length_in(per or rate) or (_length_in(after[1]) if after else None)
        if not length:
            return None, f"no length for the rate (per {per!r})"
        return n * factor / (length / 12), None
    if not u:
        return n, None
    if want == "in" and "'" in str(value):
        return n, None
    if canon != want:
        return None, f"unit {unit!r} does not suit {want}"
    return n * factor, None


def locate(quote, lines):
    """The box around our lines that hold the quote (normalised), or None."""
    q = norm(quote)
    if not q:
        return None
    text, owner = "", []
    for i, l in enumerate(lines):
        t = norm(l["text"])
        text += t
        owner += [i] * len(t)
    at = text.find(q)
    if at < 0:
        return None
    hit = [lines[i]["box"] for i in sorted(set(owner[at:at + len(q)]))]
    return [min(b[0] for b in hit), min(b[1] for b in hit), max(b[2] for b in hit), max(b[3] for b in hit)]


def check(raw, units):
    """One fact from Gemini -> a stored fact with its checks. Bad facts are kept but marked not ok."""
    by_id = {u["id"]: u for u in units}
    u = by_id.get(raw["unit_id"])
    checks = {}
    if raw["topic"] not in TOPICS:
        checks["topic"] = f"topic {raw['topic']!r} is not on the list"
    if not u:
        checks["unit_id"] = f"no text {raw['unit_id']!r}"
        return {**raw, "ok": False, "checks": checks, "unit": None}
    q, t = norm(raw["quote"]), norm(u["label"] + " " + u["text"])
    if not q or q not in t:
        checks["quote"] = "quote is not in our text"
    if norm(raw["value"]) not in q:
        checks["value"] = "value is not in the quote"
    num, problem = (None, None) if "topic" in checks else convert(raw["topic"], raw["value"], raw["unit"], raw["per"], raw["quote"])
    if problem:
        checks["unit"] = problem
    box = locate(raw["quote"], u["lines"]) if u["kind"] == "page" else None
    return {"topic": raw["topic"], "page": u["page"], "kind": u["kind"], "ref": u["ref"],
            "box": box or u["box"], "value_text": raw["value"], "value_num": num,
            "unit": None if "topic" in checks else TOPICS[raw["topic"]]["unit"],
            "printed": {"value": raw["value"], "unit": raw["unit"], "per": raw["per"]},
            "condition": raw["condition"], "quote": raw["quote"], "ok": not checks, "checks": checks}


def dedupe(facts):
    """The same value of the same topic on the same page from one kind of text is kept once (a table
    inside a note is read twice)."""
    seen, out = set(), []
    for f in sorted(facts, key=lambda f: (not f["ok"], f["kind"] != "table")):
        key = (f["doc"], f["page"], f["topic"], f["value_num"] if f["value_num"] is not None else norm(f["value_text"]),
               norm(f["condition"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


# ---- drawings vs reports -----------------------------------------------------------------------------

def text_key(s):
    """A text value for comparing: lower case, names folded by the aliases in fact_topics.yaml."""
    t = " ".join(str(s or "").lower().split())
    for long, short in ALIASES:
        t = t.replace(long, short)
    return norm(t)


def same(a, b):
    if a["value_num"] is not None and b["value_num"] is not None:
        return abs(a["value_num"] - b["value_num"]) <= TOLERANCE * max(abs(a["value_num"]), abs(b["value_num"]), 1e-9)
    return text_key(a["value_text"]) == text_key(b["value_text"])


def compare(facts, docs):
    """facts: checked facts with doc (document id); docs: {id: {kind, date, title}}. For each topic on the
    drawings: each report's values and whether one equals a drawing value. Rules only, no model."""
    ok = [f for f in facts if f["ok"]]
    drawn = [f for f in ok if docs[f["doc"]]["kind"] == "drawing_set"]
    reports = sorted((d for d in docs if docs[d]["kind"] != "drawing_set"), key=lambda d: docs[d]["date"] or "")
    out = []
    for topic in TOPICS:
        if TOPICS[topic].get("compare") is False:   # e.g. defers_to: names a document, not a value to compare
            continue
        dv = [f for f in drawn if f["topic"] == topic]
        per_report = []
        for r in reports:
            rv = [f for f in ok if f["doc"] == r and f["topic"] == topic]
            if rv:
                per_report.append({"document": r, "date": docs[r]["date"], "facts": rv,
                                   "same": any(same(a, b) for a in dv for b in rv) if dv else None})
        if not dv and not per_report:
            continue
        if not dv:
            status = "report_only"
        elif not per_report:
            status = "drawing_only"
        elif all(p["same"] for p in per_report):
            status = "match"
        elif per_report[-1]["same"]:
            status = "matches_latest"
        elif any(p["same"] for p in per_report):
            status = "matches_older"
        else:
            status = "differs"
        out.append({"topic": topic, "status": status, "drawing": dv, "reports": per_report})
    return out


def topic_label(topic):
    """A topic's name for a sentence: the `label` in fact_topics.yaml, else the key made readable."""
    label = (TOPICS.get(topic) or {}).get("label")
    if label:
        return label
    words = str(topic).replace("_", " ")
    return words[:1].upper() + words[1:]
