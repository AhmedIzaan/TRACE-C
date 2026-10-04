import json
import unittest
from dataclasses import replace

from src.ocr.models import (
    OCRPageContext,
    OCRPageResult,
    OCRPageStatus,
    OCRSource,
    OCRToken,
    make_ocr_token_id,
)


POLYGON = ((10.0, 20.0), (80.0, 20.0), (80.0, 35.0), (10.0, 35.0))


class OCRModelTests(unittest.TestCase):
    def context(self):
        return OCRPageContext(
            document_id="abc123",
            document_name="plans.pdf",
            page_number=20,
            page_width_points=2592,
            page_height_points=1728,
            document_type="STRUCTURAL_OR_DRAWING_SET",
            sheet="S2.01",
        )

    def token(self):
        token_id = make_ocr_token_id(
            document_id="abc123",
            page_number=20,
            text=' #5  @ 12" O.C. ',
            polygon_pdf=POLYGON,
            engine="paddleocr",
        )
        return OCRToken(
            token_id=token_id,
            document_id="abc123",
            document_name="plans.pdf",
            page_number=20,
            text='#5 @ 12" O.C.',
            polygon_pdf=POLYGON,
            confidence=0.95,
            detection_confidence=0.91,
            engine="paddleocr",
            engine_version="test",
            source=OCRSource.OCR,
            render_dpi=400,
            region_type="structural_note",
        )

    def test_token_id_is_deterministic_and_whitespace_normalized(self):
        first = self.token().token_id
        second = make_ocr_token_id(
            document_id="abc123",
            page_number=20,
            text='#5 @ 12" O.C.',
            polygon_pdf=POLYGON,
            engine="paddleocr",
        )
        self.assertEqual(first, second)

    def test_token_json_preserves_polygon_and_bbox(self):
        payload = self.token().to_dict()
        self.assertEqual(payload["polygon_pdf"][0], [10.0, 20.0])
        self.assertEqual(payload["bbox_pdf"], [10.0, 20.0, 80.0, 35.0])
        json.dumps(payload)

    def test_structured_region_token_round_trips(self):
        structured = replace(
            self.token(),
            region_id="region-table",
            region_type="TABLE_OR_SCHEDULE",
            region_polygon_pdf=((0.0, 0.0), (100.0, 0.0), (100.0, 50.0), (0.0, 50.0)),
            table_id="table-one",
            table_row_index=1,
            table_column_index=2,
            table_row_span=1,
            table_column_span=2,
        )
        restored = OCRToken.from_dict(structured.to_dict())
        self.assertEqual(restored, structured)

    def test_invalid_confidence_is_rejected(self):
        values = self.token().to_dict()
        values.pop("bbox_pdf")
        values["source"] = OCRSource.OCR
        values["polygon_pdf"] = tuple(tuple(point) for point in values["polygon_pdf"])
        values["confidence"] = 1.1
        with self.assertRaises(ValueError):
            OCRToken(**values)

    def test_model_name_and_version_are_a_pair(self):
        values = self.token().to_dict()
        values.pop("bbox_pdf")
        values["source"] = OCRSource.OCR
        values["polygon_pdf"] = tuple(tuple(point) for point in values["polygon_pdf"])
        values["model_name"] = "PP-OCRv6/en-default"
        with self.assertRaises(ValueError):
            OCRToken(**values)

    def test_tile_identifier_prefix_is_validated(self):
        values = self.token().to_dict()
        values.pop("bbox_pdf")
        values["source"] = OCRSource.OCR
        values["polygon_pdf"] = tuple(tuple(point) for point in values["polygon_pdf"])
        values["tile_id"] = "invalid"
        with self.assertRaisesRegex(ValueError, "tile- identifier"):
            OCRToken(**values)

    def test_page_result_rejects_mismatched_token_provenance(self):
        token_values = self.token().to_dict()
        token_values.pop("bbox_pdf")
        token_values["source"] = OCRSource.OCR
        token_values["polygon_pdf"] = tuple(tuple(point) for point in token_values["polygon_pdf"])
        token_values["page_number"] = 21
        token = OCRToken(**token_values)
        with self.assertRaises(ValueError):
            OCRPageResult(
                context=self.context(),
                status=OCRPageStatus.SUCCEEDED,
                engine="paddleocr",
                engine_version="test",
                tokens=(token,),
            )

    def test_page_result_rejects_mismatched_model_identity(self):
        token = replace(
            self.token(), model_name="model-a", model_version="version-a"
        )
        with self.assertRaisesRegex(ValueError, "model does not match"):
            OCRPageResult(
                context=self.context(),
                status=OCRPageStatus.SUCCEEDED,
                engine="paddleocr",
                engine_version="test",
                model_name="model-b",
                model_version="version-a",
                tokens=(token,),
            )

    def test_failed_result_requires_error(self):
        with self.assertRaises(ValueError):
            OCRPageResult(
                context=self.context(),
                status=OCRPageStatus.FAILED,
                engine="paddleocr",
                engine_version="test",
            )
