"""Artificial mechanics fixtures only; never project evidence/reference answers."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pymupdf as fitz

from src.evaluation.crop_benchmark import (prepare, freeze, read, write, run, worker,
    score_case, CropTransform, BenchmarkCropRaster, validate_references)
from src.ocr.paddle_backend import PaddleOCRBackend
from src.ocr.models import OCRPageContext
from src.ocr.rendering import sha256_file
from tests.ocr.test_integration import Predictor


class CropBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ('geo.pdf', 'struct.pdf'):
            with fitz.open() as document:
                page = document.new_page(width=300, height=240)
                page.insert_text((25, 55), 'Allowable bearing pressure is 2,000 psf.', fontsize=9)
                document.save(self.root / name)
        self.selection = self.root / 'selection.json'
        self.benchmark = self.root / 'benchmark'
        write(self.selection, {'schema_version': 1, 'project_id': 'controlled', 'documents': {
            role: {'source_pdf': name, 'sha256': sha256_file(self.root / name)}
            for role, name in [('geotechnical', 'geo.pdf'), ('structural', 'struct.pdf')]}, 'cases': [
                {'case_id': 'controlled', 'role': 'geotechnical', 'page_number': 1,
                 'bbox_pdf': [15, 30, 285, 100], 'mode': 'native', 'category': 'native_text',
                 'included_kinds': ['bearing_pressure']}]})

    def prepare(self):
        return prepare(self.selection, self.benchmark, self.root)

    def reviewed(self, *, unresolved=False):
        refs = read(self.benchmark / 'reference_template.json')
        refs['reference_status'] = 'SOURCE_CHECKED_DIAGNOSTIC'
        refs['cases'][0].update(review_status='SOURCE_CHECKED', reviewer='CONTROLLED_TEST_FIXTURE',
            source_transcript='Allowable bearing pressure is 2,000 psf.', exhaustive_included_kinds=True,
            expected_outcome='UNRESOLVED' if unresolved else 'FOUND', expected_claims=[] if unresolved else [
                {'kind': 'bearing_pressure', 'value': '2000', 'unit': 'psf',
                 'source_quote': 'Allowable bearing pressure is 2,000 psf.', 'conditions': []}])
        return refs

    def result(self):
        case = read(self.benchmark / 'manifest.json')['cases'][0]
        job = {**case, 'project_id': 'controlled', 'image_path': str(self.benchmark / case['image_file'])}
        write(self.root / 'job.json', job)
        worker(self.root / 'job.json', self.root / 'result.json', self.root)
        return case, read(self.root / 'result.json')

    def test_prepare_has_real_crop_but_never_generates_answers(self):
        self.assertEqual(self.prepare()['cases_prepared'], 1)
        refs = read(self.benchmark / 'reference_template.json')
        self.assertEqual(refs['cases'][0]['expected_claims'], [])
        self.assertIsNone(refs['cases'][0]['source_transcript'])
        with self.assertRaises(ValueError):
            freeze(self.benchmark, self.benchmark / 'reference_template.json')

    def test_budget_is_enforced_before_output_creation(self):
        with self.assertRaises(ValueError):
            prepare(self.selection, self.benchmark, self.root, max_pixels=1)
        self.assertFalse(self.benchmark.exists())

    def test_bad_source_hash_and_reserved_data_rejected(self):
        spec = read(self.selection)
        spec['documents']['geotechnical']['sha256'] = '0' * 64
        write(self.selection, spec)
        with self.assertRaises(ValueError):
            self.prepare()
        spec['documents']['geotechnical']['source_pdf'] = 'test_data/geo.pdf'
        write(self.selection, spec)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_invalid_case_path_and_outside_page_rejected(self):
        spec = read(self.selection)
        spec['cases'][0]['case_id'] = '../unsafe'
        write(self.selection, spec)
        with self.assertRaises(ValueError):
            self.prepare()
        spec['cases'][0]['case_id'] = 'safe'
        spec['cases'][0]['bbox_pdf'] = [10, 10, 500, 500]
        write(self.selection, spec)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_freeze_is_immutable_and_hash_bound(self):
        self.prepare()
        refs = self.reviewed()
        write(self.root / 'reviewed.json', refs)
        freeze(self.benchmark, self.root / 'reviewed.json')
        with self.assertRaises(FileExistsError):
            freeze(self.benchmark, self.root / 'reviewed.json')
        refs['cases'][0]['expected_claims'][0]['source_quote'] = 'Imaginary requirement'
        with self.assertRaises(ValueError):
            validate_references(read(self.benchmark / 'manifest.json'), refs)

    def test_native_worker_preserves_original_source_citations(self):
        self.prepare()
        case, result = self.result()
        self.assertEqual(result['status'], 'SUCCEEDED')
        found = [r for r in result['evidence'] if r['status'] == 'FOUND']
        self.assertTrue(found)
        self.assertTrue(all(r['document_sha256'] == case['document_sha256'] for r in found))
        score = score_case(case, self.reviewed()['cases'][0], result)
        self.assertEqual((score['true_positives'], score['false_positives'], score['false_negatives']), (1, 0, 0))

    def test_duplicate_prediction_cannot_inflate_recall(self):
        self.prepare()
        case, result = self.result()
        result['evidence'] *= 2
        score = score_case(case, self.reviewed()['cases'][0], result)
        self.assertEqual(score['true_positives'], 1)
        self.assertEqual(score['false_positives'], 1)

    def test_structured_cell_score_checks_each_grounded_literal_not_flattened_prose(self):
        from tests.evidence.test_table_hardening import cell
        from src.evidence.tables import table_records
        tokens = {t['token_id']:t for t in (cell('h', 'Concrete strength (psi)', 0, 1),
                  cell('l','Footing',1,0),cell('v','3000',1,1))}
        record = table_records(tokens)[0]
        case = {'included_kinds':['concrete_strength'], 'document_sha256':'a'*64,'page_number':1,
                'case_id':'controlled','role':'structural','category':'table','mode':'ocr'}
        quote = 'Footing | Concrete strength (psi) | 3000'
        ref = {'expected_claims':[{'kind':'concrete_strength','value':'3000','unit':'psi',
                                  'source_quote':quote,'conditions':['Footing']}], 'source_transcript':quote}
        result = {'status':'SUCCEEDED','tokens':list(tokens.values()),'evidence':[record]}
        self.assertTrue(score_case(case,ref,result)['correct'])
        changed = json.loads(json.dumps(result))
        changed['evidence'][0]['citations'][0]['text'] = 'Concrete strength (ksi)'
        self.assertFalse(score_case(case,ref,changed)['correct'])

    def test_native_mode_filter_leaves_ocr_explicitly_untested(self):
        self.prepare()
        write(self.root / 'refs.json', self.reviewed())
        freeze(self.benchmark, self.root / 'refs.json')
        manifest = read(self.benchmark / 'manifest.json')
        refs = read(self.benchmark / 'references.json')
        manifest['cases'][0]['mode'] = 'ocr'
        with patch('src.evaluation.crop_benchmark.frozen_inputs', return_value=(manifest,refs)), \
             patch('src.evaluation.crop_benchmark.subprocess.Popen', side_effect=AssertionError('No inference')):
            report = run(self.benchmark,self.root/'run',self.root,allow_exposed=True,native_only=True)
        self.assertEqual(report['tested_cases'],0)
        self.assertEqual(report['statuses'],{'NOT_RUN_MODE_FILTER':1})
        self.assertEqual(report['false_negatives'],1)

    def test_wrong_value_unit_conditions_and_citation_are_not_correct(self):
        self.prepare()
        case, result = self.result()
        ref = self.reviewed()['cases'][0]
        for key, value in [('unit', 'psi'), ('value', '9999'), ('quote', 'Invented source text'),
                           ('document_sha256', '0' * 64), ('comparison_ready', True)]:
            changed = json.loads(json.dumps(result))
            changed['evidence'][0][key] = value
            score = score_case(case, ref, changed)
            self.assertFalse(score['correct'])
        ref['expected_claims'][0]['conditions'] = ['unpreserved material condition']
        self.assertFalse(score_case(case, ref, result)['correct'])

    def test_timeout_or_empty_reading_never_counts_as_safe_abstention(self):
        self.prepare()
        case = read(self.benchmark / 'manifest.json')['cases'][0]
        ref = self.reviewed(unresolved=True)['cases'][0]
        for status in ('TIMEOUT', 'FAILED', 'NOT_RUN_TIME_BUDGET', 'NO_NATIVE_TEXT', 'REVIEW_REQUIRED'):
            score = score_case(case, ref, {'status': status})
            self.assertFalse(score['safe_unresolved'])
            self.assertFalse(score['correct'])

    def test_unreviewed_or_changed_frozen_input_cannot_run(self):
        self.prepare()
        with self.assertRaises(ValueError):
            run(self.benchmark, self.root / 'run', self.root)
        write(self.root / 'refs.json', self.reviewed())
        freeze(self.benchmark, self.root / 'refs.json')
        refs = read(self.benchmark / 'references.json')
        refs['cases'][0]['expected_claims'][0]['value'] = '9999'
        write(self.benchmark / 'references.json', refs)
        with self.assertRaises(ValueError):
            run(self.benchmark, self.root / 'run', self.root, allow_exposed=True)

    def test_timed_runner_preserves_progress_and_kills_owned_worker(self):
        self.prepare()
        write(self.root / 'refs.json', self.reviewed())
        freeze(self.benchmark, self.root / 'refs.json')
        fake = unittest.mock.Mock()
        fake.pid = 123456
        fake.wait.side_effect = [__import__('subprocess').TimeoutExpired('controlled', .01), 0]
        with patch('src.evaluation.crop_benchmark.subprocess.Popen', return_value=fake), \
             patch('src.evaluation.crop_benchmark.os.killpg') as terminate:
            report = run(self.benchmark, self.root / 'run', self.root, per_case_seconds=.01, total_seconds=1, allow_exposed=True)
        terminate.assert_called_once()
        self.assertEqual(report['statuses'], {'TIMEOUT': 1})
        self.assertEqual(report['false_negatives'], 1)
        self.assertTrue((self.root / 'run/progress.json').is_file())

    def test_real_native_subprocess_run_and_resume(self):
        self.prepare()
        write(self.root / 'refs.json', self.reviewed())
        freeze(self.benchmark, self.root / 'refs.json')
        report = run(self.benchmark, self.root / 'run', self.root, per_case_seconds=20, total_seconds=30, allow_exposed=True)
        self.assertEqual(report['true_positives'], 1)
        self.assertEqual(report['tested_cases'], 1)
        with patch('src.evaluation.crop_benchmark.subprocess.Popen', side_effect=AssertionError('Must reuse completed inference')):
            resumed = run(self.benchmark, self.root / 'run', self.root, per_case_seconds=20, total_seconds=30, allow_exposed=True, resume=True)
        self.assertEqual(resumed['true_positives'], 1)
        result = read(self.root / 'run/controlled.result.json')
        result['evidence'][0]['value'] = '9999'
        write(self.root / 'run/controlled.result.json', result)
        with self.assertRaises(ValueError):
            run(self.benchmark, self.root / 'run', self.root, per_case_seconds=20, total_seconds=30, allow_exposed=True, resume=True)

    def test_crop_transform_and_paddle_adapter_do_not_scale_to_whole_page(self):
        self.prepare()
        case = read(self.benchmark / 'manifest.json')['cases'][0]
        image = self.benchmark / case['image_file']
        raster = BenchmarkCropRaster('render-benchmark-controlled', 1, 300, 240,
            case['pixel_width'], case['pixel_height'], case['dpi'], case['image_sha256'], tuple(case['pixel_origin']))
        backend = PaddleOCRBackend(predictor=Predictor(polygon=[[10, 10], [150, 10], [150, 50], [10, 50]]))
        result = backend.process_tile(image, raster, OCRPageContext('controlled', 'geo.pdf', 1, 300, 240, 'GEOTECHNICAL'),
            tile_id='tile-controlled', tile_sha256=case['image_sha256'], x=0, y=0,
            width=case['pixel_width'], height=case['pixel_height'], is_blank=False)
        self.assertIsNone(result.processing_error)
        self.assertAlmostEqual(result.tokens[0].polygon_pdf[0][0], (10 + case['pixel_origin'][0]) * 72 / 300)
        from src.ocr.doctr_backend import DocTRBackend
        from src.ocr.regions import DocumentRegion, RegionCrop, RegionRoute, RegionSource, RegionType
        from src.ocr.secondary_backend import SecondaryRegionInput
        from tests.ocr.test_secondary_backends import FakeDocTR, doctr_payload
        context = OCRPageContext('controlled', 'geo.pdf', 1, 300, 240, 'GEOTECHNICAL')
        region = DocumentRegion('region-controlled', 'controlled', 1, RegionType.OTHER_TEXT,
            RegionRoute.PADDLEOCR_TEXT, ((15, 30), (285, 30), (285, 100), (15, 100)),
            RegionSource.TRACE_C_HEURISTIC, None, 'CONTROLLED_CROP', ())
        crop = RegionCrop('crop-controlled', region.region_id, raster.render_id, image,
            case['image_sha256'], 0, 0, case['pixel_width'], case['pixel_height'], False)
        request = SecondaryRegionInput(context, region, crop, raster)
        secondary = DocTRBackend(model_cache=self.root / 'models', predictor=FakeDocTR(doctr_payload(request)))
        value = secondary.process_region(request).tokens[0]
        self.assertAlmostEqual(value.polygon_pdf[0][0], (case['pixel_width'] * .1 + case['pixel_origin'][0]) * 72 / 300)

    def test_rotated_fractional_crop_uses_displayed_coordinates(self):
        with fitz.open(self.root / 'geo.pdf') as document:
            document[0].set_rotation(90)
            document.save(self.root / 'rotated.pdf')
        spec = read(self.selection)
        spec['documents']['geotechnical'] = {'source_pdf': 'rotated.pdf', 'sha256': sha256_file(self.root / 'rotated.pdf')}
        spec['cases'][0]['bbox_pdf'] = [30.2, 20.1, 150.4, 100.9]
        write(self.selection, spec)
        self.prepare()
        case = read(self.benchmark / 'manifest.json')['cases'][0]
        self.assertEqual(case['page_width_points'], 240)
        transform = CropTransform(300, tuple(case['pixel_origin']))
        point = transform.pixel_to_pdf_polygon([(0, 0)])[0]
        self.assertLessEqual(abs(point[0] - 30.2), 72 / 300)
        self.assertLessEqual(abs(point[1] - 20.1), 72 / 300)
