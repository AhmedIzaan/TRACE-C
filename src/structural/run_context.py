"""Offline structural context export/revalidation; no inference or claim promotion."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

import pymupdf as fitz

from ..evidence.extract_evidence import load_run
from ..ocr.checkpoints import Checkpoints, CheckpointError, _check_path, _durable_write
from ..ocr.rendering import sha256_file
from .context_assembly import assemble_page, box
from .context_schema import AssemblyConfig, canonical, identifier
from .run_diagnostics import Binding, prepare_run


FILES = ('structural_context.jsonl', 'structural_context_diagnostics.json', 'structural_context_summary.json')


def rules_binding():
    return {p.name: sha256_file(p) for p in (Path(__file__).with_name('context_schema.py'),
        Path(__file__).with_name('context_assembly.py'), Path(__file__))}


def _native_lines(pdf, tokens):
    """Recover observed line boundaries from exact source blocks, not OCR guesses.

    Block coordinates are transformed using the same page rotation matrix as the
    existing native_tokens implementation. Original tokens remain untouched.
    """
    result = defaultdict(list)
    native = defaultdict(list)
    for t in tokens:
        if t['source'] == 'NATIVE_PDF_TEXT' and t['hypothesis_role'] == 'PRIMARY':
            native[t['page_number']].append(t)
    with fitz.open(pdf) as doc:
        for page_number, ts in sorted(native.items()):
            page = doc[page_number-1]
            blocks = page.get_text('dict')['blocks']
            for t in ts:
                matches = []
                for block in blocks:
                    if block['type'] != 0:
                        continue
                    lines = [''.join(span['text'] for span in line['spans']) for line in block['lines']]
                    if ' '.join(' '.join(lines).split()) != ' '.join(t['text'].split()):
                        continue
                    x0, y0, x1, y1 = block['bbox']
                    poly = [tuple(fitz.Point(x,y)*page.rotation_matrix) for x,y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
                    expected = [[max(0,min(page.rect.width,x)), max(0,min(page.rect.height,y))] for x,y in poly]
                    if any(abs(a-b)>1e-4 for p,q in zip(expected,t['polygon_pdf']) for a,b in zip(p,q)):
                        continue
                    details, offset = [], 0
                    for index, line in enumerate(block['lines']):
                        raw = ''.join(span['text'] for span in line['spans'])
                        normalized = ' '.join(raw.split())
                        if not normalized:
                            continue
                        x0,y0,x1,y1 = line['bbox']
                        polygon = [tuple(fitz.Point(x,y)*page.rotation_matrix) for x,y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
                        original_polygon = polygon
                        polygon = [(max(0,min(page.rect.width,x)), max(0,min(page.rect.height,y))) for x,y in polygon]
                        details.append({'token_id':t['token_id'], 'text':raw,
                            'normalized_character_start':offset, 'normalized_character_end':offset+len(normalized),
                            'source_block_line_index':index, 'polygon_pdf':polygon,
                            'clipped':polygon != original_polygon,
                            'unclipped_polygon_pdf':original_polygon if polygon != original_polygon else None,
                            'bbox_pdf':box([{'polygon_pdf':polygon}]),
                            'source_sha256':t['document_sha256'], 'coordinate_frame':'ROTATED_PAGE_POINTS'})
                        offset += len(normalized)+1
                    matches.append(details)
                if len(matches) == 1:
                    result[page_number].extend(matches[0])
    return result


def prepare_context(input_dir, *, workspace, allow_holdout=False, config=None):
    input_dir, workspace = Path(input_dir).resolve(), Path(workspace).resolve()
    config = config or AssemblyConfig()
    diagnostic = prepare_run(input_dir, workspace=workspace, allow_holdout=allow_holdout, include_context=False)
    missing = diagnostic['coverage']['missing_artifacts']
    comparison_file = 'ocr_stages/secondary/ocr_comparisons.jsonl'
    if any(name != comparison_file for name in missing):
        raise ValueError('Context requires complete source observations and validated evidence artifacts')
    summary, token_map, _, _ = load_run(input_dir, workspace, allow_holdout=allow_holdout)
    if summary['result_schema'] != 'TRACE_C_STRUCTURAL_OCR_V1':
        raise ValueError('Context assembly accepts structural-only runs')
    if missing and (summary['settings']['secondary'] != 'none' or any(
            t['source']=='OCR' and t['review_action']=='KEEP_PRIMARY' for t in token_map.values())):
        raise ValueError('Context requires independent comparison artifacts for checked OCR readings')
    binding = Binding()
    for name, digest in diagnostic['input_sha256'].items():
        binding.add(Path(name), digest)
    source = workspace / summary['pair']['structural']['source_path']
    tokens = list(token_map.values())
    lines = _native_lines(source, tokens)
    binding.check()
    by_page = defaultdict(list)
    for t in tokens:
        by_page[t['page_number']].append(t)
    import csv
    with (input_dir/'ocr_page_inventory.csv').open(newline='') as stream:
        pages = list(csv.DictReader(stream))
    policy = {'artifact_type':'TRACE_C_STRUCTURAL_CONTEXT_POLICY_V1',
        'input_sha256':binding.artifacts, 'config':asdict(config), 'rules_sha256':rules_binding(),
        'dependency_code_sha256':diagnostic['diagnostic_code_sha256'],
        'source_schema':summary['result_schema'], 'ocr_settings':summary['settings'],
        'model_provenance':{k:summary[k] for k in ('primary','structure','secondary')},
        'unavailable_diagnostic_inputs':missing,
        'native_layout_sha256':hashlib.sha256(canonical(lines).encode()).hexdigest()}
    return {'policy':policy, 'binding':binding, 'pages':pages, 'tokens':by_page, 'lines':lines,
        'input_directory':str(input_dir), 'workspace':str(workspace), 'allow_holdout':allow_holdout}


def _page(prepared, page, config):
    number = int(page['page'])
    tokens = prepared['tokens'][number]
    records = assemble_page(tokens, native_lines=prepared['lines'][number], config=config)
    missing = []
    for t in tokens:
        if t['source'] == 'NATIVE_PDF_TEXT' and t['hypothesis_role'] == 'PRIMARY' and not any(
                l['token_id'] == t['token_id'] for l in prepared['lines'][number]):
            missing.append(t['token_id'])
    represented = {c['token_id'] for r in records for c in r['citations']}
    bounded_out = any(set(r['reason_codes']) & {'NOTE_LINE_LIMIT','TABLE_CELL_LIMIT'} for r in records)
    return {'records':records, 'page':number, 'source_processing_status':page['ocr_status'],
        'state':'INCOMPLETE' if bounded_out else 'COMPLETE_FOR_AVAILABLE_OBSERVATIONS', 'source_token_count':len(tokens),
        'represented_token_count':len(represented),
        'unrepresented_token_ids':sorted(t['token_id'] for t in tokens if t['token_id'] not in represented),
        'native_line_boundaries_unavailable':sorted(missing),
        'engineering_completeness_verified':False}


def _diagnostics(results):
    records = [r for page in results for r in page['records']]
    return {'schema_version':1, 'artifact_type':'TRACE_C_STRUCTURAL_CONTEXT_DIAGNOSTICS_V1',
        'pages':[{k:v for k,v in page.items() if k != 'records'} for page in results],
        'object_counts':dict(sorted(Counter(r['kind'] for r in records if r['record_type']=='OBJECT').items())),
        'relationship_state_counts':dict(sorted(Counter(r['state'] for r in records if r['record_type']=='RELATIONSHIP').items())),
        'unresolved_relationships':[{'id':r['id'],'kind':r['kind'],'state':r['state'],
             'source_token_ids':[c['token_id'] for c in r['citations']], 'reason_codes':r['reason_codes']}
             for r in records if r['state'] in ('UNRESOLVED','COMPETING','REVIEW')],
        'proposed_evidence_added':0, 'confirmed_evidence_added':0, 'cloud_requests':0,
        'engineering_completeness_verified':False}


def emit_context(input_dir, output, *, workspace, allow_holdout=False, config=None, resume_from=None):
    """Page-atomic context checkpoints; fresh output, strict compatible resume."""
    config = config or AssemblyConfig()
    output = Path(output)
    _check_path(output)
    output = output.resolve()
    prepared = prepare_context(input_dir, workspace=workspace, allow_holdout=allow_holdout, config=config)
    inputs = [Path(p) for p in prepared['binding'].artifacts]
    if any(output == p or output in p.parents for p in inputs):
        raise ValueError('Context output cannot contain or replace source inputs')
    if output.exists() and any(output.iterdir()):
        raise FileExistsError('Context output must be fresh')
    previous = Path(resume_from) if resume_from else None
    if previous:
        _check_path(previous)
        previous = previous.resolve()
        if output == previous or output in previous.parents or previous in output.parents:
            raise ValueError('Context resume must use non-overlapping fresh directories')
    store = Checkpoints(output/'checkpoints', prepared['policy'],
        resume=previous/'checkpoints' if previous else None)
    journal_key = 'structural-context-progress'
    store.load(journal_key)
    results, completed = [], []
    def journal(state):
        store.save(journal_key, {'state':state, 'completed_pages':completed,
            'planned_pages':[int(p['page']) for p in prepared['pages']],
            'engineering_completeness_verified':False}, reusable=True)
    journal('INCOMPLETE')
    try:
        for page in prepared['pages']:
            prepared['binding'].check()
            number = int(page['page'])
            key = f'structural-context-page:{number}'
            cached = store.load(key)
            if cached is None:
                result = _page(prepared, page, config)
            else:
                # Envelopes are corruption checks, not signatures. Reconstruct
                # associations to reject a forged result even after rehashing.
                expected = _page(prepared, page, config)
                if canonical(cached) != canonical(expected):
                    raise CheckpointError('Context checkpoint differs from authoritative source assembly')
                result = cached
            store.save(key, result, reusable=True)
            results.append(result)
            completed.append(number)
            journal('INCOMPLETE')
        prepared['binding'].check()
        records = [r for result in results for r in result['records']]
        content = ''.join(canonical(r)+'\n' for r in records)
        diagnostics = canonical(_diagnostics(results))+'\n'
        _durable_write(output/FILES[0], content)
        _durable_write(output/FILES[1], diagnostics)
        summary = {'schema_version':1, 'artifact_type':'TRACE_C_STRUCTURAL_CONTEXT_SUMMARY_V1',
            'run_id':identifier('context-run-',prepared['policy']), 'policy':prepared['policy'],
            'input_directory':prepared['input_directory'], 'workspace':prepared['workspace'],
            'allow_holdout':allow_holdout, 'outputs_sha256':{n:sha256_file(output/n) for n in FILES[:2]},
            'context_status':'INCOMPLETE' if any(p['state']=='INCOMPLETE' for p in results) else 'COMPLETE_FOR_AVAILABLE_OBSERVATIONS', 'engineering_verified':False,
            'comparison_ready':False, 'cloud_requests':0}
        summary['summary_sha256'] = hashlib.sha256(canonical(summary).encode()).hexdigest()
        _durable_write(output/FILES[2], canonical(summary)+'\n')
        journal('COMPLETE')
        return summary
    except BaseException:
        journal('INTERRUPTED')
        raise


def validate_context(output):
    output = Path(output)
    _check_path(output)
    stored = json.loads((output/FILES[2]).read_text())
    digest = stored.pop('summary_sha256')
    if digest != hashlib.sha256(canonical(stored).encode()).hexdigest():
        raise ValueError('Context summary integrity mismatch')
    for name in FILES[:2]:
        _check_path(output/name)
        if sha256_file(output/name) != stored['outputs_sha256'][name]:
            raise ValueError('Context output missing or corrupted')
    config = AssemblyConfig(**stored['policy']['config'])
    prepared = prepare_context(stored['input_directory'], workspace=stored['workspace'],
        allow_holdout=stored['allow_holdout'], config=config)
    if canonical(prepared['policy']) != canonical(stored['policy']):
        raise ValueError('Context source/layout/config/rules/model binding changed')
    results = [_page(prepared, page, config) for page in prepared['pages']]
    expected = ''.join(canonical(r)+'\n' for page in results for r in page['records'])
    if (output/FILES[0]).read_text() != expected or (output/FILES[1]).read_text() != canonical(_diagnostics(results))+'\n':
        raise ValueError('Context relationships differ from authoritative source assembly')
    prepared['binding'].check()
    return stored


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--run', type=Path)
    group.add_argument('--validate', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--workspace', type=Path, default=Path.cwd())
    parser.add_argument('--resume-from', type=Path)
    parser.add_argument('--allow-holdout', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.validate:
            result = validate_context(args.validate)
        else:
            if args.output is None:
                raise ValueError('--output required')
            result = emit_context(args.run, args.output, workspace=args.workspace,
                allow_holdout=args.allow_holdout, resume_from=args.resume_from)
        print(canonical({'run_id':result['run_id'], 'cloud_requests':0}))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'Structural context failed: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
