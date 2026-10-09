import unittest
import pymupdf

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

    def page_signals(self, boxes, *, rotation=0):
        document = pymupdf.open()
        self.addCleanup(document.close)
        page = document.new_page(width=600, height=800)
        page.insert_textbox((35, 230, 565, 450), "Readable foundation criteria and construction notes. " * 10, fontsize=10)
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 80, 80))
        pixmap.clear_with(40)
        for box in boxes:
            page.insert_image(box, stream=pixmap.tobytes('png'), keep_proportion=False)
        page.set_rotation(rotation)
        return NativeTextSignals.from_page(page, page.get_text('text'))

    def test_disconnected_small_images_do_not_add_up_to_full_page_ocr(self):
        signals = self.page_signals([(30, 30, 570, 100), (40, 540, 200, 680), (380, 540, 540, 680)])
        self.assertGreater(signals.uncovered_image_fraction, .10)
        self.assertLess(signals.largest_uncovered_image_fraction, .10)
        decision = decide_ocr(signals)
        self.assertFalse(decision.should_ocr)
        self.assertTrue(decision.native_text_reliable)
        self.assertTrue(decision.image_review_required)
        self.assertIn('SMALL_RASTER_REGIONS_DEFERRED', decision.reason_codes)
        self.assertEqual(len(signals.uncovered_image_boxes), 3)

    def test_large_raster_with_readable_native_title_still_requires_ocr(self):
        signals = self.page_signals([(20, 460, 580, 760)])
        self.assertTrue(decide_ocr(signals).should_ocr)
        self.assertIn('UNREAD_IMAGE_CONTENT_WITH_NATIVE_TEXT', decide_ocr(signals).reason_codes)

    def test_touching_image_tiles_are_one_large_region(self):
        signals = self.page_signals([(20, 500, 300, 650), (300, 500, 580, 650)])
        self.assertGreater(signals.largest_uncovered_image_fraction, .10)
        self.assertTrue(decide_ocr(signals).should_ocr)

    def test_rotation_preserves_region_selection(self):
        boxes = [(20, 500, 580, 750)]
        normal, rotated = self.page_signals(boxes), self.page_signals(boxes, rotation=90)
        self.assertEqual(normal.uncovered_image_fraction, rotated.uncovered_image_fraction)
        self.assertEqual(decide_ocr(normal).should_ocr, decide_ocr(rotated).should_ocr)

    def test_aggregate_only_callers_remain_conservative(self):
        signals = NativeTextSignals(200, 150, uncovered_image_fraction=.20)
        self.assertTrue(decide_ocr(signals).should_ocr)

    def test_small_raster_is_not_declared_irrelevant_or_ignored(self):
        signals = self.page_signals([(50, 500, 150, 550)])
        self.assertFalse(decide_ocr(signals).should_ocr)
        self.assertTrue(decide_ocr(signals).image_review_required)
        self.assertTrue(decide_ocr(signals, force_ocr=True).should_ocr)

    def test_invalid_component_measurement_rejected(self):
        with self.assertRaises(ValueError):
            NativeTextSignals(200, 150, uncovered_image_fraction=.05, largest_uncovered_image_fraction=.10)

    def test_native_only_geometry_fast_path_does_not_extract_text_again(self):
        class Page:
            rect = pymupdf.Rect(0, 0, 600, 800)
            def get_image_info(self):
                return []
            def get_text(self, *args, **kwargs):
                raise AssertionError('Native-only page must not repeat text extraction')
        signals = NativeTextSignals.from_page(Page(), 'Reliable native notes. ' * 10)
        self.assertFalse(decide_ocr(signals).should_ocr)

    def test_paragraph_whitespace_cannot_cover_raster_notes(self):
        class Page:
            rect = pymupdf.Rect(0, 0, 600, 800)
            rotation_matrix = pymupdf.Matrix(1, 1)
            def get_image_info(self):
                return [{'bbox': (20, 30, 580, 750)}]
            def get_text(self, *args, **kwargs):
                return {'blocks': [{'type': 0, 'bbox': (20, 30, 580, 750), 'lines': [
                    {'bbox': (20, 30, 580, 50), 'spans': [{'text': 'Readable title'}]},
                    {'bbox': (20, 730, 580, 750), 'spans': [{'text': 'Readable footer'}]},
                ]}]}
        signals = NativeTextSignals.from_page(Page(), 'Readable title and footer. ' * 10)
        self.assertGreater(signals.largest_uncovered_image_fraction, .10)
        self.assertTrue(decide_ocr(signals).should_ocr)
