"""Conservative deterministic layout relationships over immutable observations.

This module never generates evidence candidates or invokes evidence verification.
Table coordinates are existing source-bound assignments, not inferred grid lines.
"""
from collections import defaultdict
from decimal import Decimal
import re

from ..evidence.grounding import cite, passage, safety_reason
from .context_schema import AssemblyConfig, ContextObject, Kind, Link, Relationship, State


SOURCE_FIELDS = ('project_id', 'document_id', 'document_name', 'document_sha256',
                 'source_path', 'page_number', 'coordinate_frame')
NUMBER = r'(?<![\w.#])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\w|\.\d)'
UNITS = {'psf': 'psf', 'psi': 'psi', 'ksi': 'ksi', 'kpa': 'kPa', 'mpa': 'MPa',
         'in': 'in', 'inch': 'in', 'inches': 'in', 'ft': 'ft', 'feet': 'ft',
         'mm': 'mm', 'cm': 'cm', 'm': 'm', 'pcf': 'pcf', '%': '%', '"': 'in', "'": 'ft'}
UNIT_PATTERN = r'''(?:inches|inch|psf|psi|ksi|kPa|MPa|pcf|feet|ft|in|mm|cm|m|%|["'])(?![\w])'''
INLINE = re.compile('(' + NUMBER + r')\s*(' + UNIT_PATTERN + ')', re.I)
MARKER = re.compile(r'^\s*(\d+[.)]|[•●-])\s+')
HEADING = re.compile(r'^(?:[A-Z][A-Z /&-]{3,50}(?:NOTES|CRITERIA)|GENERAL NOTES|STRUCTURAL NOTES):?$')
PENDING = re.compile(r'(?:\b(?:of|to|by|for|shall be|not less than|as determined by|provided that)|[,=:])\s*$', re.I)
QUALIFIER = re.compile(r'\b(?:not less than|not more than|minimum|maximum|typical|nominal|approximately|approximate|unless|except|only if|provided that|shall not|do not|if|when)\b', re.I)
HEADER = re.compile(r'\b(?:depth|width|length|height|bearing|pressure|strength|grade|size|dimensions|load|reinforcement|footing|member|column|beam|id|basic|maximum|minimum|allowable|concrete)\b', re.I)
ROW_LABEL = re.compile(r'(?:[A-Za-z]+[- ]?\d+[A-Za-z]?|SPREAD FOOTING|CONTINUOUS FOOTING)(?:\s+Note\s+\d+)?\s*[*†‡]?', re.I)


def box(tokens):
    points = [p for t in tokens for p in t['polygon_pdf']]
    return [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]


def reading_state(tokens):
    # Per-reading gates are reused. Multi-line/cell relationships have their own
    # explicit layout criteria and do not bypass verify_claim's stricter gate.
    return State.REVIEW if any(safety_reason([t]) for t in tokens) else State.OBSERVED


def reader_key(token):
    return tuple(token.get(k) for k in ('source','engine','engine_version','model_name','model_version'))


class Builder:
    def __init__(self, tokens):
        self.tokens = {t['token_id']: t for t in tokens}
        self.records = {}

    def citations(self, tokens):
        result = []
        for t in {t['token_id']: t for t in tokens}.values():
            text, spans = passage([t])
            result.extend({**c, 'raw_token_text': t['text'],
                           **{k: t[k] for k in SOURCE_FIELDS},
                           'comparison_id': t.get('comparison_id'),
                           'hypothesis_role': t['hypothesis_role'], 'render_id':t.get('render_id'),
                           'native_unclipped_polygon_pdf':t.get('native_unclipped_polygon_pdf')}
                          for c in cite(text, spans, 0, len(text)))
        return tuple(result)

    def object(self, kind, tokens, data, state=None, reasons=()):
        if not tokens:
            raise ValueError('Context objects require source observations')
        record = ContextObject(kind, state or reading_state(tokens),
            {k: tokens[0][k] for k in SOURCE_FIELDS}, self.citations(tokens), data, tuple(reasons)).to_dict()
        self.records[record['id']] = record
        return record

    def relation(self, kind, origin, targets, tokens, *, reason=None, competing=False, data=None):
        if not reason and any(o['state'] in ('UNRESOLVED', 'COMPETING') for o in [origin]+targets):
            reason = 'COMPONENT_CONTEXT_UNRESOLVED'
        state = State.COMPETING if competing else State.UNRESOLVED if reason else (
            State.REVIEW if reading_state(tokens) == State.REVIEW or any(
                o['state'] == State.REVIEW for o in [origin]+targets) else State.SUPPORTED)
        reasons = [reason] if reason else ['SOURCE_READING_REQUIRES_REVIEW'] if state == State.REVIEW else []
        record = Relationship(kind, state, {k: tokens[0][k] for k in SOURCE_FIELDS},
            self.citations(tokens), origin['id'], tuple(t['id'] for t in targets),
            data or {}, tuple(reasons)).to_dict()
        self.records[record['id']] = record
        return record


