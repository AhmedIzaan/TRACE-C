"""Locate explicit complete table footnotes without inventing table cells."""
import re


def checked_annotation_candidates(tokens):
    """Return geometry-only candidates; callers must still check OCR agreement.

    Only one table in the same region, an explicit footnote marker, a bounded
    distance below its body, and a complete literal sentence are supported.
    Wrapped/ambiguous annotations remain unresolved, never silently attached.
    """
    result = {}
    for token in tokens:
        if token.get('table_id') or not token.get('region_id'):
            continue
        if not re.match(r'\s*[*†‡]', token['text']) or not re.search(r'[.!?]\s*$', token['text']):
            continue
        peers = [t for t in tokens if t.get('table_id') and all(t.get(k) == token.get(k)
                 for k in ('document_id','page_number','region_id','engine'))]
        ids = {t['table_id'] for t in peers}
        if len(ids) != 1:
            continue
        a = token.get('bbox_pdf')
        if not a or a[3] <= a[1]:
            continue
        bottom = max(t['bbox_pdf'][3] for t in peers)
        left = min(t['bbox_pdf'][0] for t in peers)
        right = max(t['bbox_pdf'][2] for t in peers)
        height = a[3]-a[1]
        if 0 <= a[1]-bottom <= 6*height and a[0] >= left-2*height and a[2] <= right+2*height:
            result[token['token_id']] = next(iter(ids))
    return result
