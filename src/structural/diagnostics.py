"""Read-only explanations of existing observations and v1 evidence outcomes.

These checks never choose readings, repair cells, or emit engineering claims.
Prerequisites inspected after an earlier gate failed are explicitly supplemental.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import re

from src.evidence.completeness import requirement_audit
from src.evidence.grounding import passage, safety_reason
from src.evidence.tables import header_spec
from src.ocr.table_annotations import checked_annotation_candidates


SOURCE_FIELDS = ('project_id', 'document_id', 'document_sha256', 'source_path',
                 'page_number', 'sheet', 'coordinate_frame')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def identity(prefix, value):
    return prefix + hashlib.sha256(canonical(value).encode()).hexdigest()[:24]


def source_ref(record):
    return {key: record.get(key, record.get('semantic_sheet') if key == 'sheet' else None)
            for key in SOURCE_FIELDS}


def blocker(category, reason, ids=(), **details):
    return {'category': category, 'reason_code': reason,
            'source_token_ids': sorted(set(ids)), 'details': details}


def _reading_blockers(source, comparisons):
    """Preserve the distinction between engine decisions and later table vetoes."""
    result = []
    by_token = defaultdict(list)
    for comparison in comparisons:
        for token_id in comparison['primary_token_ids']:
            by_token[token_id].append(comparison)
    for token in source:
        if safety_reason([token]) is None:
            continue
        ids = [token['token_id']]
        readings = by_token[token['token_id']]
        for c in readings:
            if c['review_action'] == 'KEEP_PRIMARY':
                if token.get('review_action') == 'REVIEW':
                    result.append(blocker('TABLE_CELL_ASSOCIATION' if
                        token.get('region_type') == 'TABLE_OR_SCHEDULE' and not token.get('table_id')
                        else 'VERIFICATION', 'POST_READING_REVIEW', ids,
                        comparison_id=c['comparison_id'], reading_reason=c['reason_code'],
                        final_action=token.get('review_action')))
            else:
                reason = c['reason_code']
                category = ('OCR_CONFIDENCE' if reason.startswith('LOW_CONFIDENCE') else
                            'RECOGNITION' if reason in {'CRITICAL_READING_CONFLICT', 'TEXT_CONFLICT',
                                'SECONDARY_DID_NOT_CONFIRM', 'SECONDARY_OCR_FAILED'} else 'RECOGNITION')
                result.append(blocker(category, reason, ids,
                    comparison_id=c['comparison_id'], primary_text=c['primary_text'],
                    secondary_text=c['secondary_text'],
                    primary_confidence=c.get('primary_confidence'),
                    secondary_confidence=c.get('secondary_confidence'),
                    low_confidence_secondary_token_ids=c.get('low_confidence_secondary_token_ids', [])))
        if not readings:
            reason = safety_reason([token])
            result.append(blocker('DIAGNOSTICS' if reason == 'UNRESOLVED_OCR_READING'
                else 'VERIFICATION', 'DIAGNOSTICS_UNAVAILABLE' if reason == 'UNRESOLVED_OCR_READING'
                else reason, ids, final_action=token.get('review_action'),
                missing='reading comparison' if reason == 'UNRESOLVED_OCR_READING' else None))
    return result


def _table_prerequisites(value, tokens):
    """Inspect prerequisites in table_records order, then all unsafe context.

    Header selection mirrors the existing narrow consumer, without changing it.
    Later context checks are supplemental when an earlier association has failed.
    """
    key = tuple(value.get(k) for k in ('document_id', 'page_number', 'table_id', 'engine'))
    peers = [t for t in tokens.values() if t.get('hypothesis_role') == 'PRIMARY'
             and tuple(t.get(k) for k in ('document_id', 'page_number', 'table_id', 'engine')) == key]
    cells = defaultdict(list)
    for t in peers:
        if t.get('table_row_span') == t.get('table_column_span') == 1:
            cells[(t['table_row_index'], t['table_column_index'])].append(t)
    for group in cells.values():
        group.sort(key=lambda t: (t['bbox_pdf'][1], t['bbox_pdf'][0], t['token_id']))
    row, col = value['table_row_index'], value['table_column_index']
    row_tokens = cells.get((row, 0), [])
    label = passage(row_tokens)[0]
    result = []
    if col == 0 or not re.search(r'[A-Za-z]', label):
        result.append(blocker('TABLE_CELL_ASSOCIATION', 'TABLE_ROW_ASSOCIATION_UNRESOLVED',
                              [value['token_id']]))
    groups = [g for (r, c), g in sorted(cells.items()) if c == col and r < row and r <= 2]
    headers = [(header_spec(passage(g)[0], label), g) for g in groups]
    headers = [(spec, g) for spec, g in headers if spec]
    if not headers:
        chain, previous = [], None
        for (r, c), group in sorted(cells.items()):
            if c != col or r >= row or r > 2:
                continue
            text = passage(group)[0]
            if re.search(r'\d', text) or (previous is not None and r != previous + 1):
                chain = []
            previous = r
            if not re.search(r'\d', text):
                chain.extend(group)
        if len(chain) > 1 and header_spec(passage(chain)[0], label):
            headers = [(header_spec(passage(chain)[0], label), chain)]
    if (not headers and col == 1 and cells and max(c for _, c in cells) == 1
            and re.search(r'\bfoundations?\b', label, re.I)):
        spec = header_spec(label, 'Footing')
        if spec and spec[0] in {'footing_embedment', 'footing_width'}:
            headers = [(spec, row_tokens)]
    header_tokens = headers[0][1] if len(headers) == 1 else [t for g in groups for t in g]
    header_text = passage(header_tokens)[0]
    if len(headers) != 1:
        units = re.findall(r'\b(?:psi|ksi|kpa|mpa|psf|in|inches|ft|feet)\b', header_text, re.I)
        result.append(blocker('UNIT_ASSOCIATION' if not units else 'TABLE_CELL_ASSOCIATION',
            'TABLE_UNIT_ASSOCIATION_UNRESOLVED' if not units else 'TABLE_HEADER_UNRESOLVED',
            [t['token_id'] for t in header_tokens], header_count=len(headers), header_text=header_text))
    width = max((c for _, c in cells), default=-1) + 1
    titles = [t for t in peers if t.get('table_column_index') == 0
              and t.get('table_column_span') == width and t.get('table_row_span') == 1
              and t.get('table_row_index', row) < row
              and re.search(r'\b(?:allow(?:able)?\s+)?soil\s+bearing\s+pressures?\b', t['text'], re.I)]
    if len(headers) == 1 and headers[0][0][0] == 'bearing_pressure' and len(titles) != 1:
        result.append(blocker('TABLE_CELL_ASSOCIATION', 'TABLE_TITLE_UNRESOLVED',
                              [t['token_id'] for t in titles]))
    same_region = [t for t in tokens.values() if t.get('hypothesis_role') == 'PRIMARY'
        and all(t.get(k) == value.get(k) for k in ('document_id', 'page_number', 'engine', 'region_id'))]
    annotations = checked_annotation_candidates(same_region)
    # The canonical consumer includes a table-wide title only for bearing claims.
    # Inspect it supplementally for a BASIC/MAXIMUM header with missing units,
    # never apply its marker to unrelated dimension columns.
    bearing_header = (len(headers) == 1 and headers[0][0][0] == 'bearing_pressure') or (
        not headers and bool(re.search(r'\b(?:basic|maximum)\s+allow', header_text, re.I)))
    scoped_titles = titles if bearing_header else []
    markers = sorted(set(re.findall(r'[*†‡]', ' '.join(t['text'] for t in scoped_titles+header_tokens+row_tokens))))
    notes = []
    bottom = max((t['bbox_pdf'][3] for t in peers if not re.match(r'\s*[*†‡]', t['text'])), default=0)
    table_ids = {t['table_id'] for t in same_region if t.get('table_id')}
    for marker in markers:
        marked = [t for t in same_region if t['text'].lstrip().startswith(marker)]
        matches = [t for t in marked if (annotations.get(t['token_id']) == value['table_id'] or
            (t.get('table_id') == value['table_id'] and t.get('table_column_index') == 0
             and t.get('table_column_span') == width)) and t['bbox_pdf'][1] >= bottom
            and t['bbox_pdf'][1]-bottom <= 6*max(1, t['bbox_pdf'][3]-t['bbox_pdf'][1])]
        if (len(matches) != 1 or table_ids != {value['table_id']} or
                not re.search(r'[.!?]\s*$', matches[0]['text']) or safety_reason([matches[0]])):
            result.append(blocker('CONDITIONS', 'TABLE_FOOTNOTE_UNRESOLVED',
                [t['token_id'] for t in marked], marker=marker,
                candidate_matches=len(matches), matched_complete_and_checked=False,
                marked_text=[t['text'] for t in marked]))
        notes.extend(marked)
    conditions = [t for t in peers if t.get('table_row_index', row) < row and
                  re.search(r'\bincrease\s+per\s+additional\b', t['text'], re.I)]
    maximum = bool(re.search(r'\bmaximum\b', header_text, re.I))
    if maximum:
        for t in conditions:
            if safety_reason([t]):
                result.append(blocker('CONDITIONS', 'TABLE_INCREMENT_CONTEXT_UNCHECKED',
                    [t['token_id']], text=t['text'], column_span=t.get('table_column_span')))
    related = scoped_titles+header_tokens+row_tokens+[value]+notes+(conditions if maximum else [])
    # Unassigned unit tokens are evidence of topology gaps, never borrowed support.
    unassigned_units = [t for t in same_region if not t.get('table_id') and
                       re.fullmatch(r'\s*\((?:PSF|IN|FT|PSI)\)\s*', t['text'], re.I)]
    if len(headers) != 1:
        for t in unassigned_units:
            result.append(blocker('TABLE_CELL_ASSOCIATION', 'UNIT_TOKEN_OUTSIDE_TABLE_CELL',
                                  [t['token_id']], text=t['text'], usage='CONTEXT_ONLY'))
    return result, related, {'table_id': value['table_id'], 'row_index': row, 'column_index': col,
                            'row_label': label, 'header_text': header_text, 'raw_cell_text': value['text']}


def _unique(blockers):
    seen, result = set(), []
    for item in blockers:
        key = canonical(item)
        if key not in seen:
            result.append(item)
            seen.add(key)
    return result


def _list_field(value):
    return json.loads(value) if isinstance(value, str) and value else value or []


def _method_attempts(page, group, comparisons):
    methods = [{'method': engine, 'status': 'PROCESSED', 'attempted': True,
                'basis': 'SOURCE_OBSERVATIONS', 'duration_seconds': None}
               for engine in sorted({t['engine'] for t in group})]
    reading = [c for c in comparisons if c.get('region_id') in {t.get('region_id') for t in group}]
    if reading:
        methods.append({'method': 'SECONDARY_READING_CHECK', 'status': 'FAILED' if
            any(c['agreement'] == 'SECONDARY_FAILED' for c in reading) else 'PROCESSED',
            'attempted': True, 'basis': 'READING_COMPARISONS', 'duration_seconds': None})
    warnings = _list_field(page.get('warnings'))
    if not methods:
        skipped = any(r in warnings for r in ('OCR_PAGE_NOT_SELECTED', 'HOLDOUT_PROTECTED'))
        methods.append({'method': page.get('text_extraction_method') or 'UNKNOWN',
            'status': 'SKIPPED' if skipped else 'FAILED' if page.get('ocr_status') == 'FAILED' else 'UNRESOLVED',
            'attempted': False if skipped else None, 'basis': 'PAGE_INVENTORY', 'duration_seconds': None})
    return methods


def build_diagnostics(pages, tokens, candidates, evidence, proposals, comparisons=(), *,
                      origin='RECORDED', unavailable=()):
    """Build independent deterministic records without mutating inputs."""
    tokens = sorted(tokens, key=lambda t: t['token_id'])
    token_map = {t['token_id']: t for t in tokens}
    traces, manifest = [], []
    proposals_by_tokens = defaultdict(list)
    for p in proposals:
        proposals_by_tokens[tuple(sorted(p['source_token_ids']))].append(p)

    def trace(source, entity, blockers, **extra):
        blockers = _unique(blockers)
        record = {'schema_version': 1, 'artifact_type': 'TRACE_C_STRUCTURAL_FAILURE_V1',
                  'source': source_ref(source), 'region_id': source.get('region_id') or
                      identity('region-page-', source_ref(source)),
                  'diagnostic_origin': origin, 'entity': entity,
                  'primary_blocker': blockers[0] if blockers else None,
                  'additional_prerequisites': blockers[1:], 'duration_seconds': None,
                  'stage': blockers[0]['category'] if blockers else None,
                  'supplemental_checks_change_evidence': False,
                  **extra}
        record['trace_id'] = identity('trace-', record)
        traces.append(record)

    for page in sorted(pages, key=lambda p: (p['document_id'], int(p['page']))):
        src = {**page, 'page_number': int(page['page']), 'sheet': page.get('sheet') or None}
        page_tokens = [t for t in tokens if (t['document_id'], t['page_number']) ==
                       (page['document_id'], int(page['page'])) and t.get('hypothesis_role') == 'PRIMARY']
        width, height = float(page['page_width']), float(page['page_height'])
        parent = identity('region-page-', source_ref(src))
        groups = defaultdict(list)
        for t in page_tokens:
            groups[t.get('region_id') or parent].append(t)
        regions = [(parent, None, [[0, 0], [width, 0], [width, height], [0, height]],
                    'PAGE_FALLBACK', [], 'UNKNOWN')]
        regions.extend((rid, parent if rid != parent else None,
            group[0].get('region_polygon_pdf') or regions[0][2], 'PRIMARY_LAYOUT', group,
            group[0].get('region_type') or 'OTHER_TEXT') for rid, group in sorted(groups.items()) if rid != parent)
        # Page fallback owns native/unlocalized tokens as well as page coverage.
        regions[0] = (*regions[0][:4], groups.get(parent, []), regions[0][5])
        boxes = _list_field(page.get('unresolved_image_boxes'))
        for box in sorted(boxes):
            x0, y0, x1, y1 = box
            regions.append((identity('region-gap-', [source_ref(src), box]), parent,
                [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], 'RASTER_GAP', [], 'UNKNOWN'))
        page_status = page.get('ocr_status', 'UNKNOWN')
        for rid, parent_id, polygon, region_origin, group, kind in regions:
            reasons = []
            if unavailable:
                reasons.append('DIAGNOSTICS_UNAVAILABLE')
            if page_status != 'SUCCEEDED':
                reasons.append('REGION_NOT_PROCESSED' if not group else 'PAGE_INCOMPLETE')
            if region_origin == 'RASTER_GAP':
                reasons.append('RASTER_COVERAGE_UNRESOLVED')
            if any(safety_reason([t]) for t in group):
                reasons.append('UNRESOLVED_SOURCE_READINGS')
            if not page_tokens and page_status == 'SUCCEEDED':
                reasons.append('NO_SOURCE_OBSERVATIONS')
            manifest.append({'schema_version': 1, 'artifact_type': 'TRACE_C_STRUCTURAL_REGION_V1',
                'source': source_ref(src), 'region_id': rid, 'parent_region_id': parent_id,
                'polygon_pdf': polygon, 'region_type': kind, 'origin': region_origin,
                'processing_status': 'PROCESSED' if page_status == 'SUCCEEDED' and not unavailable
                    and region_origin != 'RASTER_GAP' else 'FAILED' if page_status == 'FAILED' else 'UNRESOLVED',
                'page_status': page_status, 'reason_codes': sorted(set(reasons)),
                'page_selection_reasons': _list_field(page.get('selection_reasons')),
                'page_warnings': _list_field(page.get('warnings')),
                'method_attempts': _method_attempts(page, group, comparisons),
                'methods_observed': sorted({t['engine'] for t in group}),
                'source_token_ids': sorted(t['token_id'] for t in group),
                'duration_seconds': None, 'source_citations_available': bool(group),
                'semantic_completeness_verified': False})
            if reasons:
                trace({**src, 'region_id': rid}, {'type': 'REGION', 'id': rid},
                    [blocker('COVERAGE' if r != 'DIAGNOSTICS_UNAVAILABLE' else 'DIAGNOSTICS', r,
                             [t['token_id'] for t in group]) for r in sorted(set(reasons))],
                    missing_artifacts=sorted(unavailable))

    for record in sorted(evidence, key=lambda r: r['evidence_id']):
        if record['role'] != 'structural' or record['status'] == 'FOUND':
            continue
        source = [token_map[i] for i in record['source_token_ids'] if i in token_map]
        related, table_detail, blockers = source, None, []
        if record.get('extraction_method') == 'table_review_v1' and source:
            blockers, related, table_detail = _table_prerequisites(source[0], token_map)
        blockers.extend(_reading_blockers(related, comparisons))
        linked = proposals_by_tokens[tuple(sorted(record['source_token_ids']))]
        for p in linked:
            for observation in p['proposed_observations']:
                claim = {**observation, 'source_token_ids': record['source_token_ids'],
                         'unit': observation.get('proposed_unit')}
                for reason in requirement_audit(claim, token_map)['reason_codes']:
                    category = 'CONDITIONS' if reason in {'TRUNCATED_REQUIREMENT_CONTEXT',
                        'INCOMPLETE_STANDARD_REFERENCE', 'REQUIREMENT_CONTINUATION_NOT_INCLUDED'} else (
                        'UNIT_ASSOCIATION' if reason == 'REQUIREMENT_UNIT_UNRESOLVED' else 'ASSOCIATION')
                    blockers.append(blocker(category, reason, record['source_token_ids']))
        for reason in record['reason_codes']:
            category = ('VERIFICATION' if reason in {'LITERAL_GROUNDING_CHECK_FAILED',
                'CANDIDATE_TEXT_NOT_GROUNDED', 'CANDIDATE_SOURCE_IDENTITY_MISMATCH'} else
                'ASSOCIATION' if reason == 'UNSUPPORTED_CROSS_TOKEN_ASSOCIATION' else
                'INTERPRETATION')
            blockers.append(blocker(category, reason, record['source_token_ids'], origin='CANONICAL_V1'))
        trace(source[0] if source else record, {'type': 'EVIDENCE', 'id': record['evidence_id']}, blockers,
            source_token_ids=record['source_token_ids'], candidate_ids=record['source_candidate_ids'],
            proposal_ids=sorted(p['proposal_id'] for p in linked), evidence_ids=[record['evidence_id']],
            canonical_reason_codes=record['reason_codes'], table_cell=table_detail,
            source_context=record['source_context'], canonical_status=record['status'])
    coverage = {'page_status_counts': dict(sorted(Counter(p.get('ocr_status', 'UNKNOWN') for p in pages).items())),
                'region_status_counts': dict(sorted(Counter(r['processing_status'] for r in manifest).items())),
                'regions_with_unresolved_prerequisites': sum(bool(r['reason_codes']) for r in manifest),
                'unresolved_evidence_count': sum(r['status'] != 'FOUND' for r in evidence),
                'engineering_completeness_verified': False,
                'missing_artifacts': sorted(unavailable)}
    return sorted(manifest, key=lambda r: r['region_id']), sorted(traces, key=lambda r: r['trace_id']), coverage


def add_routing_diagnostics(manifest,traces,coverage,routing,tokens):
    """Append pre-OCR plans/observed outcomes; never equate selection to completeness."""
    for artifact in routing:
        profile=artifact['plan']['profile']
        parent=identity('region-page-',source_ref(profile['source']))
        for r in artifact['regions']:
            raw=set(r.get('source_token_ids',[]))
            observed=[t for t in tokens if t['token_id'] in raw or raw.intersection(t.get('stitching_source_token_ids',[]))]
            ids=sorted(t['token_id'] for t in observed)
            post_regions={t.get('region_id') for t in observed}
            attempts=list(r['attempts'])
            # Secondary observations are post-OCR and retain their own region IDs.
            for downstream in artifact.get('downstream_regions',[]):
                if downstream['region_id'] not in post_regions:
                    continue
                attempts.append({'method':'SECONDARY_OCR','status':downstream['status'],
                    'post_ocr_region_id':downstream['region_id'],
                    'reason_codes':downstream.get('selection_reasons',[]),
                    'skip_reason':downstream.get('skip_reason'),
                    'warnings':downstream.get('warnings',[]),'attempts':downstream.get('attempts',[])})
            if 'SECONDARY_OCR' in r['methods'] and not any(a['method']=='SECONDARY_OCR' for a in attempts):
                attempts.append({'method':'SECONDARY_OCR','status':'SKIPPED',
                    'reason_code':'SECONDARY_READER_DISABLED' if artifact.get('secondary_policy')=='none' else 'NO_SELECTED_POST_OCR_REGION'})
            record={'schema_version':1,'artifact_type':'TRACE_C_STRUCTURAL_REGION_V1',
                'source':source_ref(r['source']),'region_id':r['region_id'],'parent_region_id':parent,
                'polygon_pdf':r['polygon_pdf'],'region_type':r['region_type'],'origin':r['origin'],
                'processing_status':r['processing_status'],'reason_codes':r['reason_codes'],
                'method_attempts':attempts,'methods_planned':r['methods'],
                'source_token_ids':ids,'raw_observation_ids':r.get('source_token_ids',[]),
                'source_citations_available':bool(ids),'semantic_completeness_verified':False,
                'profile_signals':r['signals'],'routing_policy_id':artifact['plan']['policy_id'],
                'resources':artifact['resources'],'crop':r.get('crop'),'topology':r.get('topology'),
                'duration_seconds':None,'seam_repair':artifact.get('seam_repair'),
                'coverage_basis':'PRE_OCR_OBSERVABLE_GEOMETRY'}
            manifest.append(record)
            if r['processing_status'] not in ('PROCESSED','COVERED_BY_FALLBACK'):
                failures=[a.get('reason_code') or a.get('error') for a in attempts if a['status'] in ('FAILED','DEFERRED','INCOMPLETE','UNRESOLVED')]
                reasons=list(dict.fromkeys([v for v in failures if v]+list(reversed(r['reason_codes'])))) or ['REGION_PROCESSING_UNRESOLVED']
                blockers=[blocker('COVERAGE',reason,ids) for reason in reasons]
                trace={'schema_version':1,'artifact_type':'TRACE_C_STRUCTURAL_FAILURE_V1',
                    'source':record['source'],'region_id':r['region_id'],'diagnostic_origin':'RECORDED',
                    'entity':{'type':'REGION','id':r['region_id']},'primary_blocker':blockers[0],
                    'additional_prerequisites':blockers[1:],'duration_seconds':None,
                    'stage':'COVERAGE','supplemental_checks_change_evidence':False}
                trace['trace_id']=identity('trace-',trace)
                traces.append(trace)
    coverage['routing_pages']=[{
        'source':source_ref(a['plan']['profile']['source']),
        'processing_status':a['status'],
        'native_text_reliable':a['plan']['profile']['native_text_reliable'],
        'native_text_coverage_fraction_sampled':a['plan']['profile'].get('native_coverage_fraction'),
        'raster_coverage_fraction_sampled':a['plan']['profile'].get('raster_coverage_fraction'),
        'full_page_fallback':a['plan']['full_page_fallback'],
        'raster_regions':[{'region_id':r['region_id'],'polygon_pdf':r['polygon_pdf'],
            'processing_status':r['processing_status'],'reason_codes':r['reason_codes']}
            for r in a['regions'] if r['origin']=='RASTER_GAP'],
        'unknown_region_count':sum(r['region_type']=='UNKNOWN' for r in a['regions']),
        'resources':a['resources'],'resources_scope':a.get('resources_scope','RUN_TO_PAGE'),
        'engineering_completeness_verified':False} for a in routing]
    coverage['routing_page_count']=len(routing)
    coverage['routing_status_counts']=dict(sorted(Counter(r['processing_status'] for a in routing for r in a['regions']).items()))
    coverage['engineering_completeness_verified']=False
    manifest.sort(key=lambda r:r['region_id'])
    traces.sort(key=lambda r:r['trace_id'])
