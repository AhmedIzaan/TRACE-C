"""Controlled safety tests; these are never real-document benchmark evidence."""
import unittest
from dataclasses import replace

from src.ocr.disagreement import ComparisonConfig, compare_region_tokens, normalize_reading, selection_reasons
from src.ocr.models import OCRSource, OCRToken
from src.ocr.regions import DocumentRegion, RegionRoute, RegionSource, RegionType


def region():
    return DocumentRegion("region-test", "doc-test", 1, RegionType.GENERAL_NOTES,
                          RegionRoute.PADDLEOCR_TEXT, ((0, 0), (200, 0), (200, 100), (0, 100)),
                          RegionSource.TRACE_C_HEURISTIC, None, None, ())


def token(identifier, text, engine="ocr_paddleocr", confidence=0.99, x=10, y=10, width=100):
    return OCRToken(identifier, "doc-test", "test.pdf", 1, text,
                    ((x, y), (x + width, y), (x + width, y + 15), (x, y + 15)),
                    confidence, engine, "test-double", OCRSource.OCR,
                    region_id=region().region_id, region_type=region().region_type.value,
                    region_polygon_pdf=region().polygon_pdf)


class DisagreementTests(unittest.TestCase):
    def compare(self, left, right):
        return compare_region_tokens(region(), left, right, ComparisonConfig())

    def test_higher_confidence_cannot_silently_resolve_number(self):
        results = self.compare((token("a", "3,000 psf", confidence=0.96),),
                               (token("b", "8,000 psf", "ocr_doctr", 1.0),))
        self.assertEqual(results[0]["agreement"], "DISAGREEMENT")
        self.assertEqual(results[0]["review_action"], "REVIEW")
        self.assertEqual(results[0]["reason_code"], "CRITICAL_READING_CONFLICT")
        self.assertEqual(results[0]["chosen_token_ids"], [])
        self.assertEqual(results[0]["primary_text"], "3,000 psf")

    def test_units_signs_decimal_and_feet_inches_remain_significant(self):
        for left, right in (("4,000 psi", "4,000 psf"), ("-12 ft", "12 ft"),
                            ("12.5", "125"), ("3'", '3"'), ("#5 @ 12", "#5 @ 18")):
            with self.subTest(left=left, right=right):
                result = self.compare((token("a", left),), (token("b", right, "ocr_doctr"),))[0]
                self.assertEqual(result["review_action"], "REVIEW")
                self.assertEqual(result["chosen_token_ids"], [])

    def test_low_confidence_critical_agreement_still_requires_review(self):
        results = self.compare((token("a", "4,000 psi", confidence=0.91),),
                               (token("b", "4,000 psi", "ocr_doctr"),))
        self.assertEqual(results[0]["agreement"], "AGREEMENT")
        self.assertEqual(results[0]["review_action"], "REVIEW")
        self.assertEqual(results[0]["chosen_token_ids"], [])

    def test_low_confidence_classification_code_agreement_requires_review(self):
        for text in ("D", "SM"):
            with self.subTest(text=text):
                result = self.compare((token("a", text, confidence=.92),),
                                      (token("b", text, "ocr_doctr"),))[0]
                self.assertTrue(result["critical"])
                self.assertEqual(result["review_action"], "REVIEW")

    def test_word_to_line_alignment_keeps_primary_without_inventing_token(self):
        left = (token("a", "4,000 psi", width=120),)
        right = (token("b", "4,000", "ocr_doctr", x=12, width=60),
                 token("c", "psi", "ocr_doctr", x=78, y=12, width=35))
        result = self.compare(left, right)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["agreement"], "AGREEMENT")
        self.assertEqual(result[0]["review_action"], "KEEP_PRIMARY")
        self.assertEqual(result[0]["chosen_token_ids"], ["a"])

    def test_matching_text_at_different_locations_does_not_agree(self):
        result = self.compare((token("a", "12"),), (token("b", "12", "ocr_doctr", y=60),))
        self.assertEqual({item["agreement"] for item in result}, {"PRIMARY_ONLY", "SECONDARY_ONLY"})
        self.assertTrue(all(item["review_action"] == "REVIEW" for item in result))

    def test_failed_engine_abstains(self):
        result = compare_region_tokens(region(), (token("a", "12"),), (), ComparisonConfig(), secondary_failed=True)
        self.assertEqual(result[0]["review_action"], "ABSTAIN")
        self.assertEqual(result[0]["agreement"], "SECONDARY_FAILED")

    def test_tall_secondary_box_cannot_bridge_separate_primary_lines(self):
        tall = replace(token('tall', '3000 psi 5000 psi', 'ocr_doctr'),
                       polygon_pdf=((10, 8), (110, 8), (110, 70), (10, 70)))
        result = self.compare((token('a', '3000 psi', y=10), token('b', '5000 psi', y=50)), (tall,))
        self.assertTrue(all(r['review_action'] == 'REVIEW' for r in result))
        self.assertTrue(all(len(r['primary_token_ids']) <= 1 for r in result))

    def test_same_engine_cannot_be_reported_as_independent_agreement(self):
        with self.assertRaisesRegex(ValueError, "independent"):
            self.compare((token("a", "12"),), (token("b", "12"),))

    def test_case_and_whitespace_normalization_is_conservative(self):
        self.assertEqual(normalize_reading("  GENERAL\n NOTES "), "general notes")
        self.assertNotEqual(normalize_reading("1,000"), normalize_reading("1000"))
        self.assertNotEqual(normalize_reading("O"), normalize_reading("0"))

    def test_selection_is_selective_and_critical_low_confidence_cannot_be_disabled(self):
        config = ComparisonConfig(check_critical_regions=False)
        self.assertEqual(selection_reasons(region(), (token("a", "General notes"),), config), ())
        low = token("b", "4,000 psi", confidence=0.92)
        self.assertIn("LOW_CONFIDENCE_CRITICAL_READING", selection_reasons(region(), (low,), config))
        self.assertIn("CRITICAL_OR_HIGH_VALUE_REGION", selection_reasons(region(), (replace(low, confidence=1.0),), ComparisonConfig()))


if __name__ == "__main__":
    unittest.main()
