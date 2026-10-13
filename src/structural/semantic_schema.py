"""Parallel v2 semantic proposals. Parsing and linking never confirm evidence."""
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
import math
import re
import json

from .context_schema import canonical, identifier

VERSION = 'TRACE_C_STRUCTURAL_SEMANTIC_V2'
STATUSES = {'REVIEW_REQUIRED', 'ABSTAIN', 'AMBIGUOUS'}
ASSOCIATIONS = {'SUPPORTED', 'REVIEW', 'UNRESOLVED', 'COMPETING'}


@dataclass(frozen=True)
class DiscoveryConfig:
    max_observations: int = 10000
    max_text_chars: int = 16384
    max_candidates: int = 20000
    max_relationships: int = 20000
    convert_v1: bool = False

    def __post_init__(self):
        if any(type(v) is not int or v <= 0 for k, v in asdict(self).items() if k != 'convert_v1'):
            raise ValueError('Semantic limits require positive integers')
        if type(self.convert_v1) is not bool:
            raise ValueError('Explicit conversion flag required')


def validate_source(source):
    if (not isinstance(source, dict) or not source.get('document_id') or
            not re.fullmatch(r'[0-9a-f]{64}', source.get('document_sha256', '')) or
            type(source.get('page_number')) is not int or source['page_number'] < 1 or
            source.get('coordinate_frame') != 'ROTATED_PAGE_POINTS'):
        raise ValueError('Invalid semantic source identity')
    for key in ('page_width_points', 'page_height_points'):
        if type(source.get(key)) not in (int, float) or not math.isfinite(source[key]) or source[key] <= 0:
            raise ValueError('Missing authoritative page extent')
    if source.get('page_rotation_degrees') not in (0, 90, 180, 270):
        raise ValueError('Invalid page rotation')


def validate_polygon(polygon, source):
    if not isinstance(polygon, (list, tuple)) or len(polygon) < 4:
        raise ValueError('Missing source polygon')
    for point in polygon:
        if len(point) != 2 or any(type(v) not in (int, float) or not math.isfinite(v) for v in point):
            raise ValueError('Invalid source polygon')
        if not (0 <= point[0] <= source['page_width_points'] and 0 <= point[1] <= source['page_height_points']):
            raise ValueError('Source polygon outside original page')
    if len({p[0] for p in polygon}) < 2 or len({p[1] for p in polygon}) < 2:
        raise ValueError('Degenerate source polygon')


def envelope(record_type, body):
    body = {**body, 'schema_version': 2, 'artifact_type': VERSION,
            'record_type': record_type, 'comparison_ready': False, 'engineering_verified': False}
    return json.loads(canonical({'id': identifier('semantic-', body), **body}))


