"""Independent literal citation checks on Module 8 token observations."""
from __future__ import annotations

import json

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
                              "table_row_span", "table_column_span")},
                           **{k: token[k] for k in ('reading_warnings', 'stitching_source_token_ids')
                              if token.get(k)}})
    if not result:
        raise ValueError("No source tokens cited")
    return result


def safety_reason(tokens: list[dict]) -> str | None:
    for token in tokens:
        if token.get('reading_warnings'):
            return 'UNRESOLVED_TILE_SEAM'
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
        # blocks are individual tokens; only the narrow explicit native footing
        # continuation below may cross a block boundary.
        line_keys = {(t.get("line_id"), t.get("region_id"), t.get("table_id"),
                      t.get("table_row_index"), t.get("table_column_index")) for t in tokens}
        if len(line_keys) != 1 or (tokens[0].get("line_id") is None and tokens[0].get("table_id") is None):
            from .continuations import supported_continuation
            if supported_continuation(tokens):
                return None
            return "UNSUPPORTED_CROSS_TOKEN_ASSOCIATION"
    return None


def verify_claim(claim: dict, text: str, tokens: dict[str, dict]) -> bool:
    """Reject absent/invented values, units, substrings and altered citations.

    Re-run the exact semantic rule on the cited passage independently of the
    caller's normalized value. Grounded does not mean professionally verified.
    """
    from .rules import observations
    try:
        if claim.get('extraction_method') == 'structured_table_cells_v1':
            from .tables import verify_table_claim
            return text == claim.get('source_context') and verify_table_claim(claim, tokens)
        ids = claim["source_token_ids"]
        if not ids or len(ids) != len(set(ids)):
            return False
        source_tokens = [tokens[i] for i in ids]
        from .completeness import requirement_audit
        audit = requirement_audit(claim, tokens)
        if audit['reason_codes'] or claim.get('requirement_audit', audit) != audit:
            return False
        source_text, spans = passage(source_tokens)
        if text != source_text or claim["source_context"] != source_text:
            return False
        identity_fields = ("project_id", "role", "document_id", "document_name",
                           "document_sha256", "source_path", "page_number", "coordinate_frame")
        if any(any(claim[k] != token[k] for k in identity_fields) for token in source_tokens):
            return False
        from .continuations import continuation_candidates, supported_continuation
        if supported_continuation(source_tokens) and not any(
                c["source_token_ids"] == ids for c in continuation_candidates(tokens)):
            return False
        start, end = claim["start"], claim["end"]
        if type(start) is not int or type(end) is not int:
            return False
        cited = claim["citations"]
        # Reconstruct the exact cited span from authoritative source observations.
        # This binds every copied metadata field, token order and identity, and
        # optional null fields, rather than trusting self-consistent output hashes.
        expected = cite(source_text, spans, start, end)
        # JSON distinguishes booleans from numbers (Python equality does not).
        if json.dumps(cited, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
            return False
        if any(type(c[k]) is not int for c in cited
               for k in ("normalized_character_start", "normalized_character_end")):
            return False
        cited_tokens = [tokens[c["token_id"]] for c in cited]
        if safety_reason(cited_tokens) is not None:
            return False
        if " ".join(c["text"] for c in cited) != claim["quote"] or text[start:end] != claim["quote"]:
            return False
        proposed = observations(text, claim["source_concept"])
        if 'requirement_context' in claim:
            from .context import requirement_context
            if json.dumps(claim['requirement_context'], sort_keys=True) != json.dumps(requirement_context(claim, tokens), sort_keys=True):
                return False
        if claim["kind"] == "bearing_pressure":
            from .applicability import bearing_context
            if json.dumps(claim.get("applicability_context"), sort_keys=True, allow_nan=False) != json.dumps(bearing_context(claim, tokens), sort_keys=True, allow_nan=False):
                return False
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
