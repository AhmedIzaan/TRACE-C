"""Narrow, independently checked structured-cell claims; no guessed table headers."""
from collections import defaultdict
import hashlib
import json
import re

from .grounding import passage, cite, safety_reason
from .rules import normalize_value


def header_spec(text, row_label):
    """Explicit single-unit cell labels only; never borrow a neighbor's unit."""
    if re.search(r'\d', text):
        return None  # Embedded alternatives/values aren't a scalar-unit header.
    units = set(re.findall(r'\b(?:psi|ksi|kpa|mpa|psf|in|inches|ft|feet)\b', text, re.I))
    units = {u.lower() for u in units}
    if len(units) > 1:
        return None
    unit = next(iter(units), None)
    if unit in {'psi', 'ksi', 'kpa', 'mpa'} and re.search(
            r"f\s*['’]\s*c|concrete\s+(?:compressive\s+)?strength", text, re.I):
        # Numeric strength alternatives in a schedule header aren't a scalar
        # strength column, even when its unit appears only once.
        if not re.search(r'\d', text):
            return 'concrete_strength', unit, None
    if re.search(r'relative\s+(?:compaction|density)|maximum\s+(?:dry\s+)?density', text, re.I):
        if '%' in text or re.search(r'\bpercent\b', text, re.I):
            basis = re.search(r'relative\s+(?:compaction|density)|maximum\s+(?:dry\s+)?density', text, re.I)
            return 'compaction', '%', '_'.join(basis.group().upper().split())
    if not re.search(r'\bfootings?\b', row_label, re.I):
        return None
    if unit in {'in', 'inches', 'ft', 'feet'}:
        if re.search(r'\b(?:depth|dept|embedment)\b', text, re.I) and re.search(r'\bwidth\b', text, re.I):
            return None
        if re.search(r'\b(?:min(?:imum)?\.?\s+)?(?:depth|dept|embedment)\b', text, re.I):
            return 'footing_embedment', unit, None
        if re.search(r'\b(?:min(?:imum)?\.?\s+)?width\b', text, re.I):
            return 'footing_width', unit, None
    # BASIC/MAXIMUM ALLOW labels are insufficient without a bearing title:
    # caller must additionally find an explicit, checked table-wide title.
    if unit == 'psf' and re.search(r'\b(?:basic|maximum)\s+allow(?:able)?\b', text, re.I):
        return 'bearing_pressure', unit, 'MAXIMUM' if re.search(r'\bmaximum\b', text, re.I) else None
    return None


