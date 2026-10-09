"""Conservative requirement checks. Missing context is not invented or inherited."""
import re

from .grounding import cite, passage, safety_reason


SUBJECTS = {
    'compaction': r'\b(?:fill|backfill|soil|subgrade|embankment|compaction)\b',
    'footing_embedment': r'\b(?:footings?|foundations?|embedment)\b',
    'footing_width': r'\b(?:footings?|foundations?)\b',
    'bearing_pressure': r'\b(?:bearing|soil\s+pressure|footings?|foundations?)\b',
    'concrete_strength': r'\b(?:concrete|compressive|f\s*[\'’]\s*c)\b',
    'slab_thickness': r'\bslab\b',
}


def requirement_audit(claim, tokens):
    source = [tokens[i] for i in claim['source_token_ids'] if i in tokens]
    text, spans = passage(source)
    reasons = []
    if not source or len(source) != len(claim['source_token_ids']):
        reasons.append('MISSING_REQUIREMENT_SOURCE')
    if any(safety_reason([t]) for t in source):
        reasons.append('UNCHECKED_REQUIREMENT_CONTEXT')
    pattern = SUBJECTS.get(claim['kind'])
    if pattern and not re.search(pattern, text, re.I):
        reasons.append('REQUIREMENT_SUBJECT_UNRESOLVED')
    if pattern and not claim.get('unit'):
        reasons.append('REQUIREMENT_UNIT_UNRESOLVED')
    if re.search(r'\b(?:as\s+determined\s+by|in\s+accordance\s+with|provided\s+that|unless|except|when|where|and|or|per)\s*$', text, re.I):
        reasons.append('TRUNCATED_REQUIREMENT_CONTEXT')
    if re.search(r'\b(?:ASTM|AASHTO)\s*[A-Z]?\s*$', text, re.I):
        reasons.append('INCOMPLETE_STANDARD_REFERENCE')
    # A nearby unchecked continuation may contain a restriction. Do not join it,
    # but do not accept the preceding fragment as a complete requirement either.
    if source and not source[-1].get('table_id') and not re.search(r'[.!?;]\s*$', text):
        last = source[-1]
        a = last.get('bbox_pdf')
        if a and last.get('region_id'):
            for other in tokens.values():
                if other['token_id'] in claim['source_token_ids'] or other.get('hypothesis_role') != 'PRIMARY':
                    continue
                if any(other.get(k) != last.get(k) for k in ('document_id','page_number','region_id','engine')):
                    continue
                b = other.get('bbox_pdf')
                height = a[3]-a[1]
                if (b and height > 0 and -.1*height <= b[1]-a[3] <= .6*height
                        and abs(a[0]-b[0]) <= 2*height
                        and not re.match(r'\s*(?:\d+[.)]|[-•])\s', other['text'])):
                    reasons.append('REQUIREMENT_CONTINUATION_NOT_INCLUDED')
                    break
    return {'status': 'UNRESOLVED' if reasons else 'LITERAL_REQUIREMENT_CHECKED',
            'engineering_verified': False, 'reason_codes': sorted(set(reasons)),
            'context_citations': cite(text, spans, 0, len(text)) if text else []}
