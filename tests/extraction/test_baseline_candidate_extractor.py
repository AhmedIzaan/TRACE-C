import csv
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import pymupdf

from src.extraction.baseline_candidate_extractor import (
    _safe_extract_zip,
    classify_document,
    classify_document_detailed,
    detect_sheet,
    expanded_block_context,
    extract_values,
    matching_concepts,
    process_pdf,
)


class ClassificationTests(unittest.TestCase):
    def test_contract_document_is_not_geotechnical_from_one_mention(self):
        sample = "Invitation to bid. Exhibit D contains the geotechnical report. General conditions."
        self.assertEqual(classify_document("RFB Contract Documents.pdf", sample), "OTHER")

    def test_explicit_geotechnical_filename(self):
        self.assertEqual(classify_document("Project_Add1GeotechRpt.pdf", ""), "GEOTECHNICAL")

    def test_drawing_filename(self):
        self.assertEqual(classify_document("Compiled Bid Drawings.pdf", ""), "STRUCTURAL_OR_DRAWING_SET")

    def test_conflicting_strong_signals_require_review(self):
        result = classify_document_detailed(
            "project.pdf",
            "Geotechnical engineering report. Subsurface conditions. General structural notes.",
        )
        self.assertTrue(result.needs_review)
        self.assertEqual(result.document_type, "OTHER")

    def test_unlabelled_image_only_document_requires_review(self):
        result = classify_document_detailed("scan.pdf", "")
        self.assertTrue(result.needs_review)
        self.assertEqual(result.confidence, "LOW")


class TypedValueTests(unittest.TestCase):
    def test_written_bearing_pressure_unit(self):
        text = 'An allowable "net" bearing capacity of 1,500 pounds per square foot (psf) may be used.'
        self.assertEqual(extract_values(text, "allowable_bearing_pressure"), [{"value": "1,500", "unit": "psf"}])

    def test_footing_width_does_not_collect_pressure(self):
        text = "Increase 85 psf for each additional 6 inches of foundation width; do not exceed 3,000 psf."
        self.assertEqual(extract_values(text, "footing_width"), [{"value": "6", "unit": "inches"}])

    def test_site_class_letter(self):
        self.assertEqual(extract_values("Site Class (ASCE 7-16) D", "site_class"), [{"value": "D", "unit": None}])

    def test_expansion_index_threshold(self):
        self.assertEqual(extract_values("Expansion Index less than 20", "expansion_index"), [{"value": "20", "unit": None, "qualifier": "<"}])

    def test_structural_elevation(self):
        self.assertEqual(extract_values('TOP OF FOUNDATIONS = -1\'-0"', "elevation"), [{"value": '-1\'-0"', "unit": "ft-in"}])

    def test_cable_label_is_not_rebar(self):
        self.assertEqual(extract_values('2#6+1#10G CU 3/4"', "reinforcement"), [{"value": "#6", "unit": "bar_size"}])

    def test_compaction_percentage(self):
        self.assertEqual(extract_values("DISTURBED SOIL SHALL BE RECOMPACTED 95%", "compaction"), [{"value": "95", "unit": "%"}])

    def test_written_compaction_percentage(self):
        self.assertEqual(extract_values("NOT LESS THAN 90 PERCENT COMPACTION", "compaction"), [{"value": "90", "unit": "%"}])

    def test_hyphenated_groundwater_depth(self):
        self.assertEqual(extract_values("historic groundwater is at the 5-foot contour", "groundwater"), [{"value": "5", "unit": "feet"}])

    def test_concrete_strength_excludes_rebar_yield(self):
        text = "1.) CONCRETE COMPRESSIVE STRENGTH TO BE 4500 PSI. 2.) REBAR YIELD STRENGTH TO BE 60,000 PSI."
        self.assertEqual(extract_values(text, "concrete_strength"), [{"value": "4500", "unit": "psi"}])


