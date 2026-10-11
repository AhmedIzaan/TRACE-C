"""Explicit-text rules; no geometric association or inferred engineering values."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
import re


NUMBER = r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d.,])"
LENGTH = r"(?:(?:inches|inch|in\.?|feet|foot|ft\.?)\b|[\"″])"
DIMENSION = rf"(?:\d+\s*['′]\s*-\s*\d+(?:\.\d+)?|{NUMBER})"
PRESSURE = r"(?:pounds\s+per\s+square\s+foot(?:\s*\(psf\))?|psf|psi|ksi|kpa)\b"
QUALIFIER = r"(?:at least|not less than|minimum(?: of)?|maximum(?: of)?|approximately|approx\.?|about|roughly)"
LAB_CONTEXT = re.compile(
    r"\b(?:laboratory|lab\s+(?:tests?|testing)|direct\s+shear|remou?lded|specimens?)\b", re.I)
FOUNDATION_SUBJECT = r"\b(?:(?:isolated\s+pad|spread|strip|continuous|pad)\s+)?(?:footings?|foundations?)\b"
EMBED_VERB = (r"\s+(?:(?:shall|must|should)\s+bear\s+on\s+[^.;!?]{1,100}?\s+and\s+)?"
              r"(?:(?:shall|must|should)\s+)?(?:extend|be\s+embedded)\s+"
              r"(?:at\s+least\s+|a\s+minimum\s+of\s+)?")
COMPOUND_FOOTING_WIDTH = (
    rf"{FOUNDATION_SUBJECT}{EMBED_VERB}{NUMBER}\s*{LENGTH}\s+"
    r"below\s+adjacent\s+grade(?:\s+of\s+the\s+recommended\s+bearing\s+material)?"
    rf"\s+and\s+be\s+(?:a\s+)?minimum\s+(?:of\s+)?(?P<number>{NUMBER})\s*"
    rf"(?P<unit>{LENGTH})\s+(?:in\s+)?(?:width|wide)\b")


@dataclass(frozen=True)
class Rule:
    kind: str
    pattern: str
    concepts: tuple[str, ...]
    numeric: bool = True


RULES = (
    Rule("bearing_pressure", rf"allowable\s+(?:[\"']?net[\"']?\s+)?bearing\s+(?:capacity|pressure)\s+(?:of\s+|shall\s+be\s+|is\s+|=\s*)?(?P<number>{NUMBER})\s*(?P<unit>{PRESSURE})", ("allowable_bearing_pressure", "foundation_note")),
    Rule("footing_width", rf"minimum\s+footing\s+width\s*(?:is\s+|of\s+|=\s*|:\s*)?(?P<number>{NUMBER})\s*(?P<unit>{LENGTH})", ("footing_width", "footing", "foundation_note")),
    Rule("footing_width", rf"{FOUNDATION_SUBJECT}\s+(?:shall\s+be\s+|must\s+be\s+|should\s+be\s+|are\s+)?(?:a\s+)?minimum\s+(?:of\s+)?(?P<number>{NUMBER})\s*(?P<unit>{LENGTH})\s+(?:in\s+)?(?:width|wide)", ("footing_width", "footing", "foundation_note")),
    Rule("footing_embedment", rf"{FOUNDATION_SUBJECT}{EMBED_VERB}(?P<number>{DIMENSION})\s*(?P<unit>{LENGTH})\s+(?:into|below)", ("footing_embedment", "footing", "foundation_note")),
    Rule("footing_width", COMPOUND_FOOTING_WIDTH, ("footing_width", "footing", "foundation_note")),
    Rule("foundation_elevation", rf"(?:footing|foundation)\s+(?:bottom\s+)?elevation\s*(?:is\s+|=\s*|:\s*)?(?P<number>{NUMBER})\s*(?P<unit>{LENGTH})", ("elevation", "foundation_note", "footing")),
    Rule("compaction", rf"(?P<number>{NUMBER})\s*(?P<unit>%|percent)\s+(?:of\s+(?:the\s+)?)?(?P<basis>maximum\s+(?:dry\s+)?density|relative\s+compaction|relative\s+density)", ("compaction", "foundation_note", "earthwork_fill")),
    Rule("compaction", rf"(?:compacted|compact)\s+to\s+(?:a\s+)?(?P<basis>relative\s+density|relative\s+compaction|maximum\s+(?:dry\s+)?density)\s+of\s+(?P<number>{NUMBER})\s*(?P<unit>%|percent)", ("compaction", "foundation_note", "earthwork_fill")),
    Rule("bearing_pressure", rf"This\s+value\s+may\s+be\s+increased\b[^.;!?]{{1,300}}?to\s+a\s+(?P<label>maximum)\s+value\s+of\s+(?P<number>{NUMBER})\s*(?P<unit>{PRESSURE})", ("allowable_bearing_pressure", "foundation_note")),
    Rule("site_class", r"site\s+class\s*(?:is\s+|=\s*|:\s*)?[\"']?(?P<number>[A-F])[\"']?\b", ("site_class", "seismic_parameter", "foundation_note"), False),
    Rule("seismic_parameter", rf"(?P<label>SDS|SD1|Ss|S1)\s*(?:=|:|is)\s*(?P<number>{NUMBER})\s*(?P<unit>g)\b", ("seismic_parameter", "foundation_note")),
    Rule("concrete_strength", rf"(?:concrete\s+(?:compressive\s+)?strength|f['’]c)\s*(?:shall\s+be\s+|to\s+be\s+|is\s+|=\s*|:\s*|of\s+)?(?P<number>{NUMBER})\s*(?P<unit>psi|ksi|kpa)\b", ("concrete_strength", "foundation_note", "slab")),
    Rule("concrete_strength", rf"\bconcrete\s+(?:shall|must)\s+be\s+[^.;!?]{{0,120}}?compressive\s+strength\s+(?:of\s+)?(?:at\s+least\s+|not\s+less\s+than\s+|minimum\s+of\s+)?(?P<number>{NUMBER})\s*(?P<unit>psi|ksi|kpa)\b", ("concrete_strength", "foundation_note", "slab")),
    Rule("reinforcement_size", r"(?<!\w)(?P<unit>#)\s*(?P<number>\d{1,2})(?![\w.])\s*(?:bars?|rebar|reinforcing)\b", ("reinforcement", "foundation_note", "slab")),
    Rule("reinforcement_size", rf"(?<!\w)(?P<unit>#)\s*(?P<number>\d{{1,2}})(?![\w.])(?=\s*(?:at\s+|@\s*){DIMENSION}\s*{LENGTH}\s*(?:o\.?\s*c\.?|on\s+cent(?:er|re))\b)", ("reinforcement", "foundation_note", "slab")),
    Rule("reinforcement_spacing", rf"(?:bars?|rebar|reinforcing)\s*(?:at\s+|@\s*)?(?P<number>{NUMBER})\s*(?P<unit>{LENGTH})\s*(?:o\.?\s*c\.?|on\s+cent(?:er|re))\b", ("reinforcement", "foundation_note", "slab")),
    Rule("reinforcement_spacing", rf"#\s*\d{{1,2}}\s*(?:at\s+|@\s*)(?P<number>{DIMENSION})\s*(?P<unit>{LENGTH})\s*(?:o\.?\s*c\.?|on\s+cent(?:er|re))\b", ("reinforcement", "foundation_note", "slab")),
    Rule("slab_thickness", rf"slab\s+(?:on\s+grade\s+)?(?:thickness\s*)?(?:shall\s+be\s+|consists\s+of\s+|is\s+|=\s*|:\s*)?(?P<number>{DIMENSION})\s*(?P<unit>{LENGTH})\s*(?:thick|thickness)\b", ("slab", "foundation_note")),
    Rule("sheet_reference", r"\bsheet\s+(?P<number>[A-Z]{1,3}[-.]?\d+(?:\.\d+)?)(?!\w|\.\d)", ("reference",), False),
    Rule("detail_reference", r"\bdetail\s+(?P<number>\d{1,3}(?:/[A-Z]{1,3}[-.]?\d+(?:\.\d+)?)?)(?!\w|\.\d)", ("reference",), False),
    Rule("section_reference", r"\bsection\s+(?P<number>[A-Z]-[A-Z]|\d+(?:\.\d+)*)(?!\w|\.\d)", ("reference",), False),
    Rule("revision_reference", r"\b(?:revision\b(?:\s+|\s*[:#]\s*)|rev\.\s*)(?:no\.\s*)?(?P<number>[A-Z]|\d{1,3})(?!\w|\.\d)", ("reference",), False),
)


def normalize_value(raw: str, unit: str | None, numeric: bool) -> tuple[str, str | None]:
    """Exact decimal conversion only; values are strings, never binary floats."""
    if not numeric:
        return raw.upper(), None
    with localcontext() as context:
        context.prec = max(28, len(raw) + 10)
        architectural = re.fullmatch(r"(\d+)\s*['′]\s*-\s*(\d+(?:\.\d+)?)", raw)
        value = (Decimal(architectural[1]) * 12 + Decimal(architectural[2])
                 if architectural else Decimal(raw.replace(",", "")))
        normalized = unit.lower().rstrip(".")
        if normalized in {"feet", "foot", "ft"}:
            value *= 12
            normalized = "in"
        elif normalized in {"inch", "inches", "in", '"', '″'}:
            normalized = "in"
        elif normalized == "ksi":
            value *= 1000
            normalized = "psi"
        elif normalized.startswith("pounds"):
            normalized = "psf"
        elif normalized == "percent":
            normalized = "%"
        elif normalized == "#":
            normalized = "US_bar_number"
        exact = format(value, "f")
        return exact.rstrip("0").rstrip(".") if "." in exact else exact, normalized


def observations(text: str, concept: str) -> list[dict]:
    found = []
    for rule in RULES:
        if concept not in rule.concepts:
            continue
        for match in re.finditer(rule.pattern, text, re.I):
            raw = match.group("number")
            unit = match.groupdict().get("unit")
            start, end = match.span()
            # Do not reinterpret conditional alternatives, ranges or a partial
            # mixed dimension. Unsupported notation stays in the review queue.
            sentence_start = max(text.rfind(";", 0, start), text.rfind("\n", 0, start)) + 1
            if rule.kind in {"footing_width", "footing_embedment", "compaction", "concrete_strength", "slab_thickness", "reinforcement_size", "reinforcement_spacing", "bearing_pressure"}:
                # Sentence/list boundaries must not carry an earlier condition
                # into an independent footing recommendation (e.g. item b.).
                boundaries = list(re.finditer(r"[.!?;]\s+(?=[A-Za-z])", text[:start]))
                if boundaries:
                    sentence_start = max(sentence_start, boundaries[-1].end())
            prefix = text[sentence_start:start]
            tail = text[end:end + 35]
            if rule.kind == 'bearing_pressure' and match.groupdict().get('label'):
                prior = list(re.finditer(RULES[0].pattern, text[:start], re.I))
                if not prior or re.search(r'\b\d+\.\d+\.\d+\b', text[prior[-1].end():start]):
                    continue
                if not any(o['kind'] == 'bearing_pressure' and o['end'] == prior[-1].end()
                           and o['reason'] is None for o in found):
                    continue  # A conditional/example/negated base cannot authorize its cap.
                between = text[prior[-1].end():start]
                if len(between) > 500 or len(re.findall(r'[.!?](?:\s+(?=[A-Za-z])|\s*$)', between)) != 1:
                    continue  # "This value" binds only to the immediately preceding design sentence.
            # Qualifiers are part of the cited span, never borrowed from an
            # unrelated sentence or from 'maximum dry density' (the test basis).
            qualifier = re.search(r"\b(?:minimum|maximum|shall|must|allowable|to be|at least)\b", text[start:match.start("number")], re.I)
            adjacent = re.search(rf"\b(?:{QUALIFIER}\s+)+$", text[:start], re.I)
            if adjacent:
                start = adjacent.start()
                qualifier = adjacent
                # A supported lower-bound qualifier is not a negated statement.
                offset = max(0, adjacent.start() - sentence_start)
                prefix = prefix[:offset] + " " * len(prefix[offset:])
            reason = None
            architectural = re.fullmatch(r"\d+\s*['′]\s*-\s*(\d+(?:\.\d+)?)", raw)
            if architectural and (unit not in {'"', '″'} or Decimal(architectural[1]) >= 12):
                reason = "INVALID_ARCHITECTURAL_DIMENSION"
            if re.search(r"\b(?:if|when|where|unless|except|alternatively|additional|increase|provided)\b", prefix, re.I):
                reason = "CONDITIONAL_CONTEXT"
            if re.search(r"\b(?:greater than|less than|not|no|example|assume|assumed|previous|existing)\b", prefix[-65:], re.I) or re.search(r"\b(?:shall not|must not|not permitted|prohibited)\b", tail, re.I):
                reason = "COMPARATIVE_NEGATED_OR_NON_DESIGN_CONTEXT"
            if re.match(r"\s*(?:to\s+\d|[-–]\s*\d|or\s+\d|(?:x|by)\s*\d|\d+\s*(?:inches|inch|in\b))", tail, re.I):
                reason = "RANGE_OR_ALTERNATIVE_OR_MIXED_DIMENSION"
            if rule.kind == "site_class" and re.search(r"\b(?:if|when)\b", prefix, re.I):
                reason = "CONDITIONAL_SITE_CLASS"
            if rule.kind == "compaction" and LAB_CONTEXT.search(text):
                # A remolded specimen's density is not a construction criterion.
                # Keep the raw reading and qualifier in review; mixed lab/design
                # blocks also abstain rather than assuming which context governs.
                reason = "NON_DESIGN_LABORATORY_CONTEXT"
            if rule.kind.endswith("_reference"):
                reason = None
                qualifier = None
            value, canonical_unit = normalize_value(raw, unit, rule.numeric)
            parameter = match.groupdict().get('label') or match.groupdict().get('basis') or ''
            parameter = '_'.join(parameter.upper().split()) or None
            found.append({"kind": rule.kind, "parameter": parameter,
                          "value": value, "unit": canonical_unit, "raw_value": raw, "raw_unit": unit,
                          "qualifier": qualifier.group().strip().lower() if qualifier else None,
                          "start": start, "end": end, "quote": text[start:end], "reason": reason})
    if concept in {"slab", "foundation_note"}:
        noun = r"slabs?" if concept == "slab" else r"(?:footings?|foundations?)"
        subject = rf"\b{noun}\b(?:\s+(?:on\s+grade|excavations?|reinforcement|construction|design|supports?|installation|placement|work))*"
        for match in re.finditer(rf"{subject}\s+(?:shall|must)\b[^.!?;]*", text, re.I):
            # Quote only the relevant normative clause, not a whole block with
            # a slab mention in one sentence and an unrelated 'shall' elsewhere.
            found.append({"kind": "slab_note" if concept == "slab" else "foundation_note", "parameter": None,
                          "value": match.group(), "unit": None, "raw_value": match.group(), "raw_unit": None,
                          "qualifier": None, "start": match.start(), "end": match.end(), "quote": match.group(), "reason": None})
    return found
