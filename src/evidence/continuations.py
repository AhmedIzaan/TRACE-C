"""Narrow, source-cited native-text continuations; never general paragraph joins."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import re

from .rules import COMPOUND_FOOTING_WIDTH


def supported_continuation(tokens: list[dict]) -> bool:
    """Allow only a verified two-block compound footing sentence on one page.

    Geometry only excludes incompatible layouts; the complete explicit grammar
    supplies the association. OCR tokens, tables and cross-page joins are excluded.
    """
    if len(tokens) != 2:
        return False
    left, right = tokens
    identity = ("project_id", "role", "document_id", "document_name",
                "document_sha256", "source_path", "page_number", "coordinate_frame")
    if left.get("role") != "geotechnical" or any(left.get(k) != right.get(k) for k in identity):
        return False
    if any(t.get("source") != "NATIVE_PDF_TEXT" or t.get("hypothesis_role") != "PRIMARY"
           or t.get("review_action") != "NATIVE_NOT_SCORED"
           or t.get("semantic_page_status") == "FAILED"
           or any(t.get(k) is not None for k in ("table_id", "table_row_index", "table_column_index", "region_id"))
           for t in tokens):
        return False
    try:
        boxes = [(min(p[0] for p in t["polygon_pdf"]), min(p[1] for p in t["polygon_pdf"]),
                  max(p[0] for p in t["polygon_pdf"]), max(p[1] for p in t["polygon_pdf"])) for t in tokens]
        a, b = boxes
        if not (0 <= b[1] - a[3] <= 6 and abs(a[2] - b[2]) <= 4 and abs(a[0] - b[0]) <= 40):
            return False
        if min(a[2], b[2]) - max(a[0], b[0]) < .8 * max(a[2] - a[0], b[2] - b[0]):
            return False
        first, second = (" ".join(t["text"].split()) for t in tokens)
        boundary = len(first)
        # Only the unfinished sentence may cross the boundary. A new bullet,
        # paragraph or table column cannot satisfy this anchored grammar.
        return any(m.start() < boundary < m.end()
                   for m in re.finditer(COMPOUND_FOOTING_WIDTH, first + " " + second, re.I))
    except (KeyError, TypeError, ValueError):
        return False


def continuation_candidates(token_map: dict[str, dict]) -> list[dict]:
    pages = defaultdict(list)
    for token in token_map.values():
        if token.get("hypothesis_role") == "PRIMARY":
            pages[(token["document_id"], token["page_number"])].append(token)
    candidates = []
    for tokens in pages.values():
        tokens.sort(key=lambda t: (min(p[1] for p in t["polygon_pdf"]),
                                   min(p[0] for p in t["polygon_pdf"]), t["token_id"]))
        for left, right in zip(tokens, tokens[1:]):
            if not supported_continuation([left, right]):
                continue
            ids = [left["token_id"], right["token_id"]]
            key = hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:20]
            candidates.append({**left, "candidate_id": "continuation-" + key,
                               "evidence_type": "footing_width", "source_token_ids": ids,
                               "source_text": " ".join(" ".join(t["text"].split()) for t in (left, right)),
                               "sheet": left.get("semantic_sheet")})
    return candidates
