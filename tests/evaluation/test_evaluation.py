import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.evaluation.metrics import edit_distance, polygon_iou, summarize, text_scores, threshold_grid
from src.evaluation.run_evaluation import run
from src.ocr.models import OCRSource, OCRToken
from tests.ocr import test_benchmark_validation as benchmark_fixtures


class MetricsTests(unittest.TestCase):
    def test_levenshtein_characters_and_words(self):
        self.assertEqual(edit_distance("kitten", "sitting"), 3)
        self.assertEqual(edit_distance(["a", "b"], ["b"]), 1)
        self.assertEqual(edit_distance("", "abc"), 3)

    def test_critical_numeric_error_is_not_hidden_by_low_cer(self):
        scores = text_scores("Allowable bearing pressure is 3,000 psf", "Allowable bearing pressure is 8,000 psf")
        self.assertEqual(scores["character_errors"], 1)
        self.assertFalse(scores["numbers_exact"])
        self.assertFalse(scores["critical_exact"])

    def test_units_symbols_and_qualifiers_are_scored_separately(self):
        for reference, prediction, field in [("3000 psf", "3000 psi", "units"),
                  ("#4 @ 12 inches", "4 at 12 inches", "symbols"), ("minimum 12 inches", "maximum 12 inches", "qualifiers")]:
            scores = text_scores(reference, prediction)
            self.assertTrue(scores[field + "_eligible"])
            self.assertFalse(scores[field + "_exact"])

    def test_order_duplicates_and_missing_predictions_matter(self):
        self.assertFalse(text_scores("12 16 12", "12 12 16")["numbers_exact"])
        self.assertFalse(text_scores("12 feet", "")["critical_exact"])

    def test_only_case_and_whitespace_are_normalized(self):
        self.assertTrue(text_scores("Bearing   PRESSURE", "bearing pressure")["exact"])
        self.assertFalse(text_scores("3000", "3,000")["exact"])
        self.assertFalse(text_scores("3.00", "3.0")["numbers_exact"])

    def test_convex_polygon_iou_is_not_bounding_box_overlap(self):
        box = [(0, 0), (2, 0), (2, 2), (0, 2)]
        diamond = [(1, 0), (2, 1), (1, 2), (0, 1)]
        self.assertAlmostEqual(polygon_iou(box, box), 1)
        self.assertAlmostEqual(polygon_iou(box, diamond), .5)
        self.assertAlmostEqual(polygon_iou(box, list(reversed(diamond))), .5)
        self.assertEqual(polygon_iou(box, [(3, 3), (4, 3), (4, 4), (3, 4)]), 0)

    def row(self, reference="3000 psf", prediction="3000 psf", confidence=.99):
        return {"status": "SCORED", "confidence": confidence, "detected": True, "polygon_iou": 1.,
                "inference_seconds": 1., "process_peak_rss_bytes": 123, **text_scores(reference, prediction)}

    def test_empty_metrics_are_null_not_perfect(self):
        summary = summarize([])
        self.assertIsNone(summary["cer"])
        self.assertIsNone(summary["localized_detection_recall"])
        self.assertIsNone(summary["numbers"]["exact_match"])
        self.assertIsNone(summary["confidence"]["ece"])

    def test_failed_and_unknown_cases_are_not_scored_as_successes(self):
        rows = [self.row(), {"status": "FAILED"}, {"status": "UNSCORED_CHALLENGE"}, {"status": "BACKEND_UNAVAILABLE"}]
        summary = summarize(rows)
        self.assertEqual(summary["attempts"], 4)
        self.assertEqual(summary["scored"], 1)

    def test_confidence_calibration_includes_high_confidence_errors(self):
        summary = summarize([self.row(prediction="8000 psf", confidence=1.)])
        self.assertEqual(summary["confidence"]["brier"], 1.)
        self.assertEqual(summary["confidence"]["ece"], 1.)

    def test_insufficient_samples_cannot_select_a_safe_threshold(self):
        report = threshold_grid([self.row()] * 10)
        self.assertIsNone(report["selected_threshold"])
        self.assertFalse(report["production_policy_changed"])

    def test_threshold_grid_excludes_errors_and_preserves_abstention(self):
        report = threshold_grid([self.row(confidence=.99)] * 299 + [self.row(prediction="8000 psf", confidence=.91)])
        self.assertEqual(report["selected_threshold"], .95)
        self.assertEqual(report["grid"][0]["critical_errors"], 1)
        self.assertEqual(report["grid"][3]["accepted"], 0)

    def test_zero_critical_samples_are_not_safe_calibration(self):
        report = threshold_grid([self.row(reference="notes", prediction="notes")])
        self.assertEqual(report["critical_support"], 0)
        self.assertIsNone(report["selected_threshold"])

    def test_missing_reading_counts_as_abstention_not_full_coverage(self):
        report = threshold_grid([self.row(), self.row(prediction="", confidence=None)])
        self.assertEqual(report["critical_support"], 2)
        self.assertEqual(report["scored_confidence_support"], 1)
        self.assertEqual(report["grid"][0]["coverage"], .5)