def _lines(b, tokens, native_lines):
    lines, recovered = [], set()
    for detail in native_lines:
        t = b.tokens[detail['token_id']]
        recovered.add(t['token_id'])
        if t.get('table_id'):
            continue
        lines.append((b.object(Kind.LINE, [t], {'text': detail['text'],
            'bbox_pdf': detail['bbox_pdf'], 'native_line': detail,
            'paragraph_anchor': t['token_id']}, State.REVIEW if detail.get('clipped') else None,
            ['SOURCE_LINE_CLIPPED'] if detail.get('clipped') else ()), [t]))
    groups = defaultdict(list)
    for t in tokens:
        if t['token_id'] in recovered or t.get('table_id') or t.get('hypothesis_role') != 'PRIMARY':
            continue
        # Missing line identity means an isolated observation, not a made-up line.
        groups[(reader_key(t), t.get('region_id'), t.get('line_id') or t['token_id'])].append(t)
    for _, group in sorted(groups.items(), key=lambda x: str(x[0])):
        group.sort(key=lambda t: (box([t])[0], t['token_id']))
        text, _ = passage(group)
        bounds = [box([t]) for t in group]
        contiguous = all(0 <= right[0] - left[2] <= max(18, 2 * (left[3]-left[1]))
                         and abs(left[1]-right[1]) <= .5 * min(left[3]-left[1], right[3]-right[1])
                         for left, right in zip(bounds, bounds[1:]))
        if not contiguous:
            for t in group:
                lines.append((b.object(Kind.LINE, [t], {'text': t['text'], 'bbox_pdf': box([t]),
                    'paragraph_anchor': None}, State.UNRESOLVED, ['LINE_GEOMETRY_AMBIGUOUS']), [t]))
        else:
            lines.append((b.object(Kind.LINE, group, {'text': text, 'bbox_pdf': box(group),
                'paragraph_anchor': None}), group))
    def order(item):
        obj, ts = item
        native = obj['data'].get('native_line')
        bounds = box(ts) if native else obj['data']['bbox_pdf']
        return (bounds[1], bounds[0], ts[0]['token_id'] if native else '',
                native['source_block_line_index'] if native else 0, obj['id'])
    return sorted(lines, key=order)


