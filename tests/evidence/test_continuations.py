"""Artificial continuation safety fixtures, not production evidence or QA truth."""
import copy
import unittest

from src.evidence.continuations import continuation_candidates, supported_continuation
from src.evidence.extract_evidence import extract_candidate
from src.evidence.grounding import verify_claim
from tests.evidence.test_evidence import fixture


class FootingContinuationTests(unittest.TestCase):
    def tokens(self):
        _, tokens = fixture(
            "Isolated pad foundations should be embedded a minimum of 12 inches below adjacent",
            "footing_width")
        tokens["t1"]["polygon_pdf"] = [[108, 100], [560, 100], [560, 140], [108, 140]]
        tokens["t2"] = {**tokens["t1"], "token_id": "t2",
                        "text": "grade of the recommended bearing material and be a minimum of 2 feet in width.",
                        "polygon_pdf": [[72, 143], [560, 143], [560, 170], [72, 170]]}
        return tokens

    def test_explicit_foundation_embedment_variants(self):
        for subject in ("Foundations", "Isolated pad foundations", "Spread footings", "Continuous foundations"):
            for verb in ("should be embedded", "shall be embedded", "must extend"):
                text = f"{subject} {verb} a minimum of 12 inches below adjacent grade."
                candidate, tokens = fixture(text, "footing_embedment")
                record = extract_candidate(candidate, tokens)[0]
                self.assertEqual((record["status"], record["kind"], record["value"]),
                                 ("FOUND", "footing_embedment", "12"))
                self.assertTrue(verify_claim(record, record["source_context"], tokens))

    def test_full_compound_sentence_extracts_width_without_borrowed_subject(self):
        text = ("Foundations should be embedded a minimum of 12 inches below adjacent grade "
                "and be a minimum of 2 feet in width.")
        candidate, tokens = fixture(text, "footing")
        found = [r for r in extract_candidate(candidate, tokens) if r["status"] == "FOUND"]
        self.assertEqual({(r["kind"], r["value"]) for r in found},
                         {("footing_embedment", "12"), ("footing_width", "24")})
        self.assertTrue(all("Foundations" in r["quote"] for r in found))
        candidate, tokens = fixture("Isolated pad foundations should be a minimum of 2 feet in width.", "footing_width")
        self.assertEqual(extract_candidate(candidate, tokens)[0]["value"], "24")

    def test_conditional_previous_sentence_does_not_change_independent_item(self):
        text = ("The bearing value may increase when transient loads are included. "
                "b. Isolated pad foundations should be embedded a minimum of 12 inches below adjacent grade.")
        candidate, tokens = fixture(text, "footing_embedment")
        self.assertEqual(extract_candidate(candidate, tokens)[0]["status"], "FOUND")
        candidate, tokens = fixture("If approved, foundations should be embedded 12 inches below grade.", "footing_embedment")
        self.assertEqual(extract_candidate(candidate, tokens)[0]["status"], "ABSTAIN")

    def test_two_block_width_has_exact_citations_and_deterministic_candidate(self):
        tokens = self.tokens()
        candidates = continuation_candidates(tokens)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates, continuation_candidates(dict(reversed(list(tokens.items())))))
        record = extract_candidate(candidates[0], tokens)[0]
        self.assertEqual((record["status"], record["value"], record["unit"]), ("FOUND", "24", "in"))
        self.assertEqual([c["token_id"] for c in record["citations"]], ["t1", "t2"])
        self.assertTrue(verify_claim(record, record["source_context"], tokens))
        altered = copy.deepcopy(record)
        altered["citations"].reverse()
        self.assertFalse(verify_claim(altered, record["source_context"], tokens))

    def test_rejects_other_pages_columns_paragraph_gaps_tables_and_unsafe_readings(self):
        mutations = ({"page_number": 2}, {"role": "structural"}, {"document_sha256": "b" * 64},
                     {"source": "OCR", "review_action": "KEEP_PRIMARY"}, {"review_action": "REVIEW"},
                     {"hypothesis_role": "SECONDARY"}, {"semantic_page_status": "FAILED"},
                     {"table_id": "table", "table_row_index": 0, "table_column_index": 1},
                     {"region_id": "other"},
                     {"polygon_pdf": [[72, 160], [560, 160], [560, 190], [72, 190]]},
                     {"polygon_pdf": [[600, 143], [900, 143], [900, 170], [600, 170]]})
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                tokens = self.tokens()
                tokens["t2"].update(mutation)
                self.assertFalse(supported_continuation(list(tokens.values())))
                self.assertEqual(continuation_candidates(tokens), [])

    def test_rejects_unrelated_text_new_bullet_and_intervening_block(self):
        for text in ("c. Grade beams should be a minimum of 2 feet in width.",
                     "Slab width is a minimum of 2 feet.",
                     "grade. A walkway should be a minimum of 2 feet in width."):
            tokens = self.tokens()
            tokens["t2"]["text"] = text
            self.assertEqual(continuation_candidates(tokens), [])
        tokens = self.tokens()
        candidate = continuation_candidates(tokens)[0]
        record = extract_candidate(candidate, tokens)[0]
        tokens["extra"] = {**tokens["t2"], "token_id": "extra", "text": "Unrelated column note",
                           "polygon_pdf": [[72, 141], [560, 141], [560, 142], [72, 142]]}
        self.assertEqual(continuation_candidates(tokens), [])
        self.assertFalse(verify_claim(record, record["source_context"], tokens))

    def test_bare_or_negated_width_is_not_associated_with_prior_foundation(self):
        for text in ("Foundations should be inspected. Be a minimum of 2 feet in width.",
                     "Foundations should not be embedded 12 inches below grade.",
                     "Foundations should be embedded 12 inches below adjacent grade; slabs should be 2 feet wide."):
            candidate, tokens = fixture(text, "footing_width")
            self.assertTrue(all(r["status"] != "FOUND" for r in extract_candidate(candidate, tokens)))


if __name__ == "__main__":
    unittest.main()
