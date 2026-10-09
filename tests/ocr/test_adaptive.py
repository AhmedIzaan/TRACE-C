import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from src.ocr.adaptive import AdaptiveConfig, retry_words
from src.ocr.disagreement import ComparisonConfig, confidence_sufficient
from src.ocr.doctr_backend import DocTRBackend, DocTRConfig
from tests.ocr.test_secondary_backends import make_request, FakeDocTR, doctr_payload


class AdaptiveTests(unittest.TestCase):
    def test_config_round_trip_used_by_evaluation_workers(self):
        config = DocTRConfig(adaptive=AdaptiveConfig(max_words=7))
        restored = DocTRConfig(**asdict(config))
        self.assertEqual(restored.adaptive.max_words, 7)
        self.assertEqual(restored.config_id, config.config_id)

    def exercise(self, readings, **settings):
        with tempfile.TemporaryDirectory() as directory:
            request = make_request(Path(directory))
            original = DocTRBackend(model_cache=Path(directory), predictor=FakeDocTR(doctr_payload(request))).process_region(request).tokens[0]
            original = replace(original, confidence=.5)
            calls = []
            def recognize(images):
                calls.append(images)
                return readings
            tokens, attempts, warnings = retry_words(request, (original,), recognize, AdaptiveConfig(**settings))
            return original, tokens[0], attempts, warnings, calls

    def test_stable_rereading_preserves_original_and_uses_minimum(self):
        original, token, attempts, _, calls = self.exercise([('24', .99), ('24', .97)])
        self.assertEqual(token.confidence, .97)
        self.assertEqual(token.polygon_pdf, original.polygon_pdf)
        self.assertEqual(attempts[0]['original_confidence'], .5)
        self.assertEqual(attempts[0]['status'], 'STABLE_REREADING')
        self.assertEqual(len(calls[0]), 2)

    def test_changed_digit_or_fraction_is_not_a_correction(self):
        for readings in ([('24', .99), ('21', .99)], [('21', .99), ('21', .99)], [('2/4', .99), ('2/4', .99)]):
            original, token, attempts, _, _ = self.exercise(readings)
            self.assertEqual(token, original)
            self.assertEqual(attempts[0]['status'], 'CONFLICT')

    def test_invalid_scores_do_not_replace_readings(self):
        for score in (float('nan'), float('inf'), -1, 2):
            original, token, attempts, warnings, _ = self.exercise([('24', score), ('24', .99)])
            self.assertEqual(token, original)
            self.assertEqual(attempts[0]['status'], 'FAILED')
            self.assertIn('ADAPTIVE_RECOGNITION_FAILED', warnings)

    def test_limits_and_opt_out_prevent_inference(self):
        for config in ({'enabled':False}, {'max_crop_pixels':1}, {'max_word_pixels':1}):
            original, token, _, _, calls = self.exercise([], **config)
            self.assertEqual(token, original)
            self.assertFalse(calls)

    def test_config_rejects_unbounded_values(self):
        for config in ({'max_words':0}, {'max_words':1.5}, {'max_seconds':float('nan')}, {'max_word_pixels':-1}):
            with self.assertRaises(ValueError):
                AdaptiveConfig(**config)

    def test_confidence_is_granularity_aware_but_negation_is_critical(self):
        original, _, _, _, _ = self.exercise([], enabled=False)
        ordinary = replace(original, text='compacted', confidence=.92)
        number = replace(original, text='90%', confidence=.98)
        self.assertTrue(confidence_sufficient((ordinary, number), ComparisonConfig()))
        self.assertFalse(confidence_sufficient((replace(ordinary, text='not'), number), ComparisonConfig()))
        self.assertFalse(confidence_sufficient((replace(ordinary, text='compacted 90%'),), ComparisonConfig()))
