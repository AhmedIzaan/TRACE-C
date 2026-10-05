import copy
import unittest

from src.evidence.evaluate_evidence import evaluate


BOX = [[0, 0], [20, 0], [20, 20], [0, 20]]


class EvidenceMetricsTests(unittest.TestCase):
    """Artificial mechanics cases; not engineering-reference data."""
    def setUp(self):
        self.ref = {"reference_id": "r", "document_sha256": "a" * 64, "page_number": 1, "kind": "bearing_pressure",
                    "role": "geotechnical", "parameter": None, "value": "2000", "unit": "psf", "qualifier": "allowable",
                    "source_text": "Allowable bearing pressure 2000 psf", "polygon_pdf": BOX}
        self.references = {"schema_version": 1, "reference_status": "INDEPENDENT_REVIEWED", "evidence": [self.ref],
                           "scopes": [{"document_sha256": "a" * 64, "page_number": 1, "coverage": "EXHAUSTIVE_INCLUDED_KINDS", "included_kinds": ["bearing_pressure"]}]}
        self.pred = {**self.ref, "evidence_id": "p", "status": "FOUND", "citations": [{"polygon_pdf": BOX}]}

    def test_exact_matching_with_decimal_representation(self):
        self.pred["value"] = "2000.0"
        report = evaluate(self.references, [self.pred])
        self.assertEqual((report["precision"], report["recall"]), (1., 1.))

    def test_wrong_value_unit_qualifier_role_or_kind_is_not_a_match(self):
        for k, v in [("value", "8000"), ("unit", "psi"), ("qualifier", "minimum"), ("role", "structural")]:
            with self.subTest(field=k):
                report = evaluate(self.references, [{**self.pred, k: v}])
                self.assertEqual((report["true_positives"], report["false_positives"], report["false_negatives"]), (0, 1, 1))

    def test_duplicate_predictions_cannot_inflate_recall(self):
        report = evaluate(self.references, [self.pred, {**self.pred, "evidence_id": "duplicate"}])
        self.assertEqual(report["precision"], .5)
        self.assertEqual(report["recall"], 1.)

    def test_abstention_is_a_known_miss(self):
        report = evaluate(self.references, [{**self.pred, "status": "ABSTAIN", "value": None, "unit": None}])
        self.assertIsNone(report["precision"])
        self.assertEqual(report["recall"], 0.)

    def test_unscoped_pages_are_not_false_positives(self):
        report = evaluate(self.references, [self.pred, {**self.pred, "page_number": 2, "evidence_id": "unscored"}])
        self.assertEqual(report["precision"], 1.)

    def test_missing_exhaustive_or_independent_declaration_is_rejected(self):
        altered = copy.deepcopy(self.references)
        altered["scopes"][0]["coverage"] = "SPARSE"
        with self.assertRaises(ValueError):
            evaluate(altered, [self.pred])
        altered = {**self.references, "reference_status": "EXTRACTOR_GENERATED"}
        with self.assertRaises(ValueError):
            evaluate(altered, [self.pred])

    def test_wrong_source_location_is_not_a_match(self):
        self.pred["citations"] = [{"polygon_pdf": [[100, 100], [120, 100], [120, 120], [100, 120]]}]
        report = evaluate(self.references, [self.pred])
        self.assertEqual(report["true_positives"], 0)

    def test_duplicate_reference_id_is_rejected(self):
        self.references["evidence"].append(self.ref)
        with self.assertRaises(ValueError):
            evaluate(self.references, [self.pred])