def _continuation(left, right):
    a, at = left
    b, bt = right
    text, following = a['data']['text'], b['data']['text']
    if HEADING.fullmatch(text) or HEADING.fullmatch(following) or MARKER.match(following):
        return False
    if a['state'] == 'UNRESOLVED' or b['state'] == 'UNRESOLVED' or re.search(r'[.!?;]\s*$', text):
        return False
    anchor = a['data']['paragraph_anchor']
    if anchor and anchor == b['data']['paragraph_anchor']:
        # A PDF block is a storage group, not a paragraph: separate table
        # cells can share it. Require progress perpendicular to the reading axis.
        def line_polygon(obj):
            detail=obj['data']['native_line']
            if detail.get('polygon_pdf'):
                return detail['polygon_pdf']
            x,y,z,w=detail['bbox_pdf']
            return [(x,y),(z,y),(z,w),(x,w)]
        ap=line_polygon(a)
        bp=line_polygon(b)
        dx,dy=ap[1][0]-ap[0][0],ap[1][1]-ap[0][1]
        length=(dx*dx+dy*dy)**.5
        if not length:
            return False
        u=(dx/length,dy/length)
        v=(-u[1],u[0])
        def projected(poly,axis):
            values=[p[0]*axis[0]+p[1]*axis[1] for p in poly]
            return min(values),max(values)
        ax,bx=projected(ap,u),projected(bp,u)
        ay,by=projected(ap,v),projected(bp,v)
        h=min(ay[1]-ay[0],by[1]-by[0])
        identifier=lambda t: bool(re.fullmatch(r'[A-Z]{1,6}[-.]?\d+(?:[-.]\d+)?',t.strip(),re.I))
        numeric=lambda t: bool(re.fullmatch(r'\s*'+NUMBER+r'(?:\s*'+UNIT_PATTERN+r')?\s*[*†‡]?\s*',t,re.I))
        return (b['data']['native_line']['source_block_line_index'] == a['data']['native_line']['source_block_line_index']+1
            and h>0 and -.1*h <= by[0]-ay[1] <= .8*h
            and abs(ax[0]-bx[0])<=max(18,1.5*h)
            and not (numeric(text) and numeric(following))
            and not (identifier(text) or identifier(following)))
    x, y = a['data']['bbox_pdf'], b['data']['bbox_pdf']
    h = min(x[3]-x[1], y[3]-y[1])
    geometry = -.1*h <= y[1]-x[3] <= .8*h and abs(x[0]-y[0]) <= 18
    if not geometry:
        return False
    same_reader_region = (reader_key(at[0]), at[0].get('region_id')) == (reader_key(bt[0]), bt[0].get('region_id'))
    explicit_complement = re.match(r'^(?:(?:not\s+)?(?:less|more)\s+than\s+)?'+NUMBER+r'\s*'+UNIT_PATTERN, following, re.I)
    standard_complement = re.search(r'\bas determined by\s*$', text, re.I) and re.match(r'^ASTM\s+[A-Z]?\s*\d', following)
    conditional_complement = text.rstrip().endswith(',') and re.match(r'^(?:if|when|unless|except|provided that)\b', following, re.I)
    return bool(same_reader_region and at[0].get('region_id') and PENDING.search(text)
                and (explicit_complement or standard_complement or conditional_complement))


def _notes(b, lines, config):
    groups = []
    for line in lines:
        if groups and len(groups[-1]) < config.max_note_lines and _continuation(groups[-1][-1], line):
            groups[-1].append(line)
        else:
            limited = bool(groups and len(groups[-1]) >= config.max_note_lines and _continuation(groups[-1][-1], line))
            shared_native=bool(groups and line[0]['data'].get('paragraph_anchor') and
                groups[-1][-1][0]['data'].get('paragraph_anchor')==line[0]['data']['paragraph_anchor'])
            if groups and (PENDING.search(groups[-1][-1][0]['data']['text']) or limited or shared_native):
                prev, pt = groups[-1][-1]
                b.relation(Link.CONTINUES, prev, [line[0]], pt + line[1],
                    reason='NOTE_LINE_LIMIT' if limited else 'CONTINUATION_NOT_SOURCE_SUPPORTED')
            groups.append([line])
    blocks = []
    for group in groups:
        texts = [l['data']['text'] for l, _ in group]
        tokens = list({t['token_id']: t for _, ts in group for t in ts}.values())
        kind = Kind.SECTION if len(group) == 1 and HEADING.fullmatch(texts[0]) else Kind.NOTE_BLOCK
        block = b.object(kind, tokens, {'text': '\n'.join(texts), 'lines': [l['id'] for l, _ in group],
            'source_line_boundaries_preserved': all('native_line' in l['data'] or ts[0].get('line_id') for l, ts in group),
            'marker': MARKER.match(texts[0]).group(1) if MARKER.match(texts[0]) else None,
            'qualifications': [m.group() for text in texts for m in QUALIFIER.finditer(text)]})
        blocks.append((block, tokens))
        for l, ts in group:
            b.relation(Link.CONTAINS, block, [l], ts)
        for (a, ats), (c, cts) in zip(group, group[1:]):
            b.relation(Link.CONTINUES, a, [c], ats + cts, data={'signal': 'SOURCE_BLOCK_OR_EXPLICIT_UNFINISHED_SYNTAX'})
        for text in texts:
            if QUALIFIER.search(text):
                condition = b.object(Kind.CONDITION, tokens, {'text': text, 'scope': 'NOTE_BLOCK',
                    'negation_exception_and_qualification_preserved': True})
                b.relation(Link.CONDITION_APPLIES, condition, [block], tokens,
                    data={'scope': 'NOTE_BLOCK', 'signal': 'CONSTITUENT_LINE_ONLY'})
    section = None
    for block, tokens in blocks:
        if block['kind'] == Kind.SECTION:
            section = (block, tokens)
        elif section:
            shared_block = ({t['token_id'] for t in tokens} == {t['token_id'] for t in section[1]}
                            and all(t['source'] == 'NATIVE_PDF_TEXT' for t in tokens))
            b.relation(Link.CONTAINS, section[0], [block], section[1]+tokens,
                reason=None if shared_block else 'SECTION_SCOPE_NOT_SOURCE_SUPPORTED',
                data={'scope':'SECTION', 'signal':'ORIGINAL_NATIVE_BLOCK' if shared_block else None})
    return blocks


