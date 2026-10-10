"""Independent diagnostics must explain failures without changing source evidence."""
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.evidence.extract_evidence import collect_evidence
from src.evidence.proposals import build_proposals
from src.ocr.artifacts import candidates_from_tokens
from src.ocr.disagreement import compare_region_tokens, ComparisonConfig
from src.ocr.paddle_backend import PaddleOCRBackend
from src.pipeline.run_structural import run_structural
from src.structural.diagnostics import build_diagnostics, canonical
from src.structural.run_diagnostics import (FILES, prepare_run, prepare_crops, replay_comparisons,
                                           write_bundle, validate_diagnostics)
from tests.evidence.test_evidence import fixture
from tests.evidence.test_table_hardening import cell
from tests.ocr.test_disagreement import token, region
from tests.ocr.test_integration import make_pdf, Predictor
from tests.ocr.test_run_secondary_ocr import FakeBackend


def primary(identifier, text, **updates):
    t = token(identifier, text).to_dict()
    t.update(project_id='controlled', role='structural', document_sha256='a'*64,
             source_path='source.pdf', hypothesis_role='PRIMARY', review_action='REVIEW',
             semantic_page_status='SUCCEEDED', coordinate_frame='ROTATED_PAGE_POINTS')
    t.update(updates)
    return t


def explain(tokens, comparisons=()):
    row = {**tokens[0], 'page': 1, 'sheet': '', 'page_type': 'STRUCTURAL_OR_DRAWING_SET',
           'document_type': 'STRUCTURAL_OR_DRAWING_SET'}
    candidates = candidates_from_tokens(tokens, row)
    tm = {t['token_id']: t for t in tokens}
    evidence = collect_evidence(candidates, tm)
    proposals = build_proposals(candidates, tm, evidence)
    return build_diagnostics([], tokens, candidates, evidence, proposals, comparisons)


def reasons(trace):
    return [trace['primary_blocker']]+trace['additional_prerequisites']