def table_records(tokens):
    from src.ocr.table_annotations import checked_annotation_candidates
    annotation_ids = checked_annotation_candidates(list(tokens.values()))
    tables = defaultdict(list)
    for t in tokens.values():
        if t.get('hypothesis_role') == 'PRIMARY' and t.get('table_id'):
            tables[(t['document_id'], t['page_number'], t['table_id'], t['engine'])].append(t)
    records = []
    for key, peers in sorted(tables.items()):
        cells = defaultdict(list)
        for t in peers:
            if (t.get('table_row_span') == t.get('table_column_span') == 1
                    and type(t.get('table_row_index')) is int and type(t.get('table_column_index')) is int):
                cells[(t['table_row_index'], t['table_column_index'])].append(t)
        for group in cells.values():
            group.sort(key=lambda t: (t['bbox_pdf'][1], t['bbox_pdf'][0], t['token_id']))
        for (row, col), value_tokens in sorted(cells.items()):
            raw, _ = passage(value_tokens)
            if not re.fullmatch(r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?', raw):
                continue  # Dashes, ranges, merged cells and missing values are not numbers.
            if col == 0 or (row, 0) not in cells:
                continue
            row_tokens = cells[(row, 0)]
            label, _ = passage(row_tokens)
            if not re.search(r'[A-Za-z]', label):
                continue
            headers = []
            for (hr, hc), group in cells.items():
                if hc != col or hr >= row or hr > 2:
                    continue
                header, _ = passage(group)
                spec = header_spec(header, label)
                if spec:
                    headers.append((*spec, group))
            # A label and its unit may occupy successive header rows. Join only
            # contiguous cells in this exact column above the first data row;
            # never borrow a unit horizontally or cross another numeric row.
            if not headers:
                chain = []
                previous = None
                for (hr, hc), group in sorted(cells.items()):
                    if hc != col or hr >= row or hr > 2:
                        continue
                    part, _ = passage(group)
                    if re.search(r'\d', part) or (previous is not None and hr != previous + 1):
                        chain = []
                    if re.search(r'\d', part):
                        previous = hr
                        continue
                    chain.extend(group)
                    previous = hr
                if len(chain) > 1:
                    joined, _ = passage(chain)
                    spec = header_spec(joined, label)
                    if spec:
                        headers.append((*spec, chain))
            # Two-column design-parameter tables put the complete explicit
            # label+unit in the same row, rather than above the value column.
            # Require exactly two populated columns and a foundation subject.
            if not headers and col == 1 and max(c for _, c in cells) == 1 and re.search(r'\bfoundations?\b', label, re.I):
                spec = header_spec(label, 'Footing')
                if spec and spec[0] in {'footing_embedment', 'footing_width'}:
                    headers.append((*spec, row_tokens))
            # Never pick the first of multiple possible headers or borrow an age
            # or aggregate-size column's unit. Require an explicit location label.
            if len(headers) != 1:
                continue
            kind, unit, parameter, header_tokens = headers[0]
            title_tokens = []
            if kind == 'bearing_pressure':
                # Only a visible full-width title in this exact table scopes the
                # psf columns. Multiple titles or a partial span are ambiguous.
                width = max(c for _, c in cells) + 1
                titles = [t for t in peers if t.get('table_column_index') == 0
                          and t.get('table_column_span') == width and t.get('table_row_span') == 1
                          and t.get('table_row_index', row) < row
                          and re.search(r'\b(?:allow(?:able)?\s+)?soil\s+bearing\s+pressures?\b', t['text'], re.I)]
                if len(titles) != 1:
                    continue
                title_tokens = titles
            condition_tokens = []
            if parameter == 'MAXIMUM':
                # Preserve literal table-wide increment instructions, without
                # applying their arithmetic or selecting a governing capacity.
                context_cells = defaultdict(list)
                for peer in peers:
                    hr, hc = peer.get('table_row_index'), peer.get('table_column_index')
                    if type(hr) is int and type(hc) is int:
                        context_cells[(hr, hc)].append(peer)
                for (hr, hc), group in sorted(context_cells.items()):
                    if hr < row and hr <= 2:
                        group.sort(key=lambda t: (t['bbox_pdf'][1], t['bbox_pdf'][0], t['token_id']))
                        instruction, _ = passage(group)
                        if re.search(r'\bincrease\s+per\s+additional\b', instruction, re.I):
                            condition_tokens.extend(group)
            # Explicit footnote markers require their literal, checked note.
            # A spatial neighbor alone is not enough to establish that relation.
            markers = set(re.findall(r'[*†‡]', ' '.join(t['text'] for t in title_tokens+header_tokens+row_tokens)))
            footnotes = []
            unresolved_note = False
            for marker in sorted(markers):
                same_region = [t for t in tokens.values() if t.get('hypothesis_role') == 'PRIMARY'
                    and (t.get('document_id'), t.get('page_number'), t.get('engine'), t.get('region_id')) ==
                    (value_tokens[0].get('document_id'), value_tokens[0].get('page_number'),
                     value_tokens[0].get('engine'), value_tokens[0].get('region_id'))]
                table_ids = {t.get('table_id') for t in same_region if t.get('table_id')}
                body = [t for t in peers if not re.match(r'\s*[*†‡]', t['text'])]
                bottom = max(t['bbox_pdf'][3] for t in body)
                matches = [t for t in same_region if t['text'].lstrip().startswith(marker)
                           and (annotation_ids.get(t['token_id']) == key[2] or
                                (t.get('table_id') == key[2] and t.get('table_column_index') == 0
                                 and t.get('table_column_span') == max(c for _, c in cells)+1))
                           and t['bbox_pdf'][1] >= bottom
                           and t['bbox_pdf'][1]-bottom <= 6*max(1,t['bbox_pdf'][3]-t['bbox_pdf'][1])]
                if len(matches) != 1 or table_ids != {key[2]}:
                    unresolved_note = True
                    break
                note = matches[0]
                # Wrapped notes are kept unresolved until a complete checked
                # paragraph is available. Never drop a trailing load condition.
                if not re.search(r'[.!?]\s*$', note['text']) or safety_reason([note]):
                    unresolved_note = True
                    break
                footnotes.append(note)
            if unresolved_note:
                continue
            source = title_tokens + header_tokens + condition_tokens + footnotes
            source += [t for t in row_tokens if t['token_id'] not in {v['token_id'] for v in source}]
            source += value_tokens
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
                'source_concept': kind, 'kind': kind, 'parameter': parameter,
                'status': 'FOUND', 'value': value, 'unit': normalized_unit,
                'raw_value': raw, 'raw_unit': unit, 'qualifier': qualifier,
                'start': 0, 'end': len(text), 'quote': text,
                'citations': cite(text, spans, 0, len(text)),
                'extraction_method': 'structured_table_cells_v1',
                'table_context': context,
                'applicability': 'REQUIRES_ENGINEERING_REVIEW',
                'engineering_verified': False, 'comparison_ready': False, 'reason_codes': []})
            if kind == 'bearing_pressure':
                from .applicability import bearing_context
                records[-1]['applicability_context'] = bearing_context(records[-1], tokens)
    return records


