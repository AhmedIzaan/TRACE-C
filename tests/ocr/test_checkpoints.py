"""Controlled interruption/restart checks; no real-document accuracy claims."""
import json
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace

from src.ocr.checkpoints import Checkpoints
from src.ocr.integration import IntegratedOCRConfig, run_pair_ocr
from src.ocr.paddle_backend import PaddleOCRBackend
from tests.ocr import test_integration as fixtures
from tests.ocr.test_integration import Predictor, records
from tests.ocr.test_run_secondary_ocr import FakeBackend


class CheckpointIntegrityTests(unittest.TestCase):
    def test_policy_and_integrity_changes_are_rejected_and_failures_retried(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = Checkpoints(root / "saved", {"source": "a"})
            store.save("page", {"value": 1}, reusable=True)
            resume = Checkpoints(root / "new", {"source": "a"}, resume=root / "saved")
            self.assertEqual(resume.load("page"), {"value": 1})
            with self.assertRaisesRegex(ValueError, "binding changed"):
                Checkpoints(root / "new", {"source": "b"}, resume=root / "saved").load("page")
            path = store.path(root / "saved", "page")
            payload = json.loads(path.read_text())
            payload["body"]["result"]["value"] = 999
            path.write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                resume.load("page")
            store.save("failed", {"error": "INTERRUPTED"}, reusable=False)
            self.assertIsNone(resume.load("failed"))

    def test_changed_model_weights_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            weights = root / "weights"
            weights.mkdir()
            model = weights / "model.pt"
            model.write_bytes(b"controlled-test-weight")
            store = Checkpoints(root / "saved", {}, weight_roots=[weights])
            store.save("page", {}, reusable=True)
            model.write_bytes(b"changed-test-weight")
            with self.assertRaisesRegex(ValueError, "binding changed"):
                Checkpoints(root / "new", {}, resume=root / "saved", weight_roots=[weights]).load("page")


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.IntegrationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root

    def test_interrupted_primary_resumes_without_repeating_completed_page(self):
        pair = self.fixture.pair(geo=["Foundation", "Foundation two"])
        class Interrupted(Predictor):
            def predict(self, input):
                if self.calls == 1:
                    raise KeyboardInterrupt()
                return super().predict(input)
        with self.assertRaises(KeyboardInterrupt):
            self.fixture.run_pair(pair, predictor=Interrupted())
        new = Predictor()
        output = self.root / "resumed"
        summary = run_pair_ocr(pair, output, workspace=self.root,
                              config=IntegratedOCRConfig(secondary="none"), cache_root=self.root / "cache",
                              resume_from=self.fixture.output,
                              primary_factory=lambda: PaddleOCRBackend(predictor=new))
        self.assertEqual(new.calls, 1)
        self.assertEqual(summary["resume"]["reused_pages"], 1)
        tokens = records(output / "ocr_tokens.jsonl")
        self.assertEqual(len(tokens), len({t["token_id"] for t in tokens}))

    def test_interrupted_secondary_resumes_completed_page_and_region_inference(self):
        pair = self.fixture.pair(geo=["Foundation", "Foundation two"])
        class Interrupted(FakeBackend):
            def process_region(self, request):
                if self.calls == 1:
                    raise KeyboardInterrupt()
                return super().process_region(request)
        with self.assertRaises(KeyboardInterrupt):
            self.fixture.run_pair(pair, IntegratedOCRConfig(), secondary_factory=lambda: Interrupted(Predictor().text))
        backend = FakeBackend(Predictor().text)
        def forbidden():
            self.fail("Completed primary inference must not run again")
        summary = run_pair_ocr(pair, self.root / "resumed", workspace=self.root,
                              config=IntegratedOCRConfig(), cache_root=self.root / "cache",
                              resume_from=self.fixture.output, primary_factory=forbidden,
                              secondary_factory=lambda: backend)
        self.assertEqual(summary["resume"]["reused_pages"], 3)
        self.assertEqual(backend.calls, 1)
        self.assertTrue(summary["secondary"])

    def test_complete_resume_is_lazy_and_changed_settings_refused(self):
        pair = self.fixture.pair(structural=["Foundation"])
        config = IntegratedOCRConfig(secondary="none")
        self.fixture.run_pair(pair, config)
        def forbidden():
            self.fail("Completed inference must be reused")
        summary = run_pair_ocr(pair, self.root / "resumed", workspace=self.root, config=config,
                              cache_root=self.root / "cache", resume_from=self.fixture.output,
                              primary_factory=forbidden)
        self.assertEqual(summary["resume"]["reused_pages"], 2)
        with self.assertRaisesRegex(ValueError, "binding changed"):
            run_pair_ocr(pair, self.root / "changed", workspace=self.root,
                         config=replace(config, selected_pages=("structural:1",)),
                         cache_root=self.root / "cache", resume_from=self.fixture.output)


if __name__ == "__main__":
    unittest.main()
