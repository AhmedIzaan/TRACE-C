"""Controlled literal applicability observations, not independently reviewed truth."""
import copy
import unittest

from src.evidence.extract_evidence import extract_candidate
from src.evidence.grounding import verify_claim
from src.evidence.schema import validate_record
from tests.evidence.test_evidence import fixture


class BearingApplicabilityTests(unittest.TestCase):
    def record(self, text, **updates):
        candidate, tokens = fixture(text, "allowable_bearing_pressure", **updates)
        tokens["header"] = {**tokens["t1"], "token_id": "header",
                            "text": "Geotechnical Evaluation October 11, 2016 Project No. 1",
                            "polygon_pdf": [[0, 30], [100, 30], [100, 65], [0, 65]]}
        record = extract_candidate(candidate, tokens)[0]
        return record, tokens

    def test_literal_section_date_foundation_dimensions_and_adjustments(self):
        text = ("5.3.1.1 An allowable bearing capacity of 4,000 psf may be used for design of "
                "continuous and perimeter footings 12 inches deep and 12 inches wide, and pad footings "
                "24 inches square and 12 inches deep. This value may be increased by 300 psf for each "
                "additional 12 inches in depth to a maximum value of 5,000 psf. Additionally, an increase "
                "of one-third may be applied for short-term loads. 5.3.1.2 Passive pressure is 300 psf.")
        record, tokens = self.record(text)
        context = record["applicability_context"]
        self.assertEqual(record["value"], "4000")
        self.assertEqual(context["section_labels"][0]["text"], "5.3.1.1")
        self.assertEqual(context["page_header_dates"][0]["text"], "October 11, 2016")
        self.assertEqual([t["text"] for t in context["foundation_types"]],
                         ["continuous and perimeter footings", "pad footings"])
        self.assertIn("24 inches square", context["design_clauses"][0]["text"])
        self.assertEqual(len(context["adjustment_clauses"]), 2)
        self.assertNotIn("Passive pressure", str(context))
        self.assertEqual(context["status"], "UNRESOLVED")
        self.assertFalse(record["comparison_ready"])
        self.assertTrue(verify_claim(record, record["source_context"], tokens))
        validate_record(record)

    def test_never_inherits_another_page_date_or_foundation_type(self):
        record, tokens = self.record("a. Design Values: Allowable bearing pressure is 2000 psf for dead")
        tokens["header"]["page_number"] = 2
        tokens["other"] = {**tokens["header"], "text": "Continuous foundations October 11, 2016"}
        candidate, _ = fixture(record["source_context"], "allowable_bearing_pressure")
        record = extract_candidate(candidate, tokens)[0]
        context = record["applicability_context"]
        self.assertEqual(context["page_header_dates"], [])
        self.assertEqual(context["foundation_types"], [])
        self.assertIn("SOURCE_PASSAGE_MAY_BE_TRUNCATED", context["unresolved_reasons"])

    def test_conflicting_header_dates_are_retained_not_ranked(self):
        record, tokens = self.record("Allowable bearing pressure is 2000 psf.")
        tokens["header2"] = {**tokens["header"], "token_id": "header2",
                              "text": "Report Date September 11, 2019"}
        candidate, _ = fixture(record["source_context"], "allowable_bearing_pressure")
        context = extract_candidate(candidate, tokens)[0]["applicability_context"]
        self.assertEqual(len(context["page_header_dates"]), 2)
        self.assertIn("MULTIPLE_HEADER_DATES_NO_GOVERNING_DATE_SELECTED", context["unresolved_reasons"])

    def test_unsafe_body_or_other_document_dates_are_not_header_dates(self):
        for updates in ({"review_action": "REVIEW"}, {"hypothesis_role": "SECONDARY"},
                        {"document_sha256": "b" * 64}, {"page_number": 2},
                        {"polygon_pdf": [[0, 300], [100, 300], [100, 340], [0, 340]]},
                        {"source": "OCR", "review_action": "KEEP_PRIMARY"}):
            with self.subTest(updates=updates):
                record, tokens = self.record("Allowable bearing pressure is 2000 psf.")
                tokens["header"].update(updates)
                candidate, _ = fixture(record["source_context"], "allowable_bearing_pressure")
                self.assertEqual(extract_candidate(candidate, tokens)[0]["applicability_context"]["page_header_dates"], [])

    def test_metadata_and_citation_tampering_cannot_pass_grounding(self):
        record, tokens = self.record("5.3.1.1 Allowable bearing pressure is 2000 psf for pad footings.")
        for field in ("section_labels", "page_header_dates", "foundation_types", "design_clauses"):
            for mutation in ("text", "polygon", "page"):
                altered = copy.deepcopy(record)
                entry = altered["applicability_context"][field][0]
                if mutation == "text":
                    entry["text"] = "INVENTED_TEST_ONLY"
                elif mutation == "polygon":
                    entry["citations"][0]["polygon_pdf"][0][0] = 999
                else:
                    entry["page_number"] = True
                self.assertFalse(verify_claim(altered, record["source_context"], tokens))
        altered = copy.deepcopy(record)
        del altered["applicability_context"]
        self.assertFalse(verify_claim(altered, record["source_context"], tokens))

    def test_cannot_mark_unresolved_bearing_as_comparison_ready(self):
        record, _ = self.record("Allowable bearing pressure is 2000 psf.")
        with self.assertRaisesRegex(ValueError, "review-only"):
            validate_record({**record, "comparison_ready": True})

    def test_unrelated_decimal_is_not_a_section_label(self):
        record, _ = self.record("Concrete strength is 4.5 ksi. Allowable bearing pressure is 2000 psf.")
        self.assertEqual(record["applicability_context"]["section_labels"], [])

    def test_conditional_bearing_keeps_context_but_abstains(self):
        record, _ = self.record("If approved, allowable bearing pressure is 2000 psf for pad footings.")
        self.assertEqual(record["status"], "ABSTAIN")
        self.assertEqual(record["applicability_context"]["status"], "UNRESOLVED")
        self.assertIsNone(record["value"])


if __name__ == "__main__":
    unittest.main()