class ContextGuardTests(unittest.TestCase):
    def concepts(self, text, page_type="OTHER_OR_MIXED", document_type="OTHER"):
        return {concept for concept, _ in matching_concepts(text, page_type, document_type)}

    def test_addendum_number_is_not_reinforcement(self):
        self.assertNotIn("reinforcement", self.concepts("ADDENDUM #3"))

    def test_bare_bar_size_is_allowed_on_structural_page(self):
        self.assertIn("reinforcement", self.concepts("#4", page_type="STRUCTURAL"))

    def test_greywater_sheet_is_not_soil_classification(self):
        self.assertNotIn("soil_classification", self.concepts("SEE GW-302 FOR DETAILS"))

    def test_soil_code_is_allowed_in_geotechnical_context(self):
        self.assertIn("soil_classification", self.concepts("SM", page_type="GEOTECHNICAL", document_type="GEOTECHNICAL"))

    def test_ocr_codes_cannot_self_classify_a_drawing_as_soil(self):
        self.assertNotIn(
            "soil_classification",
            self.concepts("Gp CIRCLED SS ADA PATH", page_type="GEOTECHNICAL", document_type="STRUCTURAL_OR_DRAWING_SET"),
        )

    def test_fire_code_abbreviation_is_not_concrete_strength(self):
        self.assertNotIn("concrete_strength", self.concepts("CFC SECTION 903"))

    def test_isolated_ocr_ss_is_not_a_seismic_parameter(self):
        self.assertNotIn("seismic_parameter", self.concepts("a ~ o eS SS >. Wet aes Most"))

    def test_seismic_symbol_with_value_is_retained(self):
        self.assertIn("seismic_parameter", self.concepts("Spectral acceleration Ss 1.777g"))


class SpatialContextTests(unittest.TestCase):
    def test_nearby_table_cell_is_included_with_union_bbox(self):
        blocks = [
            ([10.0, 10.0, 200.0, 40.0], "Lateral earth pressure"),
            ([210.0, 10.0, 300.0, 40.0], "45 pcf"),
            ([800.0, 600.0, 900.0, 630.0], "unrelated"),
        ]
        text, bbox = expanded_block_context(blocks, 0, 1000.0, 700.0, blocks[0][1])
        self.assertIn("45 pcf", text)
        self.assertNotIn("unrelated", text)
        self.assertEqual(bbox, [10.0, 10.0, 300.0, 40.0])


class SheetDetectionTests(unittest.TestCase):
    def test_bottom_right_title_block_beats_detail_reference(self):
        document = pymupdf.open()
        page = document.new_page(width=1000, height=700)
        page.insert_text((100, 100), "REFER TO S1.11")
        page.insert_text((920, 670), "S2.01")
        try:
            self.assertEqual(detect_sheet(page), "S2.01")
        finally:
            document.close()


class ZipSafetyTests(unittest.TestCase):
    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "bad.zip"
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("../escape.pdf", b"not a pdf")
            with self.assertRaises(ValueError):
                _safe_extract_zip(archive, root / "out")


class SelectiveOCRTests(unittest.TestCase):
    class FakeOCRBackend:
        method = "ocr_test"

        def __init__(self):
            self.calls = 0

        def extract_textpage(self, page):
            self.calls += 1
            page.insert_text((72, 72), "OCR recovered text " * 10)
            return page.get_textpage()

    def test_ocr_runs_only_for_low_text_page(self):
        fields = [
            "document_id", "document_name", "document_type", "page", "page_type", "sheet",
            "page_width", "page_height", "native_text_chars", "extracted_text_chars",
            "needs_ocr", "ocr_applied", "text_extraction_method", "processing_error",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "sample.pdf"
            document = pymupdf.open()
            page = document.new_page()
            page.insert_text((72, 72), "Native text is already sufficient. " * 5)
            document.new_page()
            document.save(pdf)
            document.close()

            inventory = io.StringIO()
            writer = csv.DictWriter(inventory, fieldnames=fields)
            writer.writeheader()
            backend = self.FakeOCRBackend()
            process_pdf(pdf, io.StringIO(), writer, root, ocr_backend=backend)

            inventory.seek(0)
            rows = list(csv.DictReader(inventory))
            self.assertEqual(backend.calls, 1)
            self.assertEqual(rows[0]["ocr_applied"], "False")
            self.assertEqual(rows[1]["ocr_applied"], "True")
            self.assertEqual(rows[1]["needs_ocr"], "False")


if __name__ == "__main__":
    unittest.main()
