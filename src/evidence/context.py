"""Source-cited applicability observations; never choose governing conditions."""
import re

from .grounding import cite, passage


def requirement_context(claim, tokens):
    from .applicability import bearing_context
    if claim['kind'] == 'bearing_pressure':
        return bearing_context(claim, tokens)
    source = [tokens[i] for i in claim['source_token_ids']]
    text, spans = passage(source)
    header_observations = bearing_context(claim, tokens)
    context = {'schema_version': 1, 'status': 'UNRESOLVED',
               'scope': 'CITED_PASSAGE_AND_SAFE_SAME_PAGE_HEADER_NO_CROSS_PARAGRAPH_INHERITANCE',
               'section_labels': header_observations['section_labels'],
               'page_header_dates': header_observations['page_header_dates'],
               'foundation_types': [], 'conditions': [], 'table': None,
               'unresolved_reasons': ['CROSS_DOCUMENT_APPLICABILITY_NOT_VERIFIED']}
    patterns = {
        'foundation_types': r'\b(?:isolated\s+pad|spread|strip|continuous|interior|perimeter)?\s*(?:footings?|foundations?|slab[- ]on[- ]grade)\b',
        'conditions': r'\b(?:under\s+footings|elsewhere|imported\s+fill|disturbed\s+soil|retaining\s+wall\s+backfill|dead\s+(?:and\s+sustained\s+live\s+)?loads|if\b[^.;]*|when\b[^.;]*|where\b[^.;]*|unless\b[^.;]*|prior\s+to\b[^.;]*)',
    }
    for name, pattern in patterns.items():
        for match in re.finditer(pattern, text, re.I):
            context[name].append({'text': match.group(), 'citations': cite(text, spans, *match.span())})
    if source and source[0].get('table_id'):
        context['table'] = table_context(source[0], tokens)
    return context


def table_context(value_token, tokens):
    """Retain explicit cell coordinates, not spatially guessed header/row links."""
    key = (value_token['document_id'], value_token['page_number'], value_token.get('table_id'), value_token['engine'])
    peers = [t for t in tokens.values() if t.get('hypothesis_role') == 'PRIMARY'
             and type(t.get('table_row_index')) is int and type(t.get('table_column_index')) is int
             and (t['document_id'], t['page_number'], t.get('table_id'), t['engine']) == key]
    row, col = value_token.get('table_row_index'), value_token.get('table_column_index')
    def entries(selected):
        result = []
        for t in selected:
            cell_text, spans = passage([t])
            result.append({'text': t['text'], 'row': t['table_row_index'], 'column': t['table_column_index'],
                           'row_span': t.get('table_row_span'), 'column_span': t.get('table_column_span'),
                           'citations': cite(cell_text, spans, 0, len(cell_text))})
        return result
    return {'table_id': key[2], 'row_index': row, 'column_index': col,
            'status': 'UNRESOLVED',
            'column_header_observations': entries([t for t in peers if type(row) is int and t['table_column_index'] == col
                                                   and t['table_row_index'] < row
                                                   and t['table_row_index'] <= 2
                                                   and re.search(r'[A-Za-z]', t['text'])]),
            'row_observations': entries([t for t in peers if t['table_row_index'] == row]),
            'limits': 'Spanning/ambiguous headers remain unresolved; no missing cell filled or governing row assumed.'}
