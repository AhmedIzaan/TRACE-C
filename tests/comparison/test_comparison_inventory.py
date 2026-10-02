import unittest

from src.comparison.build_comparison_inventory import build_inventory


def candidate(candidate_id, document_id, evidence_type, values, text=""):
    return {
        "candidate_id": candidate_id,
        "document_id": document_id,
        "document_name": f"{document_id}.pdf",
        "page_number": 1,
        "evidence_type": evidence_type,
        "extracted_values": values,
        "source_text": text,
        "context_text": text,
        "bbox": [0, 0, 10, 10],
        "candidate_quality": "VALUE_BEARING" if values else "MENTION_ONLY",
        "extraction_method": "native_pdf_text+rules",
    }


class ComparisonInventoryTests(unittest.TestCase):
    def setUp(self):
        self.pages = [
            {"document_id": "geo", "page": "1", "document_type": "GEOTECHNICAL"},
            {"document_id": "draw", "page": "1", "document_type": "STRUCTURAL_OR_DRAWING_SET"},
        ]

    def record(self, records, comparison_type):
        return next(record for record in records if record["comparison_type"] == comparison_type)

    def test_value_candidates_on_both_sides(self):
        candidates = [
            candidate("g1", "geo", "compaction", [{"value": "90", "unit": "%"}], "90% compaction"),
            candidate("d1", "draw", "compaction", [{"value": "95", "unit": "%"}], "95% compaction"),
        ]
        record = self.record(build_inventory(self.pages, candidates), "compaction_requirement")
        self.assertEqual(record["status"], "VALUE_CANDIDATES_ON_BOTH_SIDES")
        self.assertTrue(record["comparison_possible"])

    def test_text_candidates_on_both_sides(self):
        candidates = [
            candidate("g1", "geo", "groundwater", [], "Groundwater was encountered"),
            candidate("d1", "draw", "groundwater", [], "Notify engineer if groundwater is encountered"),
        ]
        record = self.record(build_inventory(self.pages, candidates), "groundwater_coordination")
        self.assertEqual(record["status"], "TEXT_CANDIDATES_ON_BOTH_SIDES")

    def test_geotechnical_only(self):
        candidates = [candidate("g1", "geo", "site_class", [{"value": "D", "unit": None}], "Site Class D")]
        record = self.record(build_inventory(self.pages, candidates), "seismic_site_class")
        self.assertEqual(record["status"], "GEOTECHNICAL_ONLY")
        self.assertFalse(record["comparison_possible"])

    def test_page_inventory_is_authoritative_for_routing(self):
        item = candidate("g1", "geo", "compaction", [{"value": "90", "unit": "%"}], "90% compaction")
        item["document_type"] = "STRUCTURAL_OR_DRAWING_SET"
        record = self.record(build_inventory(self.pages, [item]), "compaction_requirement")
        self.assertEqual(record["status"], "GEOTECHNICAL_ONLY")

    def test_neighbor_value_absent_from_source_is_not_value_ready(self):
        geo = candidate("g1", "geo", "compaction", [{"value": "90", "unit": "%"}], "90% compaction")
        drawing = candidate("d1", "draw", "compaction", [{"value": "95", "unit": "%"}], "Compaction required")
        drawing["context_text"] = "Compaction required | 95%"
        record = self.record(build_inventory(self.pages, [geo, drawing]), "compaction_requirement")
        self.assertEqual(record["status"], "TEXT_CANDIDATES_ON_BOTH_SIDES")
        self.assertEqual(record["drawing_value_candidate_count"], 0)


if __name__ == "__main__":
    unittest.main()