def validate_record(record, observations):
    """Validate schema plus source bindings; exporters also rebuild all semantics.

    An integrity digest alone cannot establish correctness of normalized fields.
    Rebuilding from authoritative inputs is mandatory for saved artifact admission.
    """
    common = {'id', 'schema_version', 'artifact_type', 'record_type', 'comparison_ready',
              'engineering_verified', 'source', 'provenance', 'association_status',
              'evidence_status', 'unresolved_reasons', 'observation_ids'}
    candidate = {'subject', 'predicate', 'raw_value', 'normalized_value', 'unit',
                 'qualifier', 'conditions', 'component_reference', 'raw_text', 'span', 'citations'}
    relation = {'kind', 'from_id', 'target_ids', 'signal', 'citations'}
    extra = candidate if record.get('record_type') == 'CANDIDATE' else relation
    if (set(record) != common | extra or record['schema_version'] != 2 or
            record['artifact_type'] != VERSION or record['record_type'] not in {'CANDIDATE', 'RELATIONSHIP'} or
            record['comparison_ready'] is not False or record['engineering_verified'] is not False or
            record['evidence_status'] not in STATUSES or record['association_status'] not in ASSOCIATIONS):
        raise ValueError('Invalid v2 semantic schema or trust promotion')
    body = {k: v for k, v in record.items() if k != 'id'}
    if record['id'] != identifier('semantic-', body):
        raise ValueError('Semantic identity mismatch')
    validate_source(record['source'])
    refs = record['observation_ids']
    if not refs or len(set(refs)) != len(refs) or any(i not in observations for i in refs):
        raise ValueError('Fabricated semantic observation citation')
    for ref in refs:
        o = observations[ref]
        if any(o['source'][k] != record['source'][k] for k in ('document_id', 'document_sha256')):
            raise ValueError('Cross-document semantic relation')
    available = {canonical(c) for i in refs for c in observations[i]['citations']}
    if any(canonical(c) not in available for c in record['citations']):
        raise ValueError('Changed semantic citation')
    if record['record_type'] == 'CANDIDATE':
        o = observations[refs[0]]
        if (record['subject'] is not None and not isinstance(record['subject'], str)) or not isinstance(record['raw_value'], str):
            raise ValueError('Invalid candidate text types')
        if not isinstance(record['span'], list) or len(record['span']) != 2:
            raise ValueError('Invalid semantic character span')
        if record['source'] != o['source'] or record['raw_text'] != o['text']:
            raise ValueError('Changed candidate source')
        start, end = record['span']
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(o['text']):
            raise ValueError('Invalid semantic character span')
        if o['text'][start:end] != record['raw_value']:
            raise ValueError('Ungrounded raw value')
        if o['method'] == 'GEMINI_PROPOSAL' and record['evidence_status'] != 'REVIEW_REQUIRED':
            raise ValueError('Visual proposal cannot be promoted')
        value = record['normalized_value']
        if value is not None:
            if (not isinstance(value, dict) or set(value) != {'kind', 'values'} or
                    value['kind'] not in {'SCALAR', 'RANGE', 'RATIONAL', 'TOLERANCE', 'DIMENSIONS'} or
                    not isinstance(value['values'], list) or len(value['values']) != (1 if value['kind'] == 'SCALAR' else 2)):
                raise ValueError('Invalid normalized quantity schema')
            for number in value.get('values', []):
                try:
                    if not isinstance(number, str) or not Decimal(number).is_finite():
                        raise ValueError('Invalid exact numeric value')
                except InvalidOperation:
                    raise ValueError('Invalid exact numeric value') from None
        predicate = record['predicate']
        if (not isinstance(predicate, dict) or set(predicate) != {'type', 'raw_text', 'canonical'} or
                predicate['type'] not in {'SOURCE_LABEL', 'SOURCE_HEADER_CHAIN', 'UNKNOWN'} or predicate['canonical'] is not None):
            raise ValueError('Invented canonical predicate')
        if predicate['raw_text'] is not None and not isinstance(predicate['raw_text'], str):
            raise ValueError('Invalid source predicate label')
        if record['unit'] is not None:
            unit = record['unit']
            from .discovery import UNITS
            if (not isinstance(unit, dict) or set(unit) not in ({'raw', 'normalized', 'signal'}, {'raw', 'normalized', 'signal', 'context_id'}) or
                    not isinstance(unit.get('raw'), str) or UNITS.get(unit['raw'].lower()) != unit.get('normalized') or
                    unit.get('signal') not in {'INLINE', 'SUPPORTED_HEADER'}):
                raise ValueError('Invalid source unit representation')
        if record['association_status'] == 'SUPPORTED' and record['component_reference'] is None:
            raise ValueError('Supported component applicability requires an explicit source reference')
        if not isinstance(record['qualifier'], list) or not isinstance(record['conditions'], list):
            raise ValueError('Invalid qualifier or condition list')
        for item in record['qualifier'] + record['conditions']:
            if not isinstance(item, dict) or not isinstance(item.get('span'), list) or len(item['span']) != 2:
                raise ValueError('Malformed qualifier or condition')
            a, b = item['span']
            if type(a) is not int or type(b) is not int or not 0 <= a < b <= len(o['text']) or o['text'][a:b] != item['text']:
                raise ValueError('Invented qualifier or condition')
    canonical(record)  # No nonfinite JSON values.


def validate_bundle(candidates, relationships, observations):
    obs = {o['id']: o for o in observations}
    if len(obs) != len(observations):
        raise ValueError('Duplicate source observation identity')
    ids = {r['id'] for r in candidates}
    if len(ids) != len(candidates):
        raise ValueError('Duplicate semantic candidate')
    for record in candidates + relationships:
        validate_record(record, obs)
        if record['record_type'] == 'RELATIONSHIP' and (
                record['from_id'] not in ids or any(i not in ids | set(obs) for i in record['target_ids'])):
            raise ValueError('Fabricated relationship endpoint')
