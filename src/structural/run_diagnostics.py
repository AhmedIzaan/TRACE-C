"""Export or validate structural diagnostics offline, including saved crop replay.

No OCR engine is initialized. Benchmark references never enter diagnostic checks.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import fields
import hashlib
import json
from pathlib import Path

from src.evidence.extract_evidence import INPUTS, LAYER_OUTPUTS, OUTPUTS, load_run, read_jsonl
from src.evidence.validate_evidence import validate_run
from src.ocr.models import OCRToken
from src.ocr.regions import DocumentRegion, RegionRoute, RegionSource, RegionType
from src.ocr.disagreement import ComparisonConfig, compare_region_tokens
from src.ocr.rendering import sha256_file
from src.ocr.run_region_processing import _atomic_write
from .diagnostics import build_diagnostics, canonical, identity


FILES = ('structural_region_manifest.jsonl', 'structural_failure_trace.jsonl',
         'structural_diagnostics_summary.json')


def _read(path):
    return json.loads(path.read_text())


class Binding:
    """Bind present and absent inputs; missing is not an integrity success."""
    def __init__(self):
        self.artifacts = {}

    def add(self, path, expected=None):
        path = Path(path).resolve()
        key = str(path)
        if key not in self.artifacts:
            self.artifacts[key] = sha256_file(path) if path.is_file() else None
        digest = self.artifacts[key]
        if expected is not None and digest != expected:
            raise ValueError(f'Diagnostic source/artifact hash mismatch: {path.name}')
        return digest

    def check(self):
        for name, digest in self.artifacts.items():
            path = Path(name)
            current = sha256_file(path) if path.is_file() else None
            if current != digest:
                raise ValueError(f'Diagnostic input changed: {path.name}')


def _code_binding():
    root = Path(__file__).resolve().parents[1]
    return {str(p.relative_to(root)): sha256_file(p) for directory in
            ('structural', 'ocr', 'evidence', 'extraction')
            for p in sorted((root / directory).glob('*.py'))}


def _bundle(spec, binding, manifest, traces, coverage):
    code = _code_binding()
    run_id = identity('diagnostics-', [spec, binding.artifacts, code])
    for record in manifest+traces:
        record['run_id'] = run_id
    return {'schema_version': 1, 'artifact_type': 'TRACE_C_STRUCTURAL_DIAGNOSTICS_V1',
            'run_id': run_id, 'input_spec': spec, 'input_sha256': binding.artifacts,
            'diagnostic_code_sha256': code, 'coverage': coverage,
            'diagnostic_status': 'INCOMPLETE' if coverage['missing_artifacts'] else
                'COMPLETE_FOR_AVAILABLE_OBSERVATIONS',
            'manifest': manifest, 'traces': traces,
            'engineering_verified': False, 'cloud_requests': 0,
            'limitations': ['Post-extraction observations do not prove exhaustive engineering coverage',
                'Supplemental prerequisites do not repair or confirm evidence',
                'Unknown durations remain null; no new recognition inference']}


def prepare_run(input_dir, *, workspace, allow_holdout=False, include_context=True):
    input_dir, workspace = Path(input_dir).resolve(), Path(workspace).resolve()
    spec = {'mode': 'STRUCTURAL_RUN', 'input_directory': str(input_dir),
            'workspace': str(workspace), 'allow_holdout': allow_holdout}
    binding = Binding()
    summary_path = input_dir / 'ocr_run_summary.json'
    if not binding.add(summary_path):
        manifest, traces, coverage = build_diagnostics([], [], [], [], [], unavailable=[summary_path.name])
        # A wholly missing run has no known page/region; do not fabricate geometry.
        coverage['missing_artifacts'] = [summary_path.name]
        traces = [_missing_trace(summary_path.name)]
        return _bundle(spec, binding, manifest, traces, coverage)
    summary = _read(summary_path)
    if summary.get('result_schema') != 'TRACE_C_STRUCTURAL_OCR_V1':
        raise ValueError('Diagnostics accept structural-only runs, not paired extraction')
    doc = summary['pair']['structural']
    binding.add(workspace / doc['source_path'], doc['document_sha256'])
    evidence_dir = input_dir / 'normalized_evidence'
    missing = []
    for name in INPUTS:
        if binding.add(input_dir / name) is None:
            missing.append(name)
        else:
            binding.add(input_dir / name, summary['output_sha256'][name])
    for name in OUTPUTS+LAYER_OUTPUTS:
        if binding.add(evidence_dir / name) is None:
            missing.append('normalized_evidence/'+name)
    pages = []
    if (input_dir / 'ocr_page_inventory.csv').is_file():
        with (input_dir / 'ocr_page_inventory.csv').open(newline='') as stream:
            pages = list(csv.DictReader(stream))
    if missing:
        manifest, traces, coverage = build_diagnostics(pages, [], [], [], [], unavailable=missing)
        traces.extend(_missing_trace(name) for name in missing)
    else:
        _, token_map, candidates, _ = load_run(input_dir, workspace, allow_holdout=allow_holdout)
        validate_run(evidence_dir, workspace=workspace)
        records = read_jsonl(evidence_dir / OUTPUTS[0])
        proposals = read_jsonl(evidence_dir / LAYER_OUTPUTS[0])
        comparisons_path = input_dir / 'ocr_stages/secondary/ocr_comparisons.jsonl'
        comparisons = []
        if binding.add(comparisons_path):
            comparisons = read_jsonl(comparisons_path)
            # Comparisons lack an upstream output digest; rebuild from authoritative
            # bound primary/secondary observations, never trust their reason labels.
            _check_comparisons(comparisons, list(token_map.values()), summary['settings']['comparison'])
        elif any(t.get('source') == 'OCR' for t in token_map.values()):
            missing.append('ocr_stages/secondary/ocr_comparisons.jsonl')
        manifest, traces, coverage = build_diagnostics(pages, list(token_map.values()), candidates,
            records, proposals, comparisons, unavailable=missing)
    if summary['settings'].get('routing') is not None:
        from .diagnostics import add_routing_diagnostics
        from .processing import read_artifact
        routing = []
        expected = {f'ocr_stages/routing/page-{int(p["page"])}-outcome.json' for p in pages}
        saved = summary.get('routing_artifacts',{})
        for name in sorted(expected | set(saved)):
            digest = binding.add(input_dir / name)
            if digest is None:
                coverage['missing_artifacts'] = sorted(set(coverage['missing_artifacts']+[name]))
                traces.append(_missing_trace(name))
                continue
            if name not in saved or digest != saved[name]:
                raise ValueError('Routing artifact missing authoritative hash or corrupted')
            payload = read_artifact(input_dir / name)
            if name.endswith('-outcome.json'):
                routing.append(payload)
        add_routing_diagnostics(manifest,traces,coverage,routing,list(token_map.values()) if not missing else [])
    if include_context and (input_dir/'context').exists():
        from .run_context import FILES as CONTEXT_FILES, validate_context
        absent = []
        for name in CONTEXT_FILES:
            if binding.add(input_dir/'context'/name) is None:
                absent.append('context/'+name)
        if absent:
            coverage['missing_artifacts'] = sorted(set(coverage['missing_artifacts']+absent))
            traces.extend(_missing_trace(name) for name in absent)
            coverage['context_assembly'] = {'status':'INCOMPLETE', 'engineering_verified':False}
        else:
            context = validate_context(input_dir/'context')
            coverage['context_assembly'] = {'status':context['context_status'],
                'run_id':context['run_id'], 'engineering_verified':False,
                'confirmed_evidence_added':0}
    return _bundle(spec, binding, manifest, traces, coverage)


def _missing_trace(name, source=None):
    record = {'schema_version': 1, 'artifact_type': 'TRACE_C_STRUCTURAL_FAILURE_V1',
        'diagnostic_origin': 'MISSING', 'source': source, 'region_id': None,
        'entity': {'type': 'ARTIFACT', 'id': name},
        'primary_blocker': {'category': 'DIAGNOSTICS', 'reason_code': 'DIAGNOSTICS_UNAVAILABLE',
                            'source_token_ids': [], 'details': {'missing_artifact': name}},
        'additional_prerequisites': [], 'duration_seconds': None}
    record['trace_id'] = identity('trace-', record)
    return record


def _region(token):
    kind = RegionType(token['region_type'])
    return DocumentRegion(token['region_id'], token['document_id'], token['page_number'], kind,
        RegionRoute.PP_STRUCTURE_TABLE if kind == RegionType.TABLE_OR_SCHEDULE else RegionRoute.PADDLEOCR_TEXT,
        tuple(map(tuple, token['region_polygon_pdf'])), RegionSource.TRACE_C_HEURISTIC,
        None, None, ())


def _ocr_tokens(records):
    names = {f.name for f in fields(OCRToken)}
    return tuple(OCRToken.from_dict({k: v for k, v in r.items() if k in names}) for r in records)


def replay_comparisons(primary, secondary, config=None, *, secondary_failed=False):
    by_region = {}
    for t in primary:
        if t.get('source') == 'OCR' and t.get('region_id'):
            by_region.setdefault(t['region_id'], []).append(t)
    result = []
    for _, group in sorted(by_region.items()):
        words = [t for t in secondary if t.get('region_id') == group[0]['region_id']]
        result.extend(compare_region_tokens(_region(group[0]), _ocr_tokens(group), _ocr_tokens(words),
            ComparisonConfig(**(config or {})), secondary_failed=secondary_failed))
    return result


def _check_comparisons(comparisons, tokens, config):
    by_region = {c['region_id'] for c in comparisons}
    primary = [t for t in tokens if t.get('hypothesis_role') == 'PRIMARY' and t.get('region_id') in by_region]
    secondary = [t for t in tokens if t.get('hypothesis_role') == 'SECONDARY']
    for region_id in sorted(by_region):
        supplied = [c for c in comparisons if c['region_id'] == region_id]
        p = [t for t in primary if t.get('region_id') == region_id]
        if not p:
            # Empty/failed regions have no reconstructable source polygon.
            if any(c.get('primary_token_ids') for c in supplied):
                raise ValueError('Diagnostic comparison has unknown primary tokens')
            continue
        expected = replay_comparisons(p, secondary, config,
                                     secondary_failed=any(c['agreement'] == 'SECONDARY_FAILED' for c in supplied))
        if canonical(sorted(supplied, key=lambda c: c['comparison_id'])) != canonical(
                sorted(expected, key=lambda c: c['comparison_id'])):
            raise ValueError('Diagnostic reading comparisons differ from source observations')


def prepare_crops(input_dir, benchmark, *, workspace, allow_exposed=False):
    if not allow_exposed:
        raise ValueError('Explicit --allow-exposed-regression required for saved crop diagnostics')
    input_dir, benchmark, workspace = map(lambda p: Path(p).resolve(), (input_dir, benchmark, workspace))
    spec = {'mode': 'STRUCTURAL_CROPS', 'input_directory': str(input_dir),
            'benchmark': str(benchmark), 'workspace': str(workspace), 'allow_exposed': allow_exposed}
    binding = Binding()
    for name in ('manifest.json', 'freeze.json'):
        binding.add(benchmark / name)
    manifest, freeze = _read(benchmark / 'manifest.json'), _read(benchmark / 'freeze.json')
    binding.add(benchmark / 'manifest.json', freeze['manifest_sha256'])
    # References are hash-checked, not read or supplied to diagnostics.
    binding.add(benchmark / 'references.json', freeze['references_sha256'])
    policy_path = input_dir / 'policy.json'
    binding.add(policy_path)
    policy = _read(policy_path)
    if policy['manifest'] != freeze['manifest_sha256'] or policy['references'] != freeze['references_sha256']:
        raise ValueError('Diagnostic crop policy differs from frozen inputs')
    for path, digest in policy['code'].items():
        binding.add(path, digest)
    selected = set(policy.get('case_filter') or [c['case_id'] for c in manifest['cases'] if c['role'] == 'structural'])
    all_regions, all_traces, case_coverage = [], [], []
    for case in sorted(manifest['cases'], key=lambda c: c['case_id']):
        if case['role'] != 'structural' or case['case_id'] not in selected:
            continue
        name = case['case_id']
        binding.add(workspace / case['source_pdf'], case['document_sha256'])
        binding.add(benchmark / case['image_file'], case['image_sha256'])
        page = {'project_id': manifest['project_id'], 'document_id': case['document_sha256'][:16],
            'document_sha256': case['document_sha256'], 'source_path': case['source_pdf'],
            'coordinate_frame': 'ROTATED_PAGE_POINTS', 'page': case['page_number'],
            'page_width': case['page_width_points'], 'page_height': case['page_height_points'],
            'ocr_status': 'UNKNOWN'}
        result_path = input_dir / (name+'.result.json')
        checkpoint_path = input_dir / (name+'.checkpoint.json')
        missing = [p.name for p in (result_path, checkpoint_path) if binding.add(p) is None]
        if missing:
            regions, traces, coverage = build_diagnostics([page], [], [], [], [], origin='MISSING', unavailable=missing)
        else:
            checkpoint = _read(checkpoint_path)
            binding.add(policy_path, checkpoint['policy_sha256'])
            binding.add(result_path, checkpoint['result_sha256'])
            result = _read(result_path)
            if result['case_id'] != name:
                raise ValueError('Diagnostic result case identity mismatch')
            tokens = result.get('tokens', [])
            for token in tokens:
                if any(token.get(k) != page[k] for k in ('document_id', 'document_sha256', 'source_path', 'coordinate_frame')) or token['page_number'] != case['page_number']:
                    raise ValueError('Diagnostic token source identity mismatch')
            _ocr_tokens(tokens+result.get('secondary_tokens', []))
            from src.ocr.artifacts import candidates_from_tokens
            from src.evidence.continuations import continuation_candidates
            from src.evidence.extract_evidence import collect_evidence
            from src.evidence.proposals import build_proposals
            row = {**page, 'document_name': Path(case['source_pdf']).name,
                'document_type': 'STRUCTURAL_OR_DRAWING_SET', 'page_type': 'STRUCTURAL_OR_DRAWING_SET',
                'sheet': '', 'render_id': None}
            tm = {t['token_id']: t for t in tokens}
            candidates = candidates_from_tokens(tokens, row)
            evidence = collect_evidence(candidates, tm)
            if canonical(evidence) != canonical(result.get('evidence', [])):
                raise ValueError('Saved diagnostic evidence differs from authoritative replay')
            proposals = build_proposals(candidates+continuation_candidates(tm), tm, evidence)
            comparisons = replay_comparisons(tokens, result.get('secondary_tokens', []),
                secondary_failed=result['status'] == 'SECONDARY_FAILED')
            page['ocr_status'] = result['status']
            regions, traces, coverage = build_diagnostics([page], tokens, candidates, evidence,
                proposals, comparisons, origin='REPLAYED')
            if not tokens:
                traces.append(_missing_trace('source observations', {**page, 'page_number': case['page_number']}))
        # Crop coverage is localized only; never substitute a full-page rectangle.
        x0, y0, x1, y1 = case['bbox_pdf']
        region_ids = {r['region_id']: identity('region-case-', [name, r['region_id']]) for r in regions}
        for r in regions:
            if r['origin'] == 'PAGE_FALLBACK':
                r['origin'] = 'REFERENCE_LOCALIZED_CROP'
                r['polygon_pdf'] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            r['observation_region_id'] = r['region_id']
            r['region_id'] = region_ids[r['region_id']]
            r['parent_region_id'] = region_ids.get(r['parent_region_id'])
            r['case_id'] = name
        for t in traces:
            t['region_id'] = region_ids.get(t['region_id'])
            t['case_id'] = name
            t['trace_id'] = identity('trace-case-', [name, t['trace_id']])
        all_regions.extend(regions)
        all_traces.extend(traces)
        case_coverage.append({'case_id': name, **coverage})
    coverage = {'scope': 'SELECTED_STRUCTURAL_CROPS_NOT_FULL_PAGE_COVERAGE',
                'selected_cases': len(case_coverage), 'cases': case_coverage,
                'missing_artifacts': sorted({m for c in case_coverage for m in c['missing_artifacts']}),
                'engineering_completeness_verified': False}
    return _bundle(spec, binding, all_regions, all_traces, coverage)


def write_bundle(bundle, output):
    output = Path(output)
    if output.is_symlink():
        raise ValueError('Diagnostic output cannot be a symlink')
    output = output.resolve()
    # Writes are exclusively additive, including inside a completed run directory.
    if any((output / name).exists() or (output / name).is_symlink() for name in FILES):
        raise FileExistsError('Use a fresh diagnostic destination')
    for name in bundle['input_sha256']:
        if output == Path(name) or output in Path(name).parents:
            # A run root intentionally owns its existing artifacts, but never a PDF.
            if Path(name).suffix.lower() == '.pdf':
                raise ValueError('Diagnostic output cannot contain source PDFs')
    _check_binding(bundle)
    summary = {k: v for k, v in bundle.items() if k not in {'manifest', 'traces'}}
    serialized = [canonical(r)+'\n' for r in bundle['manifest']]
    traces = [canonical(r)+'\n' for r in bundle['traces']]
    _atomic_write(output / FILES[0], ''.join(serialized))
    _atomic_write(output / FILES[1], ''.join(traces))
    summary['output_sha256'] = {name: sha256_file(output / name) for name in FILES[:2]}
    _check_binding(bundle)
    summary['summary_sha256'] = hashlib.sha256(canonical(summary).encode()).hexdigest()
    _atomic_write(output / FILES[2], canonical(summary)+'\n')
    return summary


def _check_binding(summary):
    binding = Binding()
    binding.artifacts = summary['input_sha256']
    binding.check()
    if _code_binding() != summary['diagnostic_code_sha256']:
        raise ValueError('Diagnostic code binding changed')


def validate_diagnostics(output):
    output = Path(output).resolve()
    summary = _read(output / FILES[2])
    digest = summary.pop('summary_sha256')
    if hashlib.sha256(canonical(summary).encode()).hexdigest() != digest:
        raise ValueError('Diagnostic summary integrity mismatch')
    _check_binding(summary)
    for name in FILES[:2]:
        if sha256_file(output / name) != summary['output_sha256'][name]:
            raise ValueError('Diagnostic output hash mismatch')
    spec = summary['input_spec']
    if spec['mode'] == 'STRUCTURAL_RUN':
        rebuilt = prepare_run(spec['input_directory'], workspace=spec['workspace'], allow_holdout=spec['allow_holdout'])
    elif spec['mode'] == 'STRUCTURAL_CROPS':
        rebuilt = prepare_crops(spec['input_directory'], spec['benchmark'], workspace=spec['workspace'],
                                allow_exposed=spec['allow_exposed'])
    else:
        raise ValueError('Unknown diagnostic input mode')
    if (read_jsonl(output / FILES[0]) != rebuilt['manifest'] or
            read_jsonl(output / FILES[1]) != rebuilt['traces']):
        raise ValueError('Diagnostics differ from authoritative observations')
    expected_summary = {k: v for k, v in rebuilt.items() if k not in {'manifest', 'traces'}}
    if {k: v for k, v in summary.items() if k != 'output_sha256'} != expected_summary:
        raise ValueError('Diagnostic coverage or binding differs from authoritative observations')
    return {'valid': True, 'run_id': summary['run_id'], 'cloud_requests': 0}


def emit_run(input_dir, *, workspace, allow_holdout=False):
    return write_bundle(prepare_run(input_dir, workspace=workspace, allow_holdout=allow_holdout), input_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--run', type=Path)
    modes.add_argument('--crop-run', type=Path)
    modes.add_argument('--validate', type=Path)
    parser.add_argument('--benchmark', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--workspace', type=Path, default=Path.cwd())
    parser.add_argument('--allow-holdout', action='store_true')
    parser.add_argument('--allow-exposed-regression', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.validate:
            result = validate_diagnostics(args.validate)
        else:
            if not args.output or (args.crop_run and not args.benchmark):
                raise ValueError('--output required; saved crop replay also requires --benchmark')
            bundle = prepare_crops(args.crop_run, args.benchmark, workspace=args.workspace,
                allow_exposed=args.allow_exposed_regression) if args.crop_run else prepare_run(
                args.run, workspace=args.workspace, allow_holdout=args.allow_holdout)
            result = write_bundle(bundle, args.output)
        print(canonical({k: result[k] for k in ('run_id', 'cloud_requests')}))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'Structural diagnostics failed: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