def _quantities(b, parent, tokens, text, *, header=None, header_tokens=()):
    compound = bool(re.search(r'''\d\s*['"]\s*[- ]\s*\d|\d\s*[-/]\s*\d|\d\s+x\s+\d''', text, re.I)
        or re.search(UNIT_PATTERN+r'\s*/\s*'+UNIT_PATTERN, text, re.I))
    matches = list(INLINE.finditer(text))
    if not matches and parent['kind'] == 'CELL':
        m = re.fullmatch(r'\s*(' + NUMBER + r')\s*[*†‡]?\s*', text)
        if m:
            matches = [m]
    if not matches and parent['kind'] == 'LINE' and HEADER.search(text):
        numbers = list(re.finditer('('+NUMBER+')', text))
        if len(numbers) == 1:
            matches = numbers
    for m in matches:
        raw = m.group(1)
        quantity = b.object(Kind.QUANTITY, tokens, {'source_string': m.group(),
            'raw_value': raw, 'normalized_value': None if compound else format(Decimal(raw.replace(',', '')), 'f'),
            'character_start': m.start(), 'character_end': m.end(), 'parent_id': parent['id'],
            'character_span_basis': 'PARENT_TEXT',
            'qualifier_observations': [{'text':q.group(), 'character_start':q.start(),
                'character_end':q.end(), 'association_state':'UNRESOLVED'} for q in QUALIFIER.finditer(text)],
            'normalization': 'DECIMAL_AND_UNIT_ALIAS_ONLY_NO_CONVERSION'},
            State.UNRESOLVED if compound else State(parent['state']) if parent['state'] in ('REVIEW','UNRESOLVED','COMPETING') else None,
            ['COMPOUND_OR_RANGE_QUANTITY_UNRESOLVED'] if compound else ())
        b.relation(Link.CONTAINS, parent, [quantity], tokens)
        unit_text = m.group(2) if m.lastindex == 2 else None
        observed_units = list(re.finditer(r'(?<!\w)' + UNIT_PATTERN, header['data']['text'], re.I)) if header else []
        if unit_text:
            unit_tokens, unit_parent = tokens, parent
        elif len(observed_units) == 1:
            unit_text, unit_tokens, unit_parent = observed_units[0].group(), list(header_tokens), header
        else:
            b.relation(Link.QUANTITY_TO_UNIT, quantity, [], tokens, reason='EXPLICIT_UNIT_MISSING_OR_AMBIGUOUS')
            continue
        unit = b.object(Kind.UNIT, unit_tokens, {'source_string': unit_text,
            'normalized_unit': UNITS[unit_text.lower()], 'parent_id': unit_parent['id']},
            State(unit_parent['state']) if unit_parent['state'] in ('REVIEW','UNRESOLVED','COMPETING') else None)
        b.relation(Link.QUANTITY_TO_UNIT, quantity, [unit], tokens + list(unit_tokens),
            data={'signal': 'INLINE' if unit_parent == parent else 'SUPPORTED_COLUMN_HEADER',
                  'header_inheritance': unit_parent['id'] if unit_parent != parent else None})


