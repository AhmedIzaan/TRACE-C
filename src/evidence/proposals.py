"""Review-only evidence interpretations; never bypass confirmed-evidence gates."""
import hashlib
import json

from .grounding import cite, passage
from .rules import observations


def _neighbors(source, tokens):
    """Nearby fragments are displayed independently, never merged into a claim."""
    if not source or not source[0].get('region_id'):
        return []
    first = source[0]
    ids = {t['token_id'] for t in source}
    a = first['bbox_pdf']
    found = []
    for t in tokens.values():
        if t['token_id'] in ids or t.get('hypothesis_role') != 'PRIMARY':
            continue
        if any(t.get(k) != first.get(k) for k in ('document_id','page_number','region_id','engine','table_id')):
            continue
        b = t['bbox_pdf']
        if first.get('table_id'):
            if t.get('table_row_index') != first.get('table_row_index'):
                continue
        elif (min(a[2],b[2])-max(a[0],b[0]) < .5*min(a[2]-a[0],b[2]-b[0])
              or abs(b[1]-a[1]) > 4*max(6,a[3]-a[1])):
            continue
        found.append(t)
    found.sort(key=lambda t:(abs(t['bbox_pdf'][1]-a[1]),t['bbox_pdf'][0],t['token_id']))
    return found[:6]


def build_proposals(candidates, tokens, evidence):
    results = []
    seen = set()
    sources = list(candidates)
    # Cell-only abstentions must remain visible even when no keyword candidate
    # was produced. A naked table number has no inferred unit or engineering kind.
    sources.extend({**r, 'candidate_id':r['source_candidate_ids'][0],
                    'evidence_type':'table', 'source_text':r['source_context']}
                   for r in evidence if r.get('extraction_method') in {'structured_table_cells_v1','table_review_v1'})
    for candidate in sources:
        ids = candidate.get('source_token_ids', [])
        if not ids or len(ids) != len(set(ids)) or any(i not in tokens for i in ids):
            continue
        source = [tokens[i] for i in ids]
        if any(t.get('hypothesis_role') != 'PRIMARY' for t in source):
            continue
        if any(any(t.get(k) != source[0].get(k) for k in ('document_id','page_number','role')) for t in source):
            continue
        text, spans = passage(source)
        if not text or ' '.join(candidate.get('source_text','').split()) != text:
            continue
        concept = candidate['evidence_type']
        identity = hashlib.sha256(json.dumps([ids,concept]).encode()).hexdigest()[:20]
        if identity in seen:
            continue
        seen.add(identity)
        linked = [r for r in evidence if set(r['source_token_ids']) == set(ids) and
                  (r.get('source_concept') == concept or concept == 'table')]
        proposed = []
        for observed in observations(text, concept) if concept != 'table' else []:
            proposed.append({'kind':observed['kind'], 'proposed_value':observed.get('value'),
                'proposed_unit':observed.get('unit'), 'raw_value':observed.get('raw_value'),
                'raw_unit':observed.get('raw_unit'), 'qualifier':observed.get('qualifier'),
                'parameter':observed.get('parameter'), 'quote':observed['quote'],
                'citations':cite(text,spans,observed['start'],observed['end']),
                'rule_issue':observed.get('reason')})
        context = []
        for token in _neighbors(source,tokens):
            fragment, offsets = passage([token])
            if fragment:
                context.append({'text':fragment,'usage':'CONTEXT_ONLY_NOT_CLAIM_SUPPORT',
                    'review_action':token.get('review_action'),
                    'citations':cite(fragment,offsets,0,len(fragment))})
        results.append({**{k:source[0].get(k) for k in ('project_id','document_id','document_sha256',
                'document_name','source_path','role','page_number','coordinate_frame')},
            'schema_version':1, 'proposal_id':'proposal-'+identity,
            'status':'PROPOSED_UNVERIFIED', 'comparison_ready':False, 'engineering_verified':False,
            'source_concept':concept, 'source_token_ids':ids, 'source_context':text,
            'citations':cite(text,spans,0,len(text)), 'proposed_observations':proposed,
            'context_fragments':context,
            'reading_actions':sorted({t.get('review_action','UNKNOWN') for t in source}),
            'confirmed_evidence_ids':[r['evidence_id'] for r in linked if r['status']=='FOUND'],
            'unresolved_reasons':sorted({reason for r in linked for reason in r['reason_codes']})})
    return sorted(results,key=lambda r:(r['document_id'],r['page_number'],r['proposal_id']))
