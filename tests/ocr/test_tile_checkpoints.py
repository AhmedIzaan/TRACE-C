"""Durable tile mechanics on artificial PDFs; never invoke real OCR/models."""
import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from src.ingestion.document_pair import create_structural_input
from src.ocr.checkpoints import Checkpoints, CheckpointError
from src.ocr.integration import IntegratedOCRConfig, run_pair_ocr
from src.ocr.models import OCRPageStatus
from src.ocr.paddle_backend import PaddleOCRBackend
from src.ocr.render_pages import write_render_manifest
from src.ocr.run_tiled_paddleocr import run_tiled_manifest, write_outputs
from src.ocr.tiling import TileConfig
from tests.ocr.test_run_tiled_paddleocr import make_record, ScaleSensitivePredictor


class CountingBackend(PaddleOCRBackend):
    def __init__(self, *, interrupt_after=None, fail_first=False, **kwargs):
        super().__init__(predictor=ScaleSensitivePredictor(), **kwargs)
        self.calls = []
        self.interrupt_after, self.fail_first = interrupt_after, fail_first

    def process_tile(self, *args, **kwargs):
        if self.interrupt_after is not None and len(self.calls) == self.interrupt_after:
            raise KeyboardInterrupt()
        self.calls.append(kwargs['tile_id'])
        if self.fail_first and len(self.calls) == 1:
            return self._result(args[2], OCRPageStatus.FAILED, processing_error='controlled failure')
        return super().process_tile(*args, **kwargs)


class SeamPredictor:
    def predict(self, input):
        import pymupdf
        pixels = pymupdf.Pixmap(input)
        x, y, width = self.geometry
        if width < 200:
            text = 'Complete seam line'
            polygon = [[0, 0], [pixels.width, 0], [pixels.width, pixels.height], [0, pixels.height]]
        elif y == 0 and x in (0, 150):
            text = 'Left fragment' if x == 0 else 'Right fragment'
            left = 200 - x
            polygon = [[left, 40], [left + 80, 40], [left + 80, 75], [left, 75]]
        else:
            return [{'res': {'dt_polys': [], 'dt_scores': [], 'rec_texts': [], 'rec_scores': [], 'rec_polys': []}}]
        return [{'res': {'dt_polys': [polygon], 'dt_scores': [.98],
            'rec_texts': [text], 'rec_scores': [.99], 'rec_polys': [polygon],
            'textline_orientation_angles': [0]}}]


class SeamBackend(CountingBackend):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.predictor = SeamPredictor()

    def process_tile(self, *args, **kwargs):
        self.predictor.geometry = (kwargs['x'], kwargs['y'], kwargs['width'])
        return super().process_tile(*args, **kwargs)


class TileCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.rendered, self.record = make_record(self.root)
        self.manifest = write_render_manifest([self.record], self.root / 'input')
        self.config = TileConfig(tile_width=300, tile_height=200, overlap_x=80, overlap_y=60)
        self.policy = {'fixture': 'tile-checkpoint'}

    def store(self, name='saved', resume=None, **kwargs):
        return Checkpoints(self.root / name, self.policy,
                           resume=self.root / resume if resume else None, **kwargs)

    def run_tiles(self, backend=None, store=None, **kwargs):
        return run_tiled_manifest(self.manifest, workspace=self.root, tile_cache=self.root / 'tiles',
            backend=backend or CountingBackend(), tile_config=self.config, checkpoints=store, **kwargs)

    def journal(self, name='saved'):
        return next(json.loads(p.read_text())['body'] for p in (self.root / name).glob('*.json')
                    if json.loads(p.read_text())['body']['key'].startswith('tiled-page:')
                    and json.loads(p.read_text())['body']['result'].get('schema') == 'TRACE_C_TILE_PAGE_STATE_V1')

    def interrupt(self, count=2):
        backend = CountingBackend(interrupt_after=count)
        with self.assertRaises(KeyboardInterrupt):
            self.run_tiles(backend, self.store())
        state = self.journal()['result']
        self.assertEqual(state['state'], 'INTERRUPTED')
        self.assertFalse(state['merge_complete'])
        self.assertEqual(len(state['completed_tile_ids']), count)
        return backend.calls

    def test_interrupt_after_n_resume_preserves_all_outputs_and_provenance(self):
        baseline = self.run_tiles()
        completed = self.interrupt()
        backend = CountingBackend()
        resumed = self.run_tiles(backend, self.store('resumed', 'saved'))
        self.assertFalse(set(completed) & set(backend.calls))
        self.assertEqual(len(backend.calls), len(baseline[0].tiles) - len(completed))
        self.assertEqual(baseline, resumed)
        first = write_outputs(baseline, self.root / 'first', render_manifest=self.manifest,
                              tile_config=self.config, backend=backend)
        second = write_outputs(resumed, self.root / 'second', render_manifest=self.manifest,
                               tile_config=self.config, backend=backend)
        for key in first:
            self.assertEqual(first[key].read_bytes(), second[key].read_bytes())
        self.assertEqual(self.journal('resumed')['result']['state'], 'COMPLETE')

    def test_resume_chain_copies_reused_tiles_before_second_interruption(self):
        completed = self.interrupt(1)
        second = CountingBackend(interrupt_after=1)
        with self.assertRaises(KeyboardInterrupt):
            self.run_tiles(second, self.store('second', 'saved'))
        last = CountingBackend()
        final = self.run_tiles(last, self.store('third', 'second'))
        self.assertFalse(set(completed + second.calls) & set(last.calls))
        self.assertEqual(final, self.run_tiles())

    def test_complete_tiles_resume_without_any_inference(self):
        first = self.run_tiles(store=self.store())
        backend = CountingBackend(interrupt_after=0)
        self.assertEqual(first, self.run_tiles(backend, self.store('resumed', 'saved')))
        self.assertEqual(backend.calls, [])

    def test_raw_tile_is_durable_before_next_tile_starts(self):
        store = self.store()
        backend = CountingBackend()
        original = backend.process_tile
        def check(*args, **kwargs):
            if backend.calls:
                saved = [json.loads(p.read_text())['body'] for p in store.output.glob('*.json')]
                self.assertTrue(any(b['result'].get('tokens') is not None and
                                    b['result']['context']['page_number'] == 1 for b in saved))
            return original(*args, **kwargs)
        with patch.object(backend, 'process_tile', side_effect=check), patch('src.ocr.checkpoints.os.fsync', wraps=os.fsync) as sync:
            self.run_tiles(backend, store)
        self.assertGreaterEqual(sync.call_count, 2 * len(backend.calls))
        self.assertFalse(list(store.output.glob('.*')))

    def test_tile_survives_crash_between_result_commit_and_journal_update(self):
        store = self.store()
        save = store.save
        def crash(key, result, **kwargs):
            if result.get('schema') == 'TRACE_C_TILE_PAGE_STATE_V1' and result['completed_tile_ids']:
                raise KeyboardInterrupt()
            return save(key, result, **kwargs)
        with patch.object(store, 'save', side_effect=crash), self.assertRaises(KeyboardInterrupt):
            self.run_tiles(store=store)
        backend = CountingBackend()
        resumed = self.run_tiles(backend, self.store('resumed', 'saved'))
        self.assertEqual(len(backend.calls), len(resumed[0].tiles) - 1)

    def test_failed_tiles_are_retried_but_completed_tiles_are_not(self):
        failed = CountingBackend(fail_first=True)
        self.run_tiles(failed, self.store())
        self.assertEqual(self.journal()['result']['state'], 'INCOMPLETE')
        backend = CountingBackend()
        resumed = self.run_tiles(backend, self.store('resumed', 'saved'))
        self.assertEqual(backend.calls, failed.calls[:1])
        self.assertEqual(resumed, self.run_tiles())

    def test_targeting_deferrals_remain_explicit_and_do_not_become_completed(self):
        self.run_tiles(store=self.store(), selected_boxes_pdf=[[-20, -20, -10, -10]])
        journal = self.journal()['result']
        self.assertEqual(journal['state'], 'INCOMPLETE')
        self.assertTrue(journal['merge_complete'])
        self.assertFalse(journal['completed_tile_ids'])
        self.assertEqual(len(journal['deferred_tile_ids']), journal['tile_count'])

    def test_corrupted_tile_result_rejected_before_new_inference(self):
        self.interrupt()
        path = next(p for p in (self.root / 'saved').glob('*.json')
                    if 'tokens' in json.loads(p.read_text())['body']['result'])
        value = json.loads(path.read_text())
        value['body']['result']['warnings'].append('forged')
        path.write_text(json.dumps(value))
        backend = CountingBackend()
        with self.assertRaisesRegex(CheckpointError, 'integrity mismatch'):
            self.run_tiles(backend, self.store('resumed', 'saved'))
        self.assertFalse(backend.calls)

    def test_malformed_checkpoint_is_rejected(self):
        self.interrupt()
        path = next(p for p in (self.root / 'saved').glob('*.json')
                    if 'tokens' in json.loads(p.read_text())['body']['result'])
        path.write_text('{truncated')
        with self.assertRaisesRegex(CheckpointError, 'malformed'):
            self.run_tiles(store=self.store('resumed', 'saved'))

    def test_changed_source_pdf_is_rejected(self):
        self.interrupt()
        (self.root / 'sheet.pdf').write_bytes(b'changed source')
        with self.assertRaisesRegex(CheckpointError, 'source PDF identity'):
            self.run_tiles(store=self.store('resumed', 'saved'))

    def test_changed_render_configuration_is_rejected(self):
        self.interrupt()
        values = json.loads(self.rendered.metadata_path.read_text())
        values['dpi'] = 400
        self.rendered.metadata_path.write_text(json.dumps(values))
        with self.assertRaisesRegex(CheckpointError, 'binding changed'):
            self.run_tiles(store=self.store('resumed', 'saved'))

    def test_changed_tile_geometry_is_rejected(self):
        self.interrupt()
        self.config = replace(self.config, tile_width=290)
        with self.assertRaisesRegex(CheckpointError, 'binding changed'):
            self.run_tiles(store=self.store('resumed', 'saved'))

    def test_changed_target_selection_is_rejected(self):
        self.interrupt()
        with self.assertRaisesRegex(CheckpointError, 'binding changed'):
            self.run_tiles(store=self.store('resumed', 'saved'), selected_boxes_pdf=[[0, 0, 1, 1]])

    def test_changed_policy_code_runtime_and_model_are_rejected(self):
        self.interrupt()
        for kind in ('policy', 'code', 'runtime', 'engine', 'model'):
            with self.subTest(kind=kind):
                store, backend = self.store('resumed-' + kind, 'saved'), CountingBackend()
                if kind == 'policy':
                    store.policy = {'fixture': 'different'}
                elif kind == 'code':
                    store.code['tiling.py'] = 'changed'
                elif kind == 'runtime':
                    store.runtime['PyMuPDF'] = 'changed'
                elif kind == 'engine':
                    backend.engine_version = 'changed'
                else:
                    backend.config = replace(backend.config, text_recognition_model_name='changed')
                with self.assertRaisesRegex(CheckpointError, 'binding changed'):
                    self.run_tiles(backend, store)
                self.assertFalse(backend.calls)

    def test_changed_weight_bytes_rejected_even_with_same_size_and_mtime(self):
        weights = self.root / 'weights'
        weights.mkdir()
        path = weights / 'model.pdiparams'
        path.write_bytes(b'original')
        self.run_tiles(store=self.store(weight_roots=[weights]))
        before = path.stat()
        path.write_bytes(b'modified')
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        with self.assertRaisesRegex(CheckpointError, 'binding changed'):
            self.run_tiles(store=self.store('resumed', 'saved', weight_roots=[weights]))

    def test_symlink_resume_store_rejected(self):
        self.interrupt()
        (self.root / 'linked').symlink_to(self.root / 'saved', target_is_directory=True)
        with self.assertRaisesRegex(CheckpointError, 'symlink'):
            self.run_tiles(store=self.store('resumed', 'linked'))

    def test_write_failure_stops_before_next_inference(self):
        backend = CountingBackend()
        with patch('src.ocr.checkpoints.os.fsync', side_effect=OSError('controlled disk failure')):
            with self.assertRaisesRegex(CheckpointError, 'durable write failed'):
                self.run_tiles(backend, self.store())
        self.assertFalse(backend.calls)

    def test_rehashed_wrong_context_is_rejected(self):
        self.interrupt()
        path = next(p for p in (self.root / 'saved').glob('*.json')
                    if 'tokens' in json.loads(p.read_text())['body']['result'])
        value = json.loads(path.read_text())
        value['body']['result']['context']['document_id'] = 'forged'
        value['sha256'] = hashlib.sha256(json.dumps(value['body'], sort_keys=True).encode()).hexdigest()
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(CheckpointError, 'invalid|provenance'):
            self.run_tiles(store=self.store('resumed', 'saved'))

    def test_seam_interruption_and_replay_preserve_stitching_provenance(self):
        baseline = self.run_tiles(SeamBackend())
        self.assertTrue(baseline[0].result.tokens[0].stitching_source_token_ids)
        total = len(baseline[0].tiles)
        with self.assertRaises(KeyboardInterrupt):
            self.run_tiles(SeamBackend(interrupt_after=total), self.store())
        backend = SeamBackend()
        resumed = self.run_tiles(backend, self.store('resumed', 'saved'))
        self.assertEqual(resumed, baseline)
        self.assertEqual(len(backend.calls), 1)
        self.assertTrue(backend.calls[0].startswith('tile-seam-'))
        replay = SeamBackend(interrupt_after=0)
        self.assertEqual(resumed, self.run_tiles(replay, self.store('replay', 'resumed')))
        self.assertFalse(replay.calls)

    def test_corrupted_seam_checkpoint_is_not_swallowed_as_reading_warning(self):
        self.run_tiles(SeamBackend(), self.store())
        seam_id = self.journal()['result']['completed_seam_ids'][0]
        path = next(p for p in (self.root / 'saved').glob('*.json')
                    if json.loads(p.read_text())['body']['key'].endswith(seam_id))
        payload = json.loads(path.read_text())
        payload['body']['result']['warnings'].append('forged')
        path.write_text(json.dumps(payload))
        with self.assertRaisesRegex(CheckpointError, 'integrity mismatch'):
            self.run_tiles(SeamBackend(), self.store('resumed', 'saved'))

    def test_resume_cannot_overwrite_prior_checkpoint_directory(self):
        self.interrupt()
        with self.assertRaisesRegex(CheckpointError, 'fresh, non-overlapping'):
            self.run_tiles(store=self.store('saved', 'saved'))

    def test_missing_tile_checkpoint_reprocesses_only_that_tile(self):
        first = self.run_tiles(store=self.store())
        tile_id = first[0].tiles[0][0].tile_id
        path = next(p for p in (self.root / 'saved').glob('*.json')
                    if json.loads(p.read_text())['body']['key'].endswith(tile_id))
        path.unlink()
        backend = CountingBackend()
        self.assertEqual(first, self.run_tiles(backend, self.store('resumed', 'saved')))
        self.assertEqual(backend.calls, [tile_id])

    def test_partial_observations_reused_without_changing_review_status(self):
        class Partial(CountingBackend):
            def process_tile(self, *args, **kwargs):
                return replace(super().process_tile(*args, **kwargs),
                    status=OCRPageStatus.PARTIAL, warnings=('CONTROLLED_PARTIAL',))
        first = self.run_tiles(Partial(), self.store())
        self.assertEqual(first[0].result.status, OCRPageStatus.PARTIAL)
        backend = Partial(interrupt_after=0)
        self.assertEqual(first, self.run_tiles(backend, self.store('resumed', 'saved')))
        self.assertFalse(backend.calls)

    def test_durable_write_failure_after_completed_tile_stops_further_inference(self):
        backend, store = CountingBackend(), self.store()
        save = store.save
        def fail(key, result, **kwargs):
            if 'tokens' in result and len(backend.calls) == 2:
                with patch('src.ocr.checkpoints.os.replace', side_effect=OSError('controlled failure')):
                    return save(key, result, **kwargs)
            return save(key, result, **kwargs)
        with patch.object(store, 'save', side_effect=fail):
            with self.assertRaisesRegex(CheckpointError, 'durable write failed'):
                self.run_tiles(backend, store)
        self.assertEqual(len(backend.calls), 2)
        resumed = CountingBackend()
        self.run_tiles(resumed, self.store('resumed', 'saved'))
        self.assertNotIn(backend.calls[0], resumed.calls)
        self.assertIn(backend.calls[1], resumed.calls)
        self.assertFalse(list(store.output.glob('.*')))

    def test_compatible_new_render_of_changed_source_is_rejected_by_page_binding(self):
        self.interrupt()
        import pymupdf
        from src.ocr.rendering import render_pdf_page
        source = self.root / 'sheet.pdf'
        with pymupdf.open(source) as document:
            document[0].insert_text((10, 10), 'Changed source')
            replacement = self.root / 'replacement.pdf'
            document.save(replacement)
        replacement.replace(source)
        rendered = render_pdf_page(source, 1, self.root / 'new-renders')
        record = rendered.metadata.to_dict()
        record.update(image_path=str(rendered.image_path), metadata_path=str(rendered.metadata_path),
                      document_id=self.record['document_id'], document_type=self.record['document_type'])
        self.manifest = write_render_manifest([record], self.root / 'new-input')
        with self.assertRaisesRegex(CheckpointError, 'binding changed'):
            self.run_tiles(store=self.store('resumed', 'saved'))

    def test_standalone_cli_interrupt_resume_uses_existing_checkpoint_store(self):
        import contextlib
        import io
        from src.ocr.run_tiled_paddleocr import main
        initial, resumed = self.root / 'cli-initial', self.root / 'cli-resumed'
        options = ['--render-manifest', str(self.manifest), '--workspace', str(self.root),
            '--tile-cache', str(self.root / 'tiles'), '--model-cache', str(self.root / 'models'),
            '--tile-width', '300', '--tile-height', '200', '--overlap-x', '80', '--overlap-y', '60']
        backend = CountingBackend(interrupt_after=2)
        with contextlib.redirect_stdout(io.StringIO()), patch('sys.argv', ['ocr', *options, '--output', str(initial)]), \
                patch('src.ocr.run_tiled_paddleocr.PaddleOCRBackend', return_value=backend):
            with self.assertRaises(KeyboardInterrupt):
                main()
        new = CountingBackend()
        with contextlib.redirect_stdout(io.StringIO()), patch('sys.argv', ['ocr', *options, '--output', str(resumed),
                '--resume-from', str(initial)]), patch('src.ocr.run_tiled_paddleocr.PaddleOCRBackend', return_value=new), \
                patch('src.ocr.run_tiled_paddleocr.model_artifact_hashes', return_value={}):
            self.assertEqual(main(), 0)
        self.assertFalse(set(backend.calls) & set(new.calls))
        self.assertTrue((resumed / 'tiled_run.json').is_file())
        self.assertTrue((initial / 'checkpoints').is_dir())

    def test_structural_integration_resume_reuses_partial_page_tiles(self):
        source = create_structural_input(self.root / 'sheet.pdf', project_id='controlled', workspace=self.root)
        config = IntegratedOCRConfig(secondary='none', large_sheet_points=1,
            selected_pages=('structural:1',), tiles=self.config)
        interrupted = CountingBackend(interrupt_after=2)
        with self.assertRaises(KeyboardInterrupt):
            run_pair_ocr(source, self.root / 'initial', workspace=self.root, config=config,
                cache_root=self.root / 'cache', primary_factory=lambda: interrupted)
        backend = CountingBackend()
        run_pair_ocr(source, self.root / 'resumed-run', workspace=self.root, config=config,
            cache_root=self.root / 'cache', primary_factory=lambda: backend,
            resume_from=self.root / 'initial')
        self.assertFalse(set(interrupted.calls) & set(backend.calls))
        run_pair_ocr(source, self.root / 'full-run', workspace=self.root, config=config,
            cache_root=self.root / 'cache', primary_factory=lambda: CountingBackend())
        for name in ('ocr_tokens.jsonl', 'evidence_candidates.jsonl', 'ocr_review_queue.jsonl'):
            self.assertEqual((self.root / 'full-run' / name).read_bytes(),
                             (self.root / 'resumed-run' / name).read_bytes())
        a = json.loads((self.root / 'full-run/ocr_run_summary.json').read_text())
        b = json.loads((self.root / 'resumed-run/ocr_run_summary.json').read_text())
        self.assertEqual(a['primary'], b['primary'])


if __name__ == '__main__':
    unittest.main()