def _tables(b, tokens, config):
    groups = defaultdict(list)
    for t in tokens:
        if t.get('table_id') and t.get('hypothesis_role') == 'PRIMARY':
            groups[(reader_key(t), t.get('region_id'), t['table_id'])].append(t)
    tables = []
    for (_, _, table_id), group in sorted(groups.items(), key=lambda x: str(x[0])):
        table = b.object(Kind.TABLE, group, {'table_id': table_id,
            'topology_basis': 'HASH_BOUND_TOKEN_CELL_ASSIGNMENTS',
            'text_content_evidence': [t['token_id'] for t in group],
            'topology_evidence': [{k: t[k] for k in ('token_id', 'table_row_index',
                'table_column_index', 'table_row_span', 'table_column_span')} for t in group]})
        cells = defaultdict(list)
        for t in group:
            cells[(t['table_row_index'], t['table_column_index'], t['table_row_span'], t['table_column_span'])].append(t)
        if len(cells) > config.max_table_cells:
            b.relation(Link.CONTAINS, table, [], group, reason='TABLE_CELL_LIMIT')
            continue
        objects = []
        for (r, c, rs, cs), ts in sorted(cells.items()):
            ts.sort(key=lambda t: (box([t])[1], box([t])[0], t['token_id']))
            text, _ = passage(ts)
            obj = b.object(Kind.CELL, ts, {'text': text, 'row': r, 'column': c,
                'row_span': rs, 'column_span': cs, 'table_id': table_id, 'bbox_pdf': box(ts)})
            objects.append((obj, ts))
            b.relation(Link.CONTAINS, table, [obj], ts)
        tables.append((table, objects, group))
        for axis, kind in (('row', Kind.ROW), ('column', Kind.COLUMN)):
            for index in sorted({obj['data'][axis] for obj, _ in objects}):
                peers = [(obj, ts) for obj, ts in objects if obj['data'][axis] == index]
                ts = [t for _, members in peers for t in members]
                axis_obj = b.object(kind, ts, {'table_id': table_id, 'index': index, 'table_context_id': table['id']})
                b.relation(Link.CONTAINS, table, [axis_obj], ts)
                for obj, members in peers:
                    b.relation(Link.CONTAINS, axis_obj, [obj], members)
        values = [(obj, ts) for obj, ts in objects if re.fullmatch(r'\s*' + NUMBER + r'\s*(?:' + UNIT_PATTERN + r')?\s*[*†‡]?\s*', obj['data']['text'], re.I)]
        first_data = min((o['data']['row'] for o, _ in values), default=None)
        for value, ts in values:
            v = value['data']
            headers = [(o, hs) for o, hs in objects if first_data is not None
                and o['data']['row'] + o['data']['row_span'] <= first_data
                and o['data']['column'] <= v['column']
                and o['data']['column'] + o['data']['column_span'] >= v['column'] + v['column_span']
                and (HEADER.search(o['data']['text']) or re.fullmatch(r'\s*\(?'+UNIT_PATTERN+r'\)?\s*', o['data']['text'], re.I))
                and not re.search(r'\b(?:schedule|table)\b|[*†‡]', o['data']['text'], re.I)]
            headers.sort(key=lambda x: (x[0]['data']['row'], x[0]['data']['column']))
            # Inheritance requires a nested chain: no overlapping competitors,
            # unexplained intervening rows, or data-row header borrowing.
            nested = (bool(headers) and headers[-1][0]['data']['column_span'] == v['column_span']
                and headers[-1][0]['data']['row']+headers[-1][0]['data']['row_span'] == first_data
                and any(HEADER.search(h['data']['text']) for h, _ in headers))
            for (a, _), (c, _) in zip(headers, headers[1:]):
                ad, cd = a['data'], c['data']
                nested &= ad['row'] + ad['row_span'] == cd['row'] and ad['column'] <= cd['column'] and ad['column']+ad['column_span'] >= cd['column']+cd['column_span']
            occupied = [(o, os) for o, os in objects if o != value and
                o['data']['row'] < v['row']+v['row_span'] and o['data']['row']+o['data']['row_span'] > v['row'] and
                o['data']['column'] < v['column']+v['column_span'] and o['data']['column']+o['data']['column_span'] > v['column']]
            nested &= not occupied and v['row_span'] == 1 and all(
                h['data']['bbox_pdf'][3] <= v['bbox_pdf'][1]+2 for h, _ in headers)
            header_tokens = [t for _, hs in headers for t in hs]
            b.relation(Link.HEADER_TO_CELL, value, [h for h, _ in headers], ts + header_tokens + [t for _, os in occupied for t in os],
                reason=None if nested else 'HEADER_INHERITANCE_UNRESOLVED', competing=bool(occupied),
                data={'inheritance_chain': [h['id'] for h, _ in headers], 'topology_evidence': table['id'],
                      'competing_cell_ids':[o['id'] for o, _ in occupied]})
            row_labels = [(o, ls) for o, ls in objects if o['data']['row'] == v['row']
                and o['data']['column'] == 0 and o['data']['column_span'] == 1
                and ROW_LABEL.fullmatch(o['data']['text'])]
            b.relation(Link.ROW_IDENTIFIER, value, [o for o, _ in row_labels], ts + [t for _, ls in row_labels for t in ls],
                reason=None if len(row_labels) == 1 else 'ROW_IDENTIFIER_UNRESOLVED')
            unit_headers = [(h, hs) for h, hs in headers if re.search(r'(?<!\w)'+UNIT_PATTERN, h['data']['text'], re.I)]
            selected = unit_headers[0] if nested and len(unit_headers) == 1 else None
            _quantities(b, value, ts, v['text'], header=selected[0] if selected else None,
                header_tokens=selected[1] if selected else ())
        # Conflicting/multiple values within a cell remain unchosen.
        for obj, ts in objects:
            if len(re.findall(NUMBER, obj['data']['text'])) > 1:
                b.relation(Link.HEADER_TO_CELL, obj, [], ts, reason='MULTIPLE_VALUES_OR_NONSCALAR_CELL', competing=True,
                    data={'observed_number_strings':re.findall(NUMBER,obj['data']['text']), 'no_value_selected':True})
    return tables


