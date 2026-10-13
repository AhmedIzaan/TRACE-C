"""Small adapters over independently validated immutable source observations."""
import json
from .context_schema import canonical, identifier
from .context_assembly import box, Builder
from .semantic_schema import validate_source, validate_polygon


def observation(text, source, polygon, *, method, citations, upstream_id, state,
                provenance, context=None, crop=None):
    validate_source(source)
    validate_polygon(polygon, source)
    if not isinstance(text, str) or not text.strip() or '\x00' in text:
        raise ValueError('Missing source text')
    body = {'text': text, 'source': source, 'polygon_pdf': polygon, 'method': method,
            'citations': list(citations), 'upstream_id': upstream_id, 'state': state,
            'provenance': provenance, 'context': context, 'crop': crop}
    return json.loads(canonical({'id': identifier('observation-', body), **body}))


def from_context(records, source):
    """Use maximal supported notes and cells, avoiding duplicate line discoveries.

    Context was reconstructed from validated tokens by prepare_context/_page.
    REVIEW or ambiguous text remains admissible only as an unresolved proposal.
    """
    objects = {r['id']: r for r in records if r['record_type'] == 'OBJECT'}
    index = {}
    for r in records:
        if r['record_type'] == 'RELATIONSHIP':
            for key in [r['from_id'], *r['target_ids']]:
                index.setdefault(key, []).append(r)
    covered = {i for r in objects.values() if r['kind'] == 'NOTE_BLOCK' for i in r['data']['lines']}
    selected = [r for r in objects.values() if r['kind'] in {'NOTE_BLOCK', 'CELL', 'SECTION'} or
                (r['kind'] == 'LINE' and r['id'] not in covered)]
    result = []
    for record in sorted(selected, key=lambda r: r['id']):
        links = list(index.get(record['id'], []))
        if record['kind'] == 'CELL':
            parents = [r['from_id'] for r in links if r['kind'] == 'CONTAINS' and
                       r['from_id'] in objects and objects[r['from_id']]['kind'] in {'ROW', 'TABLE'}]
            links += [r for parent in parents for r in index.get(parent, []) if r['kind'] == 'CONDITION_APPLIES']
        cited = record['citations']
        citations = list({canonical(c): c for r in [record, *links] for c in r['citations']}.values())
        bounds = record['data'].get('bbox_pdf') or box([{'polygon_pdf': c['polygon_pdf']} for c in cited])
        x0, y0, x1, y1 = bounds
        result.append(observation(record['data']['text'], source,
            [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            method='ASSEMBLED_CONTEXT', citations=citations, upstream_id=record['id'], state=record['state'],
            provenance={'readers': [{k: c.get(k) for k in ('token_id', 'source', 'engine', 'engine_version',
                'model_name', 'model_version', 'hypothesis_role', 'review_action', 'comparison_id', 'render_id')}
                for c in cited]},
            context={'object': record, 'links': links, 'objects': {i: objects[i] for r in links
                for i in [r['from_id'], *r['target_ids']] if i in objects}}))
    return result


def from_visual(proposal, request):
    """Only called after existing validate_export or inspect_result succeeds."""
    if proposal['status'] != 'REVIEW_REQUIRED' or proposal['evidence_status'] != 'VISUAL_PROPOSAL_ONLY':
        raise ValueError('Unsafe visual proposal status')
    if proposal['source'] != request['source'] or proposal['crop_id'] != request['crop_id']:
        raise ValueError('Visual proposal/crop binding mismatch')
    return observation(proposal['observation']['text'], proposal['source'], proposal['polygon_pdf'],
        method='GEMINI_PROPOSAL', citations=proposal['source_citations'], upstream_id=proposal['id'],
        state='REVIEW', provenance={'provider': proposal['provider'], 'model': proposal['model'],
            'configuration': request['config'], 'prompt_version': request['prompt_version'],
            'coordinate_contract': request.get('provider_coordinate_contract'),
            'reason_codes': proposal['reason_codes'], 'original_observation': proposal['observation']},
        crop={'crop_id': request['crop_id'], 'crop_sha256': request['crop_sha256'],
              'render': request['render'], 'bbox_px': proposal['observation']['bbox_px']})


def from_secondary(tokens, source):
    """Retain source-bound independent-reader hypotheses without promoting them."""
    result = []
    for t in tokens:
        if t.get('hypothesis_role') != 'SECONDARY':
            continue
        result.append(observation(t['text'], source, t['polygon_pdf'],
            method='DOCTR' if t['engine'] == 'doctr' else 'SECONDARY_OCR',
            citations=Builder([t]).citations([t]), upstream_id=t['token_id'], state='REVIEW',
            provenance={k: t.get(k) for k in ('source', 'engine', 'engine_version', 'model_name',
                'model_version', 'hypothesis_role', 'review_action', 'comparison_id', 'render_id')}))
    return result


def validate_observations(observations):
    identities = set()
    for o in observations:
        body = {k: v for k, v in o.items() if k != 'id'}
        if o['id'] != identifier('observation-', body) or o['id'] in identities:
            raise ValueError('Changed or duplicate source observation')
        identities.add(o['id'])
        validate_source(o['source']); validate_polygon(o['polygon_pdf'], o['source'])
        for c in o['citations']:
            if any(c.get(k, o['source'][k]) != o['source'][k] for k in
                   ('document_id', 'document_sha256', 'page_number', 'coordinate_frame')):
                raise ValueError('Source citation hash mismatch')
        canonical(o)
