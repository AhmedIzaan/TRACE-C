import unittest

from src.ocr.selection import (
    NativeTextSignals,
    OCRSelectionPolicy,
    decide_ocr,
)


class OCRSelectionTests(unittest.TestCase):
    def test_reliable_native_text_skips_ocr(self):
        decision = decide_ocr(NativeTextSignals.from_text("Foundation notes and design criteria. " * 5))
        self.assertFalse(decision.should_ocr)
        self.assertTrue(decision.native_text_reliable)
        self.assertEqual(decision.reason_codes, ("NATIVE_TEXT_RELIABLE",))

    def test_zero_native_text_requests_ocr(self):
        decision = decide_ocr(NativeTextSignals.from_text(""))
        self.assertTrue(decision.should_ocr)
        self.assertIn("LOW_NATIVE_TEXT", decision.reason_codes)

    def test_corrupt_text_requests_ocr_even_when_long(self):
        text = "\ufffd" * 10 + "A" * 100
        decision = decide_ocr(
            NativeTextSignals.from_text(text),
            OCRSelectionPolicy(min_native_text_chars=80, max_replacement_ratio=0.02),
        )
        self.assertTrue(decision.should_ocr)
        self.assertIn("HIGH_REPLACEMENT_CHARACTER_RATIO", decision.reason_codes)

    def test_force_and_suppress_are_explicit(self):
        signals = NativeTextSignals.from_text("Good native text " * 20)
        self.assertEqual(decide_ocr(signals, force_ocr=True).reason_codes, ("MANUAL_FORCE",))
        self.assertEqual(decide_ocr(signals, suppress_ocr=True).reason_codes, ("MANUAL_SUPPRESS",))
        with self.assertRaises(ValueError):
            decide_ocr(signals, force_ocr=True, suppress_ocr=True)

    def test_signal_counts_are_validated(self):
        with self.assertRaises(ValueError):
            NativeTextSignals(native_text_chars=2, alphanumeric_chars=3)
