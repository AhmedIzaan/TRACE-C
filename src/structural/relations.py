"""Only explicit lexical references or independently supported context topology."""
from collections import defaultdict
import re

from .context_schema import canonical
from .semantic_schema import envelope, DiscoveryConfig

SHEET = re.compile(r'^\s*SHEET\s+(?P<sheet>[A-Za-z]{1,3}[-.]?\d+(?:[.-]\d+)*)\s*$', re.I)
DETAIL = re.compile(r'\bDETAIL\s+(?P<detail>[A-Za-z0-9]+)\s*(?:/|,?\s*(?:ON\s+)?SHEET\s+)\s*(?P<sheet>[A-Za-z]{1,3}[-.]?\d+(?:[.-]\d+)*)\b', re.I)


def relationship(candidate, observations, kind, targets, status, signal, reasons=()):
    source = observations[0]['source']
    return envelope('RELATIONSHIP', {'source': source, 'provenance': {'rules_version': 'semantic-relations-1'},
        'association_status': status, 'evidence_status': candidate['evidence_status'],
        'unresolved_reasons': list(reasons), 'observation_ids': sorted({o['id'] for o in observations}),
        'kind': kind, 'from_id': candidate['id'], 'target_ids': targets, 'signal': signal,
        'citations': list({canonical(c): c for o in observations for c in o['citations']}.values())})


def link(candidates, observations, config=None):
    config = config or DiscoveryConfig()
    by_id = {o['id']: o for o in observations}
    sheets, details = defaultdict(list), defaultdict(list)
    for o in observations:
        key = (o['source']['document_id'], o['source']['document_sha256'])
        s = SHEET.fullmatch(o['text'])
        if s: sheets[(*key, s.group('sheet').upper())].append(o)
        d = DETAIL.fullmatch(o['text'].strip().rstrip(':'))
        if d: details[(*key, d.group('detail').upper(), d.group('sheet').upper())].append(o)
    result = {}
    def add(record):
        result[record['id']] = record
        if len(result) > config.max_relationships:
            raise ValueError('Semantic relationship budget exceeded')
    for c in candidates:
        o = by_id[c['observation_ids'][0]]
        if c['component_reference']:
            ref = c['component_reference']
            add(relationship(c, [o], 'VALUE_TO_COMPONENT', [o['id']], c['association_status'],
                {'kind': ref['signal'], 'reference': ref},
                ['SOURCE_READING_REQUIRES_REVIEW'] if c['association_status'] == 'REVIEW' else []))
        else:
            add(relationship(c, [o], 'VALUE_TO_COMPONENT', [], c['association_status'],
                {'kind': 'NO_EXPLICIT_APPLICABILITY'}, ['COMPONENT_ASSOCIATION_UNRESOLVED']))
        context = o.get('context')
        if context:
            for r in context['links']:
                if r['kind'] in {'HEADER_TO_CELL', 'ROW_IDENTIFIER', 'CONDITION_APPLIES', 'FOOTNOTE_APPLIES'}:
                    add(relationship(c, [o], r['kind'], [o['id']] if r['state'] == 'SUPPORTED' else [],
                        r['state'] if r['state'] in {'SUPPORTED', 'REVIEW', 'UNRESOLVED', 'COMPETING'} else 'UNRESOLVED',
                        {'kind': 'EXISTING_CONTEXT_LINK', 'context_relationship_id': r['id'],
                         'from_context_id': r['from_id'], 'target_context_ids': r['target_ids'],
                         'scope': r['data'].get('scope')}, r['reason_codes']))
        for condition in c['conditions']:
            add(relationship(c, [o], 'QUALIFIER_OR_EXCEPTION_TO_REQUIREMENT', [], 'UNRESOLVED',
                {'kind': 'SOURCE_CLAUSE_ONLY', 'condition': condition}, ['CONDITION_APPLICABILITY_UNRESOLVED']))
        for d in DETAIL.finditer(o['text']):
            key = (o['source']['document_id'], o['source']['document_sha256'])
            targets = details.get((*key, d.group('detail').upper(), d.group('sheet').upper()), [])
            targets = [t for t in targets if t['id'] != o['id']]
            safe = len(targets) == 1 and all(t['state'] not in {'REVIEW', 'UNRESOLVED', 'COMPETING'} for t in [o, *targets])
            state = 'SUPPORTED' if safe else 'COMPETING' if len(targets) > 1 else 'REVIEW' if targets else 'UNRESOLVED'
            add(relationship(c, [o, *targets], 'CALLOUT_TO_DETAIL', [t['id'] for t in targets], state,
                {'kind': 'EXPLICIT_DETAIL_AND_SHEET_REFERENCE', 'detail': d.group('detail'), 'sheet': d.group('sheet')},
                [] if safe else ['DETAIL_TARGET_UNRESOLVED']))
            ss = sheets.get((*key, d.group('sheet').upper()), [])
            safe_sheet = len(ss) == 1 and all(t['state'] not in {'REVIEW', 'UNRESOLVED', 'COMPETING'} for t in [o, *ss])
            add(relationship(c, [o, *ss], 'DETAIL_TO_SHEET', [t['id'] for t in ss],
                'SUPPORTED' if safe_sheet else 'COMPETING' if len(ss) > 1 else 'REVIEW' if ss else 'UNRESOLVED',
                {'kind': 'EXPLICIT_SHEET_REFERENCE', 'sheet': d.group('sheet')},
                [] if safe_sheet else ['SHEET_TARGET_UNRESOLVED']))
    # Conflicts are disclosed; never select a governing value. Only an explicitly
    # shared subject/predicate/unit can support this conflict grouping.
    groups = defaultdict(list)
    for c in candidates:
        if c['component_reference'] and c['normalized_value']:
            groups[(c['source']['document_sha256'], canonical(c['component_reference']),
                    canonical(c['predicate']), canonical(c['unit']))].append(c)
    for peers in groups.values():
        if len({canonical(c['normalized_value']) for c in peers}) > 1:
            for c in peers:
                os = [by_id[p['observation_ids'][0]] for p in peers]
                add(relationship(c, os, 'COMPETING_REQUIREMENTS', [p['id'] for p in peers if p != c],
                    'COMPETING', {'kind': 'EXPLICIT_SHARED_SUBJECT_LABEL_UNIT'}, ['COMPETING_VALUES_NO_GOVERNING_SELECTION']))
    return [result[k] for k in sorted(result)]
