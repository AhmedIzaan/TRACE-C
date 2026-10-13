"""Open-label deterministic discovery: observed syntax, never engineering truth."""
from decimal import Decimal
import re

from .context_schema import canonical
from .semantic_observations import validate_observations
from .semantic_schema import DiscoveryConfig, envelope

# Units describe spelling/quantity types, not a closed engineering concept list.
UNITS = {'psf': 'psf', 'psi': 'psi', 'ksi': 'ksi', 'kpa': 'kPa', 'mpa': 'MPa',
         'in': 'in', 'inch': 'in', 'inches': 'in', 'ft': 'ft', 'feet': 'ft',
         'mm': 'mm', 'cm': 'cm', 'm': 'm', 'pcf': 'pcf', '%': '%', '"': 'in',
         '″': 'in', "'": 'ft', '′': 'ft', 'kn': 'kN', 'n': 'N', 'lb': 'lb',
         'lbs': 'lb', 'kip': 'kip', 'kips': 'kip'}
UNIT = r'(?:inches|inch|psf|psi|ksi|kPa|MPa|pcf|feet|ft|in|mm|cm|kN|kips|kip|lbs|lb|N|m|%|["\'″′])(?!\w)'
NUM = r'[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?'
VALUE = re.compile(r'(?<![\w#])(?P<a>'+NUM+r')(?:(?P<f>\s*/\s*)(?P<d>\d+)|(?P<sep>\s*(?:to|–|—|-|±|[x×])\s*)(?P<b>'+NUM+r'))?(?:\s*(?P<unit>'+UNIT+r'))?', re.I)
QUALIFIER = re.compile(r'\b(?:not less than|not more than|at least|at most|minimum|maximum|min\.?|max\.?|nominal|typical|approximately|approximate|shall not|do not)\b', re.I)
CONDITION = re.compile(r'\b(?:unless|except|provided that|only if|if|when)\b[^;\n]*', re.I)
COMPONENT = re.compile(r'\b(?P<type>footing|beam|column|member|wall|slab|component)\s+(?P<id>[A-Za-z][A-Za-z0-9]*[-]?\d+[A-Za-z]?)\b', re.I)
UNFINISHED = re.compile(r'(?:\b(?:of|to|by|for|shall be|not less than|not more than|using)|[,=:])\s*$', re.I)


def decimal_text(raw):
    value = Decimal(raw.replace(',', ''))
    if abs(value.adjusted()) > 1000 or abs(value.as_tuple().exponent) > 1000 or len(value.as_tuple().digits) > 1024:
        raise ValueError('Numeric normalization exceeds bounded decimal representation')
    return format(value, 'f')


def _status(o):
    if o['state'] == 'COMPETING':
        return 'AMBIGUOUS'
    if any(c.get('review_action') == 'ABSTAIN' for c in o['citations']):
        return 'ABSTAIN'
    return 'REVIEW_REQUIRED'


def _base(o):
    return {'source': o['source'], 'provenance': {'method': o['method'],
        'upstream_id': o['upstream_id'], 'reader_provenance': o['provenance'],
        'polygon_pdf': o['polygon_pdf'], 'crop': o['crop'], 'rules_version': 'semantic-discovery-1'},
        'observation_ids': [o['id']], 'citations': o['citations'], 'raw_text': o['text'],
        'association_status': 'UNRESOLVED', 'evidence_status': _status(o),
        'unresolved_reasons': ['SEMANTIC_CANDIDATE_NOT_CONFIRMED', 'COMPONENT_ASSOCIATION_UNRESOLVED']}