class DiagnosticExplanationTests(unittest.TestCase):
    def test_confidence_and_missing_subject_are_separate_prerequisites(self):
        p = primary('p', 'Mechanically compacted to a relative density of 90%.')
        s = token('s', p['text'], engine='ocr_doctr', confidence=.84).to_dict()
        comparison = replay_comparisons([p], [s])
        _, traces, _ = explain([p], comparison)
        trace = next(t for t in traces if t['source_context'] == p['text'])
        self.assertEqual(trace['primary_blocker']['category'], 'OCR_CONFIDENCE')
        self.assertIn('REQUIREMENT_SUBJECT_UNRESOLVED', [b['reason_code'] for b in reasons(trace)])
        self.assertEqual(p['review_action'], 'REVIEW')

    def test_conflict_is_recognition_not_confidence(self):
        p = primary('p', 'Concrete strength is 3000 psi.')
        s = token('s', 'Concrete strength is 8000 psi.', engine='ocr_doctr').to_dict()
        _, traces, _ = explain([p], replay_comparisons([p], [s]))
        self.assertEqual(traces[0]['primary_blocker']['category'], 'RECOGNITION')
        self.assertEqual(traces[0]['primary_blocker']['reason_code'], 'CRITICAL_READING_CONFLICT')

    def test_missing_comparison_is_unknown_not_a_guessed_confidence_failure(self):
        _, traces, _ = explain([primary('p', 'Concrete strength is 3000 psi.')])
        self.assertEqual(traces[0]['primary_blocker']['reason_code'], 'DIAGNOSTICS_UNAVAILABLE')

    def test_truncated_conditions_are_retained_after_the_first_confidence_gate(self):
        p = primary('p', 'All fill material shall be compacted to 90 percent of maximum density as determined by')
        s = token('s', p['text'], engine='ocr_doctr', confidence=.8).to_dict()
        _, traces, _ = explain([p], replay_comparisons([p], [s]))
        self.assertEqual(traces[0]['primary_blocker']['category'], 'OCR_CONFIDENCE')
        self.assertIn('TRUNCATED_REQUIREMENT_CONTEXT', [b['reason_code'] for b in reasons(traces[0])])

    def table(self, header='BASIC ALLOW', marker=True):
        values = [cell('title', 'ALLOW SOIL BEARING PRESSURES (PSF)'+(' *' if marker else ''), 0, 0,
                       table_column_span=2), cell('h', header, 1, 1),
                  cell('row', 'Footing', 2, 0), cell('v', '3000', 2, 1)]
        for t in values:
            t['role'] = 'structural'
            t['region_id'] = 'region-table'
            t['region_type'] = 'TABLE_OR_SCHEDULE'
        return values

    def test_table_unit_failure_precedes_supplemental_missing_footnote(self):
        _, traces, _ = explain(self.table())
        t = next(t for t in traces if t['table_cell'])
        self.assertEqual(t['primary_blocker']['category'], 'UNIT_ASSOCIATION')
        self.assertIn('TABLE_FOOTNOTE_UNRESOLVED', [b['reason_code'] for b in t['additional_prerequisites']])

    def test_table_footnote_is_first_blocker_with_a_valid_bearing_header(self):
        _, traces, _ = explain(self.table('MAXIMUM ALLOW (PSF)'))
        t = next(t for t in traces if t['table_cell'])
        self.assertEqual(t['primary_blocker']['reason_code'], 'TABLE_FOOTNOTE_UNRESOLVED')

    def test_dimension_column_does_not_inherit_bearing_title_footnote(self):
        values = self.table('MIN DEPT (IN)')
        values[-1]['text'] = '12'
        values[-1]['review_action'] = 'REVIEW'
        _, traces, _ = explain(values)
        t = next(t for t in traces if t['table_cell'])
        self.assertNotIn('TABLE_FOOTNOTE_UNRESOLVED', [b['reason_code'] for b in reasons(t)])

    def test_missing_row_and_unit_associations_are_distinct(self):
        values = self.table(marker=False)
        values[2]['text'] = '#4'
        _, traces, _ = explain(values)
        t = next(t for t in traces if t['table_cell'])
        self.assertEqual(t['primary_blocker']['category'], 'TABLE_CELL_ASSOCIATION')
        self.assertIn('UNIT_ASSOCIATION', {b['category'] for b in reasons(t)})

    def test_verification_failure_is_not_relabelled_as_recognition(self):
        candidate, tm = fixture('Concrete strength is 3000 psi.', 'concrete_strength', role='structural')
        record = collect_evidence([candidate], tm)[0]
        record.update(status='ABSTAIN', value=None, unit=None,
                      reason_codes=['LITERAL_GROUNDING_CHECK_FAILED'])
        _, traces, _ = build_diagnostics([], list(tm.values()), [candidate], [record], [])
        self.assertEqual(traces[0]['primary_blocker']['category'], 'VERIFICATION')

    def test_reproducible_order_and_no_input_mutation(self):
        values = self.table()
        original = copy.deepcopy(values)
        first = explain(values)
        second = explain(list(reversed(values)))
        self.assertEqual(canonical(first), canonical(second))
        self.assertEqual(values, original)

    def test_zero_token_skipped_failed_and_deferred_regions_stay_visible(self):
        pages = [{'document_id': 'doc', 'document_sha256': 'a'*64, 'project_id': 'p',
                  'source_path': 'source.pdf', 'coordinate_frame': 'ROTATED_PAGE_POINTS',
                  'page': i, 'page_width': 100, 'page_height': 200, 'ocr_status': status,
                  'unresolved_image_boxes': [[10, 10, 20, 20]] if i == 3 else []}
                 for i, status in enumerate(['REVIEW_REQUIRED', 'FAILED', 'SUCCEEDED'], start=1)]
        regions, traces, coverage = build_diagnostics(pages, [], [], [], [])
        self.assertEqual(len(regions), 4)
        self.assertTrue(any(t['primary_blocker']['category'] == 'COVERAGE' for t in traces))
        self.assertEqual(coverage['region_status_counts']['FAILED'], 1)
        self.assertFalse(coverage['engineering_completeness_verified'])
        gap = next(r for r in regions if r['origin'] == 'RASTER_GAP')
        self.assertEqual(gap['processing_status'], 'UNRESOLVED')


class DiagnosticArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source.pdf'
        self.output = self.root / 'run'
        (self.root / 'benchmarks/ocr').mkdir(parents=True)
        (self.root / 'benchmarks/ocr/benchmark_manifest.csv').write_text('document_sha256,split\n')
        make_pdf(self.source, ['GENERAL STRUCTURAL NOTES: Foundation construction shall use '
                              'the allowable bearing pressure of 2,000 psf.'])

    def run_native(self):
        return run_structural(self.source, self.output, project_id='controlled', workspace=self.root,
                              secondary='none', cache=self.root / 'cache')

    def test_native_structural_run_emits_valid_independent_source_bound_sidecars(self):
        result = self.run_native()
        self.assertNotIn('diagnostics', result)
        self.assertTrue(validate_diagnostics(self.output)['valid'])
        summary = json.loads((self.output / FILES[2]).read_text())
        self.assertIn(str(self.source), summary['input_sha256'])
        self.assertTrue(summary['diagnostic_code_sha256'])

    def test_existing_outputs_identical_with_hook_enabled_or_disabled(self):
        # Same source, output/cache paths and settings; clean only temporary runs.
        with patch('src.structural.run_diagnostics.emit_run'):
            baseline = self.run_native()
        before = {str(p.relative_to(self.output)): p.read_bytes() for p in self.output.rglob('*') if p.is_file()}
        shutil.rmtree(self.output)
        current = self.run_native()
        after = {str(p.relative_to(self.output)): p.read_bytes() for p in self.output.rglob('*')
                 if p.is_file() and p.name not in FILES}
        self.assertEqual(current, baseline)
        self.assertEqual(after, before)

    def test_diagnostic_failure_does_not_change_v1_result(self):
        with patch('src.structural.run_diagnostics.emit_run', side_effect=ValueError('unavailable')):
            with patch('sys.stderr', new_callable=io.StringIO) as stderr:
                result = self.run_native()
        self.assertEqual(result['input_scope'], 'STRUCTURAL_ONLY')
        self.assertIn('diagnostics unavailable', stderr.getvalue())
        self.assertTrue((self.output/'normalized_evidence/confirmed_evidence.jsonl').is_file())

    def test_ocr_canonical_outputs_unchanged_with_diagnostics(self):
        real = PaddleOCRBackend
        def backend(*args, **kwargs):
            return real(predictor=Predictor())
        def run():
            with patch('src.ocr.integration.PaddleOCRBackend', backend), patch(
                    'src.ocr.integration.DocTRBackend', lambda *a, **k: FakeBackend('Footing allowable bearing pressure is 8,000 psf.')):
                return run_structural(self.source, self.output, project_id='controlled', workspace=self.root,
                    pages=(1,), cache=self.root/'cache', table_backend='none')
        with patch('src.structural.run_diagnostics.emit_run'):
            baseline = run()
        before = {str(p.relative_to(self.output)): p.read_bytes() for p in self.output.rglob('*') if p.is_file()}
        shutil.rmtree(self.output)
        shutil.rmtree(self.root / 'cache')
        current = run()
        after = {str(p.relative_to(self.output)): p.read_bytes() for p in self.output.rglob('*')
                 if p.is_file() and p.name not in FILES}
        self.assertEqual(current, baseline)
        self.assertEqual(after, before)
        self.assertTrue(validate_diagnostics(self.output)['valid'])

    def test_source_tampering_rejected(self):
        self.run_native()
        self.source.write_bytes(self.source.read_bytes()+b'altered')
        with self.assertRaisesRegex(ValueError, 'input changed'):
            validate_diagnostics(self.output)

    def test_missing_artifact_explicit_and_not_successful_coverage(self):
        self.run_native()
        (self.output/'normalized_evidence/evidence_proposals.jsonl').unlink()
        bundle = prepare_run(self.output, workspace=self.root)
        self.assertIn('normalized_evidence/evidence_proposals.jsonl', bundle['coverage']['missing_artifacts'])
        self.assertTrue(all(r['processing_status'] != 'PROCESSED' for r in bundle['manifest']))
        alternate = self.root / 'missing-diagnostics'
        write_bundle(bundle, alternate)
        self.assertTrue(validate_diagnostics(alternate)['valid'])

    def test_wholly_missing_run_does_not_fabricate_pages(self):
        bundle = prepare_run(self.root/'absent', workspace=self.root)
        self.assertEqual(bundle['manifest'], [])
        self.assertEqual(bundle['traces'][0]['diagnostic_origin'], 'MISSING')
        self.assertIsNone(bundle['traces'][0]['source'])

    def test_diagnostic_rehashed_forgery_rejected_by_reconstruction(self):
        self.run_native()
        path = self.output/FILES[0]
        records = [json.loads(l) for l in path.read_text().splitlines()]
        records[0]['semantic_completeness_verified'] = True
        path.write_text(''.join(canonical(r)+'\n' for r in records))
        summary_path = self.output/FILES[2]
        summary = json.loads(summary_path.read_text())
        summary['output_sha256'][FILES[0]] = hashlib.sha256(path.read_bytes()).hexdigest()
        summary.pop('summary_sha256')
        summary['summary_sha256'] = hashlib.sha256(canonical(summary).encode()).hexdigest()
        summary_path.write_text(canonical(summary)+'\n')
        with self.assertRaisesRegex(ValueError, 'authoritative'):
            validate_diagnostics(self.output)

    def test_summary_tampering_rejected(self):
        self.run_native()
        path = self.output/FILES[2]
        summary = json.loads(path.read_text())
        summary['coverage']['engineering_completeness_verified'] = True
        path.write_text(canonical(summary))
        with self.assertRaisesRegex(ValueError, 'summary integrity'):
            validate_diagnostics(self.output)

    def test_same_inputs_produce_byte_identical_artifacts_in_fresh_destinations(self):
        self.run_native()
        bundle = prepare_run(self.output, workspace=self.root)
        a, b = self.root/'a', self.root/'b'
        write_bundle(copy.deepcopy(bundle), a)
        write_bundle(copy.deepcopy(bundle), b)
        self.assertEqual([ (a/n).read_bytes() for n in FILES], [(b/n).read_bytes() for n in FILES])

    def test_no_overwrite_and_no_cloud_or_ocr_initialization_in_diagnostic_replay(self):
        self.run_native()
        with patch('src.ocr.integration.PaddleOCRBackend', side_effect=AssertionError('OCR forbidden')):
            bundle = prepare_run(self.output, workspace=self.root)
        self.assertEqual(bundle['cloud_requests'], 0)
        with self.assertRaises(FileExistsError):
            write_bundle(bundle, self.output)

    def test_missing_comparisons_have_explicit_unknown_coverage(self):
        make_pdf(self.root/'short.pdf', ['Foundation'])
        real = PaddleOCRBackend
        with patch('src.ocr.integration.PaddleOCRBackend', lambda *a, **k: real(predictor=Predictor())):
            run_structural(self.root/'short.pdf', self.output, project_id='controlled', workspace=self.root,
                           secondary='none', cache=self.root/'cache', table_backend='none')
        bundle = prepare_run(self.output, workspace=self.root)
        self.assertIn('ocr_stages/secondary/ocr_comparisons.jsonl', bundle['coverage']['missing_artifacts'])
        self.assertTrue(any(t['primary_blocker']['reason_code'] == 'DIAGNOSTICS_UNAVAILABLE'
                            for t in bundle['traces']))

    def test_crop_replay_requires_explicit_authorization(self):
        with self.assertRaisesRegex(ValueError, 'allow-exposed'):
            prepare_crops('unused', 'unused', workspace=self.root)

    def test_missing_saved_crop_result_is_an_unprocessed_case(self):
        # Deliberately absent result/checkpoint: no recognition or truth inference.
        benchmark, saved = self.root/'benchmark', self.root/'saved'
        benchmark.mkdir()
        saved.mkdir()
        image = benchmark/'controlled.png'
        image.write_bytes(b'artificial hash-only crop fixture; never passed to OCR')
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        manifest = {'project_id': 'controlled', 'cases': [{'case_id': 'controlled', 'role': 'structural',
            'source_pdf': 'source.pdf', 'document_sha256': digest(self.source), 'image_file': image.name,
            'image_sha256': digest(image), 'page_number': 1, 'page_width_points': 300,
            'page_height_points': 240, 'bbox_pdf': [20, 20, 100, 100]}]}
        (benchmark/'manifest.json').write_text(canonical(manifest))
        (benchmark/'references.json').write_text('{}')
        freeze = {'manifest_sha256': digest(benchmark/'manifest.json'),
                  'references_sha256': digest(benchmark/'references.json')}
        (benchmark/'freeze.json').write_text(canonical(freeze))
        (saved/'policy.json').write_text(canonical({'manifest': freeze['manifest_sha256'],
            'references': freeze['references_sha256'], 'case_filter': ['controlled'], 'code': {}}))
        bundle = prepare_crops(saved, benchmark, workspace=self.root, allow_exposed=True)
        self.assertEqual(bundle['diagnostic_status'], 'INCOMPLETE')
        self.assertEqual(bundle['coverage']['selected_cases'], 1)
        self.assertEqual(len(bundle['coverage']['missing_artifacts']), 2)
        self.assertEqual(bundle['manifest'][0]['processing_status'], 'UNRESOLVED')
        self.assertEqual(bundle['manifest'][0]['origin'], 'REFERENCE_LOCALIZED_CROP')
        write_bundle(bundle, self.root/'crop-diagnostics')
        self.assertTrue(validate_diagnostics(self.root/'crop-diagnostics')['valid'])


if __name__ == '__main__':
    unittest.main()