def _footnotes(b, tables, blocks):
    definitions = []
    for obj, ts in blocks + [(o, ts) for _, cells, _ in tables for o, ts in cells]:
        text = obj['data']['text']
        m = re.match(r'^\s*([*†‡]|\d+[.)])\s+(.+)', text, re.S)
        if m:
            marker = m.group(1).rstrip('.)')
            note = b.object(Kind.FOOTNOTE, ts, {'marker': marker, 'text': text,
                'definition_object': obj['id']})
            definitions.append((note, ts, obj))
    for table, cells, group in tables:
        columns = max(o['data']['column']+o['data']['column_span'] for o, _ in cells)
        for cell, ts in cells:
            text = cell['data']['text']
            markers = re.findall(r'[*†‡]|\b[Nn]ote\s+(\d+)\b', text)
            symbols = re.findall(r'[*†‡]', text)
            markers = symbols + [m for m in markers if m]
            for marker in sorted(set(markers)):
                if re.match(r'^\s*' + re.escape(marker) + r'\s+', text):
                    continue  # definition, not a reference
                matches = []
                for note, nts, original in definitions:
                    if note['data']['marker'] != marker or any(reader_key(t) != reader_key(ts[0]) for t in nts):
                        continue
                    same_table = all(t.get('table_id') == table['data']['table_id']
                        and t.get('region_id') == ts[0].get('region_id') for t in nts)
                    one_table_region = (len([g for _, _, g in tables if g[0].get('region_id') == ts[0].get('region_id')]) == 1
                        and ts[0].get('region_id') is not None and all(t.get('region_id') == ts[0].get('region_id') for t in nts))
                    below = box(nts)[1] >= box(group)[3] and box(nts)[0] >= box(group)[0]-4 and box(nts)[2] <= box(group)[2]+4
                    if same_table or (one_table_region and below):
                        matches.append((note, nts))
                complete = len(matches) == 1 and bool(re.search(r'[.!?]\s*$', matches[0][0]['data']['text']))
                scope = 'UNRESOLVED'
                if cell['data']['column'] == 0 and cell['data']['column_span'] == columns and re.search(r'\b(table|schedule)\b', text, re.I):
                    scope = 'TABLE'
                elif cell['data']['column'] == 0 and cell['data']['column_span'] == 1 and ROW_LABEL.fullmatch(text):
                    scope = 'ROW'
                elif re.fullmatch(r'\s*'+NUMBER+r'\s*(?:'+UNIT_PATTERN+r')?\s*[*†‡]\s*', text, re.I):
                    scope = 'CELL'
                complete &= scope != 'UNRESOLVED'
                b.relation(Link.FOOTNOTE_APPLIES, cell, [n for n, _ in matches],
                    ts + [t for _, ns in matches for t in ns],
                    reason=None if complete else 'FOOTNOTE_SCOPE_UNRESOLVED' if scope == 'UNRESOLVED'
                        else 'FOOTNOTE_REFERENCE_UNRESOLVED', competing=len(matches)>1,
                    data={'scope': scope, 'marker': marker, 'applies_to': table['id'] if scope == 'TABLE' else
                          {'table_id': table['data']['table_id'], 'row': cell['data']['row']} if scope == 'ROW' else cell['id'],
                          'global_propagation': False})
                if complete:
                    note, nts = matches[0]
                    if QUALIFIER.search(note['data']['text']):
                        condition = b.object(Kind.CONDITION, nts, {'text':note['data']['text'],
                            'scope':scope, 'footnote_id':note['id']})
                        target = table if scope == 'TABLE' else cell
                        if scope == 'ROW':
                            target = next(r for r in b.records.values() if r['kind'] == Kind.ROW
                                and r['data']['table_context_id'] == table['id'] and r['data']['index'] == cell['data']['row'])
                        b.relation(Link.CONDITION_APPLIES, condition, [target], nts+ts,
                            data={'scope':scope, 'signal':'EXPLICIT_FOOTNOTE_REFERENCE'})
    referenced = {target for r in b.records.values() if r['kind'] == Link.FOOTNOTE_APPLIES for target in r.get('target_ids', [])}
    for note, ts, _ in definitions:
        if note['id'] not in referenced:
            b.relation(Link.FOOTNOTE_APPLIES, note, [], ts, reason='NO_EXPLICIT_SCOPED_REFERENCE')


