"""Literal bearing context observations, not an applicability/compliance decision."""
from __future__ import annotations

import re

from .grounding import cite, passage, safety_reason


DATE = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b", re.I)
FOUNDATION = re.compile(
    r"\b(?:continuous\s+and\s+perimeter\s+footings|isolated\s+pad(?:\s*\(column\))?\s+foundations|"
    r"continuous\s+foundations|perimeter\s+footings|pad\s+footings|spread\s+footings|strip\s+footings)\b", re.I)


def bearing_context(claim: dict, tokens: dict[str, dict]) -> dict:
    """Retain directly cited clauses and same-page header dates without inheritance.

    Never borrow a foundation label, condition or governing date from a different
    report/page/section. Even complete literal context cannot establish governing
    revision or applicability to the structural design.
    """
    source = [tokens[i] for i in claim["source_token_ids"]]
    text, spans = passage(source)
    result = {"schema_version": 1, "status": "UNRESOLVED",
              "scope": "CITED_PASSAGE_AND_SAME_PAGE_HEADER_OBSERVATIONS",
              "section_labels": [], "page_header_dates": [], "foundation_types": [],
              "design_clauses": [], "adjustment_clauses": [],
              "unresolved_reasons": ["GOVERNING_REPORT_AND_DESIGN_APPLICABILITY_NOT_VERIFIED"]}

    def entry(start, end):
        return {"text": text[start:end], "page_number": claim["page_number"],
                "citations": cite(text, spans, start, end)}

    if safety_reason(source) is not None:
        result["unresolved_reasons"].append("UNSAFE_CONTEXT_READING")
        return result
    start, end = claim["start"], claim["end"]
    # Section labels must occur in the actual source passage before this value.
    labels = list(re.finditer(
        r"^\s*(?P<label>(?:Section\s+)?\d+(?:\.\d+)+(?=\s+(?:An\s+)?allowable\b)|[a-z]\.\s+Design Values:)\s*",
        text[:end], re.I))
    if labels:
        label = labels[-1]
        result["section_labels"].append(entry(*label.span("label")))
    else:
        result["unresolved_reasons"].append("REPORT_SECTION_NOT_EXPLICIT_IN_CITED_PASSAGE")
    # Stop at a new numbered subsection; the next section's passive pressure
    # cannot become a condition on this bearing value.
    next_section = re.search(r"\s\d+(?:\.\d+)+\s+(?=[A-Za-z])", text[end:])
    stop = end + next_section.start() if next_section else len(text)
    excerpt = text[start:stop]
    # Decimal values and e.g. abbreviations may contain periods: preserve complete
    # clauses using sentence terminators followed by a capital word, not decimals.
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z])", excerpt)] + [len(excerpt)]
    clauses = [(start + a, start + b) for a, b in zip(cuts, cuts[1:]) if excerpt[a:b].strip()]
    if clauses:
        a, b = clauses[0]
        result["design_clauses"].append(entry(a, b))
        for match in FOUNDATION.finditer(text[a:b]):
            result["foundation_types"].append(entry(a + match.start(), a + match.end()))
        for a, b in clauses[1:]:
            if re.match(r"(?:This value\b|Additionally\b|An increase\b)", text[a:b], re.I):
                result["adjustment_clauses"].append(entry(a, b))
            else:
                # Preserve no claim that an unrelated following sentence applies.
                break
    if not result["foundation_types"]:
        result["unresolved_reasons"].append("FOUNDATION_TYPE_NOT_EXPLICIT_IN_DESIGN_CLAUSE")
    if result["adjustment_clauses"]:
        result["unresolved_reasons"].append("ADJUSTMENTS_RETAINED_AS_TEXT_NOT_APPLIED")
    if not re.search(r"[.!?]\s*$", text[start:stop]):
        result["unresolved_reasons"].append("SOURCE_PASSAGE_MAY_BE_TRUNCATED")
    # Report dates are retained as header observations only. Repeated references
    # to dates in the body or a neighboring internal report are not governing dates.
    for token in sorted(tokens.values(), key=lambda t: t["token_id"]):
        if any(token.get(k) != claim[k] for k in ("project_id", "role", "document_id", "document_sha256", "source_path", "page_number")):
            continue
        if token.get("source") != "NATIVE_PDF_TEXT" or safety_reason([token]) is not None:
            continue
        if max(p[1] for p in token["polygon_pdf"]) > 110:
            continue
        header, header_spans = passage([token])
        if not re.search(r"\b(?:Project No\.|File No\.|Geotechnical Evaluation\b|Report Date\b)", header, re.I):
            continue
        for match in DATE.finditer(header):
            result["page_header_dates"].append({"text": match.group(), "page_number": claim["page_number"],
                                                "citations": cite(header, header_spans, *match.span())})
    dates = {d["text"].lower() for d in result["page_header_dates"]}
    if not dates:
        result["unresolved_reasons"].append("REPORT_DATE_NOT_OBSERVED_IN_SAFE_SAME_PAGE_HEADER")
    elif len(dates) > 1:
        result["unresolved_reasons"].append("MULTIPLE_HEADER_DATES_NO_GOVERNING_DATE_SELECTED")
    return result
