"""Offline additive v2 discovery/export: authoritative replay, no inference."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

import pymupdf as fitz

from ..ocr.checkpoints import Checkpoints, _check_path, _durable_write
from ..ocr.rendering import sha256_file
from ..evidence.extract_evidence import read_jsonl
from ..evidence.grounding import passage, verify_claim
from ..evidence.schema import validate_record as validate_v1
from .context_schema import AssemblyConfig, canonical, identifier
from .run_context import prepare_context, _page, _native_lines
from .context_assembly import assemble_page
from .semantic_schema import DiscoveryConfig, validate_bundle
from .semantic_observations import from_context, from_visual, from_secondary
from .discovery import discover
from .relations import link

FILES = ('semantic_candidates_v2.jsonl', 'semantic_relationships_v2.jsonl',
         'semantic_v1_conversions.jsonl', 'semantic_diagnostics.json', 'semantic_summary.json')


def rules_binding():
    return {name: sha256_file(Path(__file__).with_name(name)) for name in
            ('semantic_schema.py', 'semantic_observations.py', 'discovery.py', 'relations.py', 'run_discovery.py')}


def convert_v1(record, tokens):
    """Explicit conservative copy, after original v1 literal grounding recheck.

    No novel predicate, scope, condition or independent visual verification is
    supplied by migration. The original status remains inspectable, unchanged.
    """
    validate_v1(record)
    refs = record.get('source_token_ids', [])
    if not refs or any(i not in tokens for i in refs):
        raise ValueError('Legacy conversion requires available original source tokens')
    ts = [tokens[i] for i in refs]
    if any(t['role'] != 'structural' or any(record[k] != t[k] for k in
            ('document_id', 'document_sha256', 'page_number', 'coordinate_frame')) for t in ts):
        raise ValueError('Legacy structural source mismatch')
    text, _ = passage(ts)
    for c in record.get('citations', []):
        if c.get('token_id') not in refs:
            raise ValueError('Fabricated legacy citation')
        t = tokens[c['token_id']]
        if canonical(c['polygon_pdf']) != canonical(t['polygon_pdf']):
            raise ValueError('Changed legacy citation geometry')
    if record['status'] == 'FOUND' and not verify_claim(record, text, tokens):
        raise ValueError('Legacy literal grounding failed')
    # Unresolved v1 records have no normalized value; never fill it from a guess.
    body = {'schema_version': 2, 'artifact_type': 'TRACE_C_LEGACY_CONVERSION_V2',
        'subject': None, 'predicate': {'type': 'V1_PARAMETER', 'raw_text': record.get('parameter'), 'canonical': None},
        'raw_value': record.get('raw_value'), 'normalized_value': record.get('value'), 'unit': record.get('unit'),
        'qualifier': record.get('qualifier'), 'conditions': None, 'component_reference': None,
        'source': {k: record[k] for k in ('document_id', 'document_sha256', 'source_path', 'page_number', 'coordinate_frame')},
        'provenance': {'legacy_evidence_id': record['evidence_id'], 'legacy_status': record['status'],
                       'original_record': record}, 'citations': record.get('citations', []),
        'association_status': 'UNRESOLVED', 'evidence_status': record['status'],
        'unresolved_reasons': sorted(set(record['reason_codes'] + ['V1_SCOPE_NOT_CONVERTED'])),
        'comparison_ready': False, 'engineering_verified': False}
    return {'id': identifier('v2-conversion-', body), **body}


def _visual_inputs(directory, binding, *, pdf, tokens, sample=None, workspace):
    """Read/revalidate saved proposals; never call execute/interpret/load_key."""
    from .visual.samples import inspect_result
    from .visual.run_visual import validate_export, FILES as VFILES
    from .visual.contracts import Config, Limits, Mode, Authorization
    from .visual.authorization import CloudAuthorization
    directory = Path(directory).resolve()
    if sample:
        result = inspect_result(sample, directory, workspace=workspace)
        proposals = result['proposals']
    else:
        summary = json.loads((directory/VFILES[3]).read_text())
        policy = summary['policy']; value = dict(policy['config'])
        value['limits'] = Limits(**value['limits']); value['mode'] = Mode(value['mode'])
        auth = None
        if policy['authorization']:
            a = dict(policy['authorization']); a['limits'] = Limits(**a['limits'])
            auth = (CloudAuthorization if value['mode'] == Mode.LIVE else Authorization)(**a)
        validate_export(directory, pdf=pdf, tokens=tokens, config=Config(**value), authorization=auth)
        proposals = read_jsonl(directory/VFILES[1])
    requests = {r['request']['request_id']: r['request'] for r in read_jsonl(directory/VFILES[0]) if 'request' in r}
    for path in directory.rglob('*'):
        if path.is_file():
            _check_path(path); binding.add(path, sha256_file(path))
    return [from_visual(p, requests[p['request_id']]) for p in proposals]


def prepare_discovery(*, input_dir=None, sample=None, visual_output=None, workspace,
                      allow_holdout=False, config=None):
    from .run_diagnostics import Binding
    config = config or DiscoveryConfig()
    workspace = Path(workspace).resolve()
    if bool(input_dir) == bool(sample):
        raise ValueError('Choose exactly one structural run or registered PDF sample')
    observations, pages, conversions, migration_unsupported = [], [], [], []
    binding = Binding()
    if input_dir:
        input_dir = Path(input_dir).resolve()
        prepared = prepare_context(input_dir, workspace=workspace, allow_holdout=allow_holdout)
        binding = prepared['binding']
        summary = json.loads((input_dir/'ocr_run_summary.json').read_text())
        pdf = workspace/summary['pair']['structural']['source_path']
        with fitz.open(pdf) as doc:
            for page in prepared['pages']:
                number = int(page['page']); p = doc[number-1]
                ts = prepared['tokens'][number]
                source = {**summary['pair']['structural'], 'page_number': number,
                    'coordinate_frame': 'ROTATED_PAGE_POINTS', 'page_width_points': p.rect.width,
                    'page_height_points': p.rect.height, 'page_rotation_degrees': p.rotation}
                result = _page(prepared, page, AssemblyConfig())
                obs = from_context(result['records'], source) + from_secondary(ts, source)
                observations.extend(obs)
                if len(observations) > config.max_observations:
                    raise ValueError('Semantic observation budget exceeded')
                pages.append({'page': number, 'source_processing_status': page['ocr_status'],
                    'source_token_count': len(ts), 'observation_count': len(obs), 'context_state': result['state']})
        tokens = [t for ts in prepared['tokens'].values() for t in ts]
        if config.convert_v1:
            token_map = {t['token_id']: t for t in tokens}
            for r in read_jsonl(input_dir/'normalized_evidence/normalized_evidence.jsonl'):
                if not r.get('source_token_ids'):
                    migration_unsupported.append({'evidence_id': r['evidence_id'], 'reason': 'SOURCE_TOKEN_SET_MISSING'})
                else:
                    conversions.append(convert_v1(r, token_map))
        upstream = prepared['policy']
    else:
        if config.convert_v1:
            raise ValueError('Registered samples have no v1 evidence conversion input')
        from .visual.samples import load_sample
        body, selection, request = load_sample(sample, workspace=workspace)
        pdf = Path(body['pdf_path']); tokens = []
        for path in Path(sample).parent.rglob('*'):
            if path.is_file(): binding.add(path, sha256_file(path))
        binding.add(pdf, sha256_file(pdf))
        # Reuse original whole-block native tokens, never manufacture crop-local
        # token IDs or accept partial blocks as complete requirements.
        from ..ocr.artifacts import native_tokens, token_record
        from ..ocr.models import OCRPageContext
        number = selection.source['page_number']; bounds = selection.bbox_pdf
        with fitz.open(pdf) as doc:
            page = doc[number-1]
            context = OCRPageContext(selection.source['document_id'], pdf.name, number,
                page.rect.width, page.rect.height, 'STRUCTURAL_OR_DRAWING_SET')
            originals = native_tokens(page, context)
        page_fields = {'project_id': 'source_bound_sample', 'role': 'structural',
            'document_type': 'STRUCTURAL_OR_DRAWING_SET', **selection.source}
        tokens = [token_record(t, page_fields) for t in originals if all(
            bounds[0] <= x <= bounds[2] and bounds[1] <= y <= bounds[3] for x, y in t.polygon_pdf)]
        omitted = [t.token_id for t in originals if t.token_id not in {t['token_id'] for t in tokens} and
            t.bbox_pdf[0] < bounds[2] and t.bbox_pdf[2] > bounds[0] and t.bbox_pdf[1] < bounds[3] and t.bbox_pdf[3] > bounds[1]]
        lines = _native_lines(pdf, tokens)
        context_records = assemble_page(tokens, native_lines=lines[number])
        observations.extend(from_context(context_records, selection.source))
        pages = [{'page': number, 'source_processing_status': 'BOUNDED_SAMPLE_ONLY',
                  'source_token_count': len(tokens), 'observation_count': len(observations),
                  'omitted_partial_native_token_ids': omitted, 'context_state': 'COMPLETE_FOR_AVAILABLE_OBSERVATIONS'}]
        upstream = {'sample_sha256': body['sample_sha256'], 'sample_scope': 'ONE_SOURCE_BOUND_CROP_ONLY'}
    if visual_output:
        visual = _visual_inputs(visual_output, binding, pdf=pdf, tokens=tokens, sample=sample, workspace=workspace)
        if any(o['source']['document_sha256'] != sha256_file(pdf) for o in visual):
            raise ValueError('Visual proposal from another structural source')
        observations.extend(visual)
        for page in pages:
            page['visual_observation_count'] = sum(o['source']['page_number'] == page['page'] for o in visual)
    if len(observations) > config.max_observations:
        raise ValueError('Semantic observation budget exceeded')
    binding.check()
    policy = {'config': asdict(config), 'rules': rules_binding(), 'upstream': upstream,
        'input_sha256': binding.artifacts, 'observations_sha256': hashlib.sha256(canonical(observations).encode()).hexdigest()}
    return {'observations': observations, 'pages': pages, 'conversions': conversions,
        'unsupported_conversions': migration_unsupported, 'policy': policy, 'binding': binding,
        'arguments': {'input_dir': str(input_dir) if input_dir else None, 'sample': str(Path(sample).resolve()) if sample else None,
                     'visual_output': str(Path(visual_output).resolve()) if visual_output else None,
                     'workspace': str(workspace), 'allow_holdout': allow_holdout}}


def _build(prepared, config, store=None):
    by_page = defaultdict(list)
    for o in prepared['observations']: by_page[o['source']['page_number']].append(o)
    candidates, completed = [], []
    def journal(state):
        if store:
            store.save('semantic-progress', {'state': state, 'completed_pages': completed,
                'engineering_completeness_verified': False}, reusable=True)
    journal('INCOMPLETE')
    try:
        if len(prepared['observations']) > config.max_observations:
            raise ValueError('Semantic observation budget exceeded')
        for number in sorted({p['page'] for p in prepared['pages']} | set(by_page)):
            prepared['binding'].check()
            expected = discover(by_page[number], config)
            if store:
                key = f'semantic-page:{number}'; cached = store.load(key)
                if cached is not None and canonical(cached) != canonical(expected):
                    raise ValueError('Semantic checkpoint differs from authoritative source discovery')
                store.save(key, expected, reusable=True)
            candidates.extend(expected); completed.append(number); journal('INCOMPLETE')
            if len(candidates) > config.max_candidates: raise ValueError('Semantic candidate budget exceeded')
        candidates.sort(key=lambda r: r['id'])
        relationships = link(candidates, prepared['observations'], config)
        validate_bundle(candidates, relationships, prepared['observations'])
        diagnostics = {'schema_version': 2, 'pages': prepared['pages'],
            'source_observation_count': len(prepared['observations']), 'candidate_count': len(candidates),
            'relationship_count': len(relationships),
            'evidence_status_counts': dict(sorted(Counter(c['evidence_status'] for c in candidates).items())),
            'relationship_status_counts': dict(sorted(Counter(r['association_status'] for r in relationships).items())),
            'candidate_association_status_counts': dict(sorted(Counter(c['association_status'] for c in candidates).items())),
            'unsupported_v1_conversions': prepared['unsupported_conversions'], 'confirmed_evidence_added': 0,
            'cloud_requests': 0, 'engineering_completeness_verified': False}
        return candidates, relationships, diagnostics
    except BaseException:
        journal('INTERRUPTED'); raise


def emit_discovery(output, *, input_dir=None, sample=None, visual_output=None, workspace,
                   allow_holdout=False, config=None, resume_from=None):
    config = config or DiscoveryConfig()
    output = Path(output); _check_path(output); output = output.resolve()
    prepared = prepare_discovery(input_dir=input_dir, sample=sample, visual_output=visual_output,
        workspace=workspace, allow_holdout=allow_holdout, config=config)
    if any(output == Path(p) or output in Path(p).parents for p in prepared['binding'].artifacts):
        raise ValueError('Semantic output cannot replace source inputs')
    if output.exists() and any(output.iterdir()): raise FileExistsError('Use a fresh semantic destination')
    previous = Path(resume_from).resolve() if resume_from else None
    if previous and (previous == output or previous in output.parents or output in previous.parents):
        raise ValueError('Resume requires non-overlapping fresh output')
    store = Checkpoints(output/'checkpoints', prepared['policy'], resume=previous/'checkpoints' if previous else None)
    store.load('semantic-progress')  # Validate even a zero-observation interrupted journal.
    candidates, relationships, diagnostics = _build(prepared, config, store)
    prepared['binding'].check()
    for name, records in zip(FILES[:3], (candidates, relationships, prepared['conversions'])):
        _durable_write(output/name, ''.join(canonical(r)+'\n' for r in records))
    _durable_write(output/FILES[3], canonical(diagnostics)+'\n')
    summary = {'schema_version': 2, 'artifact_type': 'TRACE_C_SEMANTIC_SUMMARY_V2',
        'run_id': identifier('semantic-run-', prepared['policy']), 'policy': prepared['policy'],
        'arguments': prepared['arguments'], 'outputs_sha256': {n: sha256_file(output/n) for n in FILES[:4]},
        'status': 'COMPLETE_FOR_AVAILABLE_OBSERVATIONS', 'confirmed_evidence_added': 0,
        'cloud_requests': 0, 'engineering_verified': False, 'comparison_ready': False}
    summary['summary_sha256'] = hashlib.sha256(canonical(summary).encode()).hexdigest()
    _durable_write(output/FILES[4], canonical(summary)+'\n')
    store.save('semantic-progress', {'state': 'COMPLETE', 'completed_pages': sorted(p['page'] for p in prepared['pages']),
        'engineering_completeness_verified': False}, reusable=True)
    return summary


def validate_discovery(output, *, workspace):
    output = Path(output); _check_path(output)
    summary = json.loads((output/FILES[4]).read_text()); digest = summary.pop('summary_sha256')
    if hashlib.sha256(canonical(summary).encode()).hexdigest() != digest: raise ValueError('Semantic summary changed')
    if Path(summary['arguments']['workspace']).resolve() != Path(workspace).resolve():
        raise ValueError('Independently supplied workspace required')
    for name in FILES[:4]:
        _check_path(output/name)
        if sha256_file(output/name) != summary['outputs_sha256'][name]: raise ValueError('Semantic output changed or missing')
    config = DiscoveryConfig(**summary['policy']['config'])
    prepared = prepare_discovery(**summary['arguments'], config=config)
    if canonical(prepared['policy']) != canonical(summary['policy']): raise ValueError('Semantic input/config/code binding changed')
    candidates, relationships, diagnostics = _build(prepared, config)
    for name, records in zip(FILES[:3], (candidates, relationships, prepared['conversions'])):
        if (output/name).read_text() != ''.join(canonical(r)+'\n' for r in records):
            raise ValueError('Semantic records differ from authoritative source reconstruction')
    if (output/FILES[3]).read_text() != canonical(diagnostics)+'\n': raise ValueError('Semantic diagnostic forgery')
    prepared['binding'].check()
    return {'valid': True, 'run_id': summary['run_id'], 'cloud_requests': 0, 'confirmed_evidence_added': 0}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--run', type=Path); group.add_argument('--sample', type=Path); group.add_argument('--validate', type=Path)
    parser.add_argument('--visual-output', type=Path); parser.add_argument('--output', type=Path)
    parser.add_argument('--workspace', type=Path, default=Path.cwd()); parser.add_argument('--resume-from', type=Path)
    parser.add_argument('--allow-holdout', action='store_true'); parser.add_argument('--convert-v1', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.validate: result = validate_discovery(args.validate, workspace=args.workspace)
        else:
            if not args.output: raise ValueError('Output required')
            result = emit_discovery(args.output, input_dir=args.run, sample=args.sample, visual_output=args.visual_output,
                workspace=args.workspace, allow_holdout=args.allow_holdout, resume_from=args.resume_from,
                config=DiscoveryConfig(convert_v1=args.convert_v1))
        print(canonical({'run_id': result['run_id'], 'cloud_requests': 0, 'confirmed_evidence_added': 0}))
        return 0
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(1, 'Semantic discovery failed: invalid source, configuration or artifact; canonical evidence preserved.\n')


if __name__ == '__main__':
    raise SystemExit(main())