def table_review_records(tokens, accepted):
    """Visible numeric cells that cannot be safely linked get explicit reviews."""
    accepted_ids = {i for r in accepted for i in r['source_token_ids']}
    records = []
    for token in tokens.values():
        if (token.get('hypothesis_role') != 'PRIMARY' or not token.get('table_id')
                or token['token_id'] in accepted_ids
                or not re.fullmatch(r'\s*\d[\d,.]*\s*', token['text'])):
            continue
        raw, spans = passage([token])
        identity = hashlib.sha256(json.dumps([token['token_id'], 'unresolved-table']).encode()).hexdigest()[:20]
        from .context import table_context
        records.append({**{k: token.get(k) for k in ('project_id','role','document_type','document_id','document_name',
                'document_sha256','source_path','page_number','coordinate_frame')},
            'schema_version': 1, 'evidence_id': 'evidence-table-review-'+identity,
            'source_candidate_ids': ['table-review-'+identity], 'source_token_ids': [token['token_id']],
            'sheet': token.get('semantic_sheet'), 'source_context': raw, 'source_concept': 'table',
            'kind': 'table', 'parameter': None, 'status': 'ABSTAIN', 'value': None, 'unit': None,
            'raw_value': raw, 'raw_unit': None, 'qualifier': None, 'quote': raw,
            'citations': cite(raw, spans, 0, len(raw)), 'extraction_method': 'table_review_v1',
            'table_context': table_context(token,tokens), 'comparison_ready': False,
            'engineering_verified': False, 'applicability': 'REQUIRES_ENGINEERING_REVIEW',
            'reason_codes': [safety_reason([token]) or 'TABLE_LABEL_UNIT_OR_CONDITION_UNRESOLVED']})
    return records


def verify_table_claim(claim, tokens):
    # Rebuild from all authoritative input cells, not the caller's proposed row.
    return any(json.dumps(r, sort_keys=True, allow_nan=False) == json.dumps(claim, sort_keys=True, allow_nan=False)
               for r in table_records(tokens))