def _candidate(o, match, offset, clause):
    base = _base(o)
    start, end = offset + match.start(), offset + match.end()
    raw = o['text'][start:end]
    a, b, sep, denominator = (match.group(k) for k in ('a', 'b', 'sep', 'd'))
    unit = match.group('unit')
    kind = 'SCALAR'
    values = [decimal_text(a)]
    if denominator:
        kind = 'RATIONAL'; values.append(decimal_text(denominator))
        if Decimal(denominator) == 0:
            values = []; base['unresolved_reasons'].append('ZERO_DENOMINATOR')
    elif b:
        separator = sep.strip().lower()
        kind = 'TOLERANCE' if separator == '±' else 'DIMENSIONS' if separator in ('x', '×') else 'RANGE'
        values.append(decimal_text(b))
        if kind == 'RANGE' and Decimal(values[0]) > Decimal(values[1]):
            values = []; base['unresolved_reasons'].append('REVERSED_RANGE')
    prefix = clause[:match.start()]
    # An explicit source label is retained verbatim; no invented canonical predicate.
    label = prefix.strip(' \n\t:=,') or None
    qualifiers = [{'text': q.group(), 'kind': ('MINIMUM' if q.group().lower() in {'minimum', 'min', 'at least', 'not less than'} else
                  'MAXIMUM' if q.group().lower() in {'maximum', 'max', 'at most', 'not more than'} else
                  'NEGATION' if q.group().lower() in {'shall not', 'do not'} else q.group().upper()),
                  'span': [offset+q.start(), offset+q.end()],
                   'association_status': 'SUPPORTED_LOCAL_SYNTAX'} for q in QUALIFIER.finditer(prefix)]
    conditions = [{'text': c.group(), 'span': [c.start(), c.end()],
                   'scope': 'SOURCE_CLAUSE' if offset <= c.start() < offset+len(clause) else 'OBSERVATION_SCOPE_UNRESOLVED',
                   'association_status': 'UNRESOLVED'} for c in CONDITION.finditer(o['text'])]
    refs = list(COMPONENT.finditer(clause))
    component = None
    scoped_ref = len(refs) == 1 and (not clause[:refs[0].start()].strip() or
        re.fullmatch(r'\s*\d+[.)]\s*', clause[:refs[0].start()]) or
        re.search(r'\bfor\s*$', clause[:refs[0].start()], re.I))
    if scoped_ref:
        component = {'raw': refs[0].group(), 'identifier_text': refs[0].group('id'),
                     'kind_text': refs[0].group('type'), 'signal': 'EXPLICIT_SOURCE_MENTION'}
        base['association_status'] = 'REVIEW' if o['state'] in {'REVIEW', 'UNRESOLVED', 'COMPETING'} else 'SUPPORTED'
        base['unresolved_reasons'].remove('COMPONENT_ASSOCIATION_UNRESOLVED')
    elif len(refs) > 1:
        base['association_status'] = 'COMPETING'
        base['unresolved_reasons'].append('MULTIPLE_COMPONENT_MENTIONS')
    scope = re.match(r'\s*(All\s+[A-Za-z][A-Za-z -]{0,40}?)(?=\s+(?:shall|must|minimum|maximum)|\s*:)', clause, re.I)
    if scope and not refs:
        component = {'raw': scope.group(1), 'identifier_text': None, 'kind_text': None,
                     'signal': 'EXPLICIT_QUANTIFIED_SCOPE'}
        base['association_status'] = 'REVIEW' if o['state'] in {'REVIEW', 'UNRESOLVED', 'COMPETING'} else 'SUPPORTED'
        base['unresolved_reasons'].remove('COMPONENT_ASSOCIATION_UNRESOLVED')
    if unit is None:
        base['unresolved_reasons'].append('EXPLICIT_UNIT_MISSING')
    # Compound feet/inches and rates must not be collapsed into independent scalars.
    tail = clause[match.end():]
    compound = re.search(r'''\d\s*['′]\s*-\s*\d\s*["″]''', clause)
    split_range = re.search(NUM+r'\s*'+UNIT+r'\s+(?:to|[-–])\s*'+NUM+r'\s*'+UNIT, clause, re.I)
    if compound or split_range or (unit in ("'", '′', 'ft', 'feet') and re.match(r'\s*-?\s*\d+\s*["″]', tail)) or re.match(r'\s*/\s*'+UNIT, tail, re.I):
        values = []; base['unresolved_reasons'].append('COMPOUND_QUANTITY_UNRESOLVED')
    if not label:
        base['unresolved_reasons'].append('PREDICATE_UNRESOLVED')
    if o['method'] == 'GEMINI_PROPOSAL':
        base['unresolved_reasons'].append('UNVERIFIED_VISUAL_READING')
    base.update(subject=component['raw'] if component else None,
        predicate={'type': 'SOURCE_LABEL' if label else 'UNKNOWN', 'raw_text': label, 'canonical': None},
        raw_value=raw, normalized_value={'kind': kind, 'values': values} if values else None,
        unit={'raw': unit, 'normalized': UNITS[unit.lower()], 'signal': 'INLINE'} if unit else None,
        qualifier=qualifiers, conditions=conditions, component_reference=component, span=[start, end])
    return base


def _inherit_cell(base, o):
    context = o.get('context')
    if not context or context['object']['kind'] != 'CELL':
        return base
    links, objects = context['links'], context['objects']
    headers = [r for r in links if r['kind'] == 'HEADER_TO_CELL' and r['from_id'] == o['upstream_id']]
    rows = [r for r in links if r['kind'] == 'ROW_IDENTIFIER' and r['from_id'] == o['upstream_id']]
    used = []
    if len(headers) == 1 and headers[0]['state'] == 'SUPPORTED':
        used.append(headers[0])
        texts = [objects[i]['data']['text'] for i in headers[0]['target_ids']]
        base['predicate'] = {'type': 'SOURCE_HEADER_CHAIN', 'raw_text': ' / '.join(texts), 'canonical': None}
        base['unresolved_reasons'] = [r for r in base['unresolved_reasons'] if r != 'PREDICATE_UNRESOLVED']
        units = [(m.group(), i) for i in headers[0]['target_ids'] for m in re.finditer(r'(?<!\w)'+UNIT, objects[i]['data']['text'], re.I)]
        if base['unit'] is None and len(units) == 1:
            u, header_id = units[0]
            base['unit'] = {'raw': u, 'normalized': UNITS[u.lower()], 'signal': 'SUPPORTED_HEADER', 'context_id': header_id}
            base['unresolved_reasons'].remove('EXPLICIT_UNIT_MISSING')
    else:
        base['unresolved_reasons'].append('TABLE_HEADER_UNRESOLVED')
    if len(rows) == 1 and rows[0]['state'] == 'SUPPORTED' and len(rows[0]['target_ids']) == 1:
        used.append(rows[0]); target = rows[0]['target_ids'][0]; text = objects[target]['data']['text']
        base['subject'] = text
        base['component_reference'] = {'raw': text, 'identifier_text': text, 'kind_text': None,
                                      'signal': 'SUPPORTED_SCHEDULE_ROW', 'context_id': target}
        base['association_status'] = 'SUPPORTED'
        base['unresolved_reasons'] = [r for r in base['unresolved_reasons'] if r != 'COMPONENT_ASSOCIATION_UNRESOLVED']
    else:
        base['unresolved_reasons'].append('TABLE_ROW_ASSOCIATION_UNRESOLVED')
    base['citations'] = list({canonical(c): c for r in used for c in r['citations']}.values()) + o['citations']
    # Full authoritative context links are kept for audit; trust is not upgraded.
    base['provenance']['context_relationship_ids'] = [r['id'] for r in used]
    return base