class FakeReader:
    engine_version = "test-double"
    runtime_versions = {}
    def process_region(self, request):
        polygon = request.region.polygon_pdf
        token = OCRToken("test-token", request.context.document_id, request.context.document_name,
                         request.context.page_number, "Geotechnical bearing pressure 3,000 psf", polygon, .99,
                         "fake", "test-double", OCRSource.OCR)
        return SimpleNamespace(tokens=(token,), warnings=())

    def process_tile(self, path, render, context, **kwargs):
        polygon = render.transform.pixel_to_pdf_polygon([(kwargs["x"], kwargs["y"]),
                  (kwargs["x"] + kwargs["width"], kwargs["y"]),
                  (kwargs["x"] + kwargs["width"], kwargs["y"] + kwargs["height"]),
                  (kwargs["x"], kwargs["y"] + kwargs["height"])])
        token = OCRToken("test-token", context.document_id, context.document_name, context.page_number,
                         "Geotechnical bearing pressure 3,000 psf", polygon, .99, "fake", "test-double", OCRSource.OCR)
        return SimpleNamespace(tokens=(token,), warnings=(), processing_error=None)


class EvaluationRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.benchmark = benchmark_fixtures.OCRBenchmarkValidationTests().make_benchmark(self.root)
        self.factories = {name: FakeReader for name in ("paddle", "doctr", "tesseract")}

    def evaluate(self, output="dev", phase="DEVELOPMENT", **kwargs):
        return run(self.benchmark, self.root / output, phase=phase, workspace=self.root,
                   factories=self.factories, **kwargs)

    def test_completed_development_freeze_then_holdout(self):
        dev = self.evaluate()
        holdout = self.evaluate("holdout", "HOLDOUT", frozen_policy=self.root / "dev/frozen_policy.json")
        self.assertFalse(dev["release_ready"])
        self.assertIsNone(dev["evidence_precision"])
        self.assertIsNone(holdout["development_calibration"])
        self.assertTrue(any(p["status"] == "UNSCORED_CHALLENGE" for p in holdout["coverage"]))
        self.assertEqual(dev["backends"]["paddle"]["scored"], 1)

    def test_holdout_requires_completed_development_policy(self):
        with self.assertRaisesRegex(ValueError, "frozen"):
            self.evaluate("holdout", "HOLDOUT")
        self.assertFalse((self.root / "holdout").exists())

    def test_changed_settings_are_rejected_before_holdout(self):
        self.evaluate()
        with self.assertRaisesRegex(ValueError, "settings changed"):
            self.evaluate("holdout", "HOLDOUT", frozen_policy=self.root / "dev/frozen_policy.json", controls_per_page=9)

    def test_tampered_development_report_is_rejected(self):
        self.evaluate()
        (self.root / "dev/evaluation_report.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Development evaluation"):
            self.evaluate("holdout", "HOLDOUT", frozen_policy=self.root / "dev/frozen_policy.json")

    def test_reference_tampering_invalidates_freeze(self):
        self.evaluate()
        with (self.benchmark / "ocr_reference.jsonl").open("a") as stream:
            stream.write("\n")
        with self.assertRaisesRegex(ValueError, "references or settings changed"):
            self.evaluate("holdout", "HOLDOUT", frozen_policy=self.root / "dev/frozen_policy.json")

    def test_unavailable_backend_is_not_a_success(self):
        def missing():
            raise RuntimeError("Install missing backend")
        self.factories["tesseract"] = missing
        report = self.evaluate()
        self.assertEqual(report["backends"]["tesseract"]["scored"], 0)
        self.assertIn("tesseract", report["unavailable_backends"])

    def test_overwrite_is_rejected_to_preserve_frozen_runs(self):
        self.evaluate()
        with self.assertRaises(FileExistsError):
            self.evaluate()

    def test_benchmark_and_output_overlap_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "benchmark"):
            run(self.benchmark, self.benchmark, phase="DEVELOPMENT", workspace=self.root)

    def test_changed_backend_identity_cannot_pass_holdout_freeze(self):
        self.evaluate()
        class ChangedReader(FakeReader):
            engine_version = "changed-model-version"
        self.factories["paddle"] = ChangedReader
        with self.assertRaisesRegex(ValueError, "versions/model weights changed"):
            self.evaluate("holdout", "HOLDOUT", frozen_policy=self.root / "dev/frozen_policy.json")
        self.assertFalse((self.root / "holdout/evaluation_report.json").exists())

    def test_render_failure_is_visible_and_does_not_become_a_pass(self):
        with patch("src.evaluation.run_evaluation.render_pdf_page", side_effect=ValueError("Controlled render budget failure")):
            report = self.evaluate()
        self.assertEqual(report["backends"]["paddle"]["scored"], 0)
        self.assertEqual(report["backends"]["paddle"]["statuses"], {"RENDER_FAILED": 1})
        self.assertFalse(report["release_ready"])