def assemble_page(tokens, *, native_lines=(), config=None):
    config = config or AssemblyConfig()
    tokens = list(tokens)
    if len(tokens) > config.max_tokens_per_page:
        raise ValueError('Context token budget exceeded; page remains incomplete')
    if not tokens:
        return []
    if len({t['token_id'] for t in tokens}) != len(tokens):
        raise ValueError('Duplicate context source token')
    identity = {tuple(t[k] for k in SOURCE_FIELDS) for t in tokens}
    if len(identity) != 1 or any(t['role'] != 'structural' or t['coordinate_frame'] != 'ROTATED_PAGE_POINTS' for t in tokens):
        raise ValueError('Context requires one structural source page in rotated points')
    tokens.sort(key=lambda t: (box([t])[1], box([t])[0], t['token_id']))
    b = Builder(tokens)
    lines = _lines(b, tokens, native_lines)
    blocks = _notes(b, lines, config)
    for line, ts in lines:
        _quantities(b, line, ts, line['data']['text'])
        if any(t.get('region_type') == 'TABLE_OR_SCHEDULE' and not t.get('table_id') for t in ts):
            b.relation(Link.HEADER_TO_CELL, line, [], ts, reason='TABLE_TOPOLOGY_UNAVAILABLE')
    tables = _tables(b, tokens, config)
    _footnotes(b, tables, blocks)
    return [b.records[k] for k in sorted(b.records)]
