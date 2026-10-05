"""Independent literal citation checks on Module 8 token observations."""
from __future__ import annotations

def passage(tokens: list[dict]) -> tuple[str, list[tuple[int, int, dict]]]:
    parts, spans, offset = [], [], 0
    for token in tokens:
        text = " ".join(token["text"].split())
        parts.append(text)
        spans.append((offset, offset + len(text), token))
        offset += len(text) + 1
    return " ".join(parts), spans


def cite(text: str, spans: list[tuple[int, int, dict]], start: int, end: int) -> list[dict]:
    if not (0 <= start < end <= len(text)):
        raise ValueError("Invalid source character span")
    result = []
    for left, right, token in spans:
        if left < end and right > start:
            a, b = max(start, left) - left, min(end, right) - left
            result.append({"token_id": token["token_id"], "normalized_character_start": a,
                           "normalized_character_end": b, "text": text[left + a:left + b],
                           "polygon_pdf": token["polygon_pdf"], "confidence": token["confidence"],
                           "engine": token["engine"], "review_action": token["review_action"],
                           **{k: token.get(k) for k in ("source", "engine_version", "model_name", "model_version",
                              "region_id", "line_id", "tile_id", "table_id", "table_row_index", "table_column_index",
                              "table_row_span", "table_column_span")}})
    if not result:
        raise ValueError("No source tokens cited")
    return result


def safety_reason(tokens: list[dict]) -> str | None:
    for token in tokens:
        if token.get("semantic_page_status") == "FAILED":
            return "FAILED_SOURCE_PAGE"
        if token.get("hypothesis_role") != "PRIMARY":
            return "NON_PRIMARY_HYPOTHESIS"
        if token.get("review_action") not in {"NATIVE_NOT_SCORED", "KEEP_PRIMARY"}:
            return "UNRESOLVED_OCR_READING"
        if token.get("source") == "NATIVE_PDF_TEXT" and token.get("review_action") != "NATIVE_NOT_SCORED":
            return "UNSAFE_NATIVE_OBSERVATION"
        if token.get("source") != "NATIVE_PDF_TEXT" and token.get("review_action") != "KEEP_PRIMARY":
            return "OCR_NOT_INDEPENDENTLY_CHECKED"
    if len(tokens) > 1:
        # Never borrow an adjacent row/column/line's label or units. Native text
        # blocks are individual tokens, so inter-block inference is disallowed.
        line_keys = {(t.get("line_id"), t.get("region_id"), t.get("table_id"),
                      t.get("table_row_index"), t.get("table_column_index")) for t in tokens}
        if len(line_keys) != 1 or (tokens[0].get("line_id") is None and tokens[0].get("table_id") is None):
            return "UNSUPPORTED_CROSS_TOKEN_ASSOCIATION"
    return None


def verify_claim(claim: dict, text: str, tokens: dict[str, dict]) -> bool:
    """Reject absent/invented values, units, substrings and altered citations.

    Re-run the exact semantic rule on the cited passage independently of the
    caller's normalized value. Grounded does not mean professionally verified.
    """
    from .rules import observations
    try:
        cited = claim["citations"]
        pieces = []
        cited_tokens = []
        for c in cited:
            token = tokens[c["token_id"]]
            normalized = " ".join(token["text"].split())
            a, b = c["normalized_character_start"], c["normalized_character_end"]
            if not (0 <= a < b <= len(normalized)) or normalized[a:b] != c["text"]:
                return False
            if any(c[k] != token[k] for k in ("polygon_pdf", "confidence", "engine", "review_action")):
                return False
            pieces.append(c["text"])
            cited_tokens.append(token)
        if safety_reason(cited_tokens) is not None:
            return False
        if " ".join(pieces) != claim["quote"] or claim["quote"] not in text:
            return False
        proposed = observations(text, claim["source_concept"])
        alternatives = {(o["value"], o["unit"]) for o in proposed
                        if (o["kind"], o["parameter"]) == (claim["kind"], claim["parameter"])}
        if len(alternatives) > 1 and not claim["kind"].endswith(("_note", "_reference")):
            return False
        for observed in proposed:
            if all(claim.get(k) == observed.get(k) for k in
                   ("kind", "parameter", "raw_value", "raw_unit", "value", "unit", "qualifier", "quote", "start", "end")) and not observed["reason"]:
                return True
    except (KeyError, TypeError, ValueError):
        return False
    return False
