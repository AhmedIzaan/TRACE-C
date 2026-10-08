"""Narrow, independently checked structured-cell claims; no guessed table headers."""
from collections import defaultdict
import hashlib
import json
import re

from .grounding import passage, cite, safety_reason
from .rules import normalize_value


def table_records(tokens):
    tables = defaultdict(list)
    for t in tokens.values():
        if t.get('hypothesis_role') == 'PRIMARY' and t.get('table_id'):
            tables[(t['document_id'], t['page_number'], t['table_id'], t['engine'])].append(t)
    records = []
    for key, peers in sorted(tables.items()):
        cells = defaultdict(list)
        for t in peers:
            if t['table_row_span'] == t['table_column_span'] == 1:
                cells[(t['table_row_index'], t['table_column_index'])].append(t)
        for group in cells.values():
            group.sort(key=lambda t: (t['bbox_pdf'][1], t['bbox_pdf'][0], t['token_id']))
        for (row, col), value_tokens in sorted(cells.items()):
            raw, _ = passage(value_tokens)
            if not re.fullmatch(r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?', raw):
                continue  # Dashes, ranges, merged cells and missing values are not numbers.
            headers = []
            for (hr, hc), group in cells.items():
                if hc != col or hr >= row or hr > 2:
                    continue
                header, _ = passage(group)
                unit = re.search(r'\b(psi|ksi|kpa|mpa)\b', header, re.I)
                strength = re.search(r"f\s*['’]\s*c|concrete\s+(?:compressive\s+)?strength", header, re.I)
                density = re.search(r'relative\s+compaction|maximum\s+dry\s+density', header, re.I)
                if unit and strength:
                    headers.append(('concrete_strength', unit.group().lower(), group))
                elif density and ('%' in header or re.search(r'\bpercent\b', header, re.I)):
                    headers.append(('compaction', '%', group))
            # Never pick the first of multiple possible headers or borrow an age
            # or aggregate-size column's unit. Require an explicit location label.
            if len(headers) != 1 or col == 0 or (row, 0) not in cells:
                continue
            kind, unit, header_tokens = headers[0]
            row_tokens = cells[(row, 0)]
            label, _ = passage(row_tokens)
            if not re.search(r'[A-Za-z]', label):
                continue
            source = header_tokens + row_tokens + value_tokens
            if any(safety_reason([t]) is not None for t in source):
                continue
            ids = [t['token_id'] for t in source]
            if len(ids) != len(set(ids)):
                continue
            text, spans = passage(source)
            value, normalized_unit = normalize_value(raw, unit, True)
            header_text, _ = passage(header_tokens)
            qualifier = 'minimum' if re.search(r'\bmin(?:imum)?\.?\b', header_text, re.I) else None
            identity = hashlib.sha256(json.dumps([ids, kind], sort_keys=True).encode()).hexdigest()[:20]
            base = value_tokens[0]
            from .context import table_context
            context = table_context(base, tokens)
            records.append({**{k: base.get(k) for k in ('project_id','role','document_type','document_id','document_name',
                'document_sha256','source_path','page_number','coordinate_frame')},
                'schema_version': 1, 'evidence_id': 'evidence-table-' + identity,
                'source_candidate_ids': ['table-' + identity], 'source_token_ids': ids,
                'sheet': base.get('semantic_sheet'), 'source_context': text,
                'source_concept': kind, 'kind': kind, 'parameter': None,
                'status': 'FOUND', 'value': value, 'unit': normalized_unit,
                'raw_value': raw, 'raw_unit': unit, 'qualifier': qualifier,
                'start': 0, 'end': len(text), 'quote': text,
                'citations': cite(text, spans, 0, len(text)),
                'extraction_method': 'structured_table_cells_v1',
                'table_context': context,
                'applicability': 'REQUIRES_ENGINEERING_REVIEW',
                'engineering_verified': False, 'comparison_ready': False, 'reason_codes': []})
    return records


def verify_table_claim(claim, tokens):
    # Rebuild from all authoritative input cells, not the caller's proposed row.
    return any(json.dumps(r, sort_keys=True, allow_nan=False) == json.dumps(claim, sort_keys=True, allow_nan=False)
               for r in table_records(tokens))
