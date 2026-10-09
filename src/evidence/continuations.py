"""Narrow, source-cited native-text continuations; never general paragraph joins."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import re

from .rules import COMPOUND_FOOTING_WIDTH


def supported_continuation(tokens: list[dict]) -> bool:
    """Allow explicit native footing or independently checked OCR continuations.

    Geometry only excludes incompatible layouts; the complete explicit grammar
    supplies the association. Tables and cross-page joins are excluded.
    """
    if supported_ocr_continuation(tokens):
        return True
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


def supported_ocr_continuation(tokens):
    """At most six independently checked wrapped prose lines, never tables."""
    if not 2 <= len(tokens) <= 6:
        return False
    identity = ('project_id', 'role', 'document_id', 'document_name', 'document_sha256',
                'source_path', 'page_number', 'coordinate_frame', 'engine', 'region_id')
    first = tokens[0]
    if not first.get('region_id') or any(any(t.get(k) != first.get(k) for k in identity) for t in tokens):
        return False
    if any(t.get('source') != 'OCR' or t.get('hypothesis_role') != 'PRIMARY'
           or t.get('review_action') != 'KEEP_PRIMARY' or t.get('reading_warnings')
           or t.get('semantic_page_status') == 'FAILED' or t.get('table_id')
           or t.get('region_type') not in {'GENERAL_NOTES', 'OTHER_TEXT'} for t in tokens):
        return False
    try:
        for left, right in zip(tokens, tokens[1:]):
            a, b = left['bbox_pdf'], right['bbox_pdf']
            height = max(a[3] - a[1], b[3] - b[1])
            if not (-.1 * height <= b[1] - a[3] <= .6 * height
                    and abs(a[0] - b[0]) <= 2 * height
                    and min(a[2], b[2]) - max(a[0], b[0]) >= .8 * min(a[2]-a[0], b[2]-b[0])):
                return False
            if re.search(r'[.!?;]\s*$', left['text']) or re.match(r'\s*(?:\d+[.)]|[A-Za-z][.)]|[-•])\s', right['text']):
                return False
        text = ' '.join(' '.join(t['text'].split()) for t in tokens)
        boundary = len(' '.join(first['text'].split()))
        from .rules import observations
        for concept in ('footing', 'foundation_note', 'slab', 'concrete_strength', 'reinforcement', 'compaction'):
            for observed in observations(text, concept):
                if observed['unit'] and observed['reason'] is None:
                    if observed['start'] < boundary < observed['end']:
                        return True
                    # Carry an explicit standard/condition on subsequent lines
                    # even when the numeric requirement ends on the first line.
                    # Geometry and sentence/list boundaries above still apply.
                    if (observed['end'] <= boundary and re.search(
                            r'\b(?:as\s+determined\s+by|in\s+accordance\s+with|per|according\s+to)\s*$',
                            first['text'], re.I) and re.match(
                            r'\s*(?:ASTM\b|AASHTO\b|the\s+geotechnical\b)', tokens[1]['text'], re.I)):
                        return True
                    # A wrapped backfill sentence may place its percentage after
                    # "... thickness and". Require that explicit normative subject.
                    if (observed['kind'] == 'compaction' and re.search(
                            r'\b(?:retaining\s+wall\s+)?backfill\s+(?:shall|should|must)\b[^.;!?]*\band\s*$',
                            first['text'], re.I) and observed['end'] > boundary):
                        return True
                    if (observed['kind'] == 'compaction' and re.search(
                            r'\btrench\s+backfill\b[^.;!?]*\b(?:shall|must|should)\s+be\s*$',
                            first['text'], re.I) and re.match(r'\s*mechanically\s+compacted\b', tokens[1]['text'], re.I)
                            and observed['end'] > boundary):
                        return True
    except (KeyError, TypeError, ValueError):
        pass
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
        for size in range(2, 7):
            for index in range(len(tokens) - size + 1):
                group = tokens[index:index + size]
                if not supported_continuation(group):
                    continue
                # Prefer the complete safe wrap; don't emit both two- and
                # three-line versions of the same start when a third line is
                # part of the same explicit checked sentence.
                if size < 6 and index + size + 1 <= len(tokens) and supported_continuation(tokens[index:index+size+1]):
                    continue
                ids = [t['token_id'] for t in group]
                key = hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:20]
                concepts = ('foundation_note', 'compaction', 'slab', 'concrete_strength', 'reinforcement', 'footing') if group[0].get('source') == 'OCR' else ('footing_width',)
                for concept in concepts:
                    candidates.append({**group[0], 'candidate_id': 'continuation-' + key + '-' + concept,
                                       'evidence_type': concept, 'source_token_ids': ids,
                                       'source_text': ' '.join(' '.join(t['text'].split()) for t in group),
                                       'sheet': group[0].get('semantic_sheet')})
    return candidates