def discover(observations, config=None):
    config = config or DiscoveryConfig()
    validate_observations(observations)
    if len(observations) > config.max_observations:
        raise ValueError('Semantic observation budget exceeded; no completeness claim')
    records = {}
    for o in sorted(observations, key=lambda o: o['id']):
        text = o['text']
        if len(text) > config.max_text_chars:
            raise ValueError('Semantic text budget exceeded')
        # Preserve source line boundaries unless explicit unfinished syntax supports
        # continuation. Do not label a quantity using unrelated earlier lines.
        boundaries = [0]
        for separator in re.finditer(r'[;\n]', text):
            previous = text[boundaries[-1]:separator.start()]
            if separator.group() == ';' or not UNFINISHED.search(previous):
                boundaries.extend([separator.start(), separator.end()])
        boundaries.append(len(text))
        windows = [(a,b) for a,b in zip(boundaries[::2],boundaries[1::2])] if len(boundaries) % 2 == 0 else []
        # Boundaries are pairs of contiguous source spans; no text reconstruction.
        for left, right in windows:
            for part in re.finditer(r'.+?(?:[.!?](?=\s+[A-Z]|$)|$)', text[left:right], re.S):
                clause = part.group(); offset = left+part.start()
                matches = list(VALUE.finditer(clause))
                for m in matches:
                    # Never normalize a numeric substring inside a malformed grouped
                    # number, dotted reference, unsupported fraction or unit suffix.
                    before, after = clause[:m.start()], clause[m.end():]
                    if (re.search(r'\d[,.]$', before) or re.search(r'\d\s*/\s*$', before) or
                            re.match(r'[,.]\d|\w', after)):
                        continue
                    # Note ordinals, sheet/member IDs and revision markers aren't quantities.
                    if re.match(r'^\s*\d+[.)]\s', clause) and m.start() == len(clause)-len(clause.lstrip()):
                        continue
                    if any(r.start() <= m.start() < r.end() for r in COMPONENT.finditer(clause)):
                        continue
                    reference_spans = list(re.finditer(r'\b(?:detail|sheet|page|revision|rev)\s+[A-Za-z0-9][A-Za-z0-9.-]*', clause, re.I))
                    if any(r.start() <= m.start() < r.end() for r in reference_spans):
                        continue
                    if re.search(r'\b(?:detail|sheet|page|revision|rev)\s*$', clause[:m.start()], re.I) or re.search(r'\bS[-.]$', clause[:m.start()], re.I):
                        continue
                    if m.group('unit') is None and not re.search(r'[A-Za-z]|[:=]', clause[:m.start()]):
                        # Open labels with explicit syntax, or pure schedule numeric cells.
                        if not o.get('context') or o['context']['object']['kind'] != 'CELL':
                            continue
                    base = _inherit_cell(_candidate(o, m, offset, clause), o)
                    record = envelope('CANDIDATE', base); records[record['id']] = record
                if not matches and ':' in clause and re.search(r'[A-Za-z]', clause.split(':', 1)[1]):
                    label, value = clause.split(':', 1); start = offset+len(label)+1
                    end = left+part.end()
                    while start < end and text[start].isspace(): start += 1
                    if start < end:
                        base = _base(o); base.update(subject=None,
                            predicate={'type': 'SOURCE_LABEL', 'raw_text': label.strip(), 'canonical': None},
                            raw_value=text[start:end], normalized_value=None, unit=None, qualifier=[], conditions=[],
                            component_reference=None, span=[start, end])
                        base['unresolved_reasons'].append('NONNUMERIC_SPECIFICATION_UNNORMALIZED')
                        record = envelope('CANDIDATE', base); records[record['id']] = record
        if len(records) > config.max_candidates:
            raise ValueError('Semantic candidate budget exceeded')
    return [records[k] for k in sorted(records)]
