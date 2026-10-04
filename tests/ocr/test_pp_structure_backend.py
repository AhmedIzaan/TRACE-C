import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.models import OCRPageContext
from src.ocr.pp_structure_backend import PPStructureBackend
from src.ocr.regions import (
    DocumentRegion,
    RegionRoute,
    RegionSource,
    RegionType,
)
from src.ocr.rendering import render_pdf_page


class FakeStructurePredictor:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def predict(self, input, **kwargs):
        self.calls.append((input, kwargs))
        return [{"res": self.payload}]


def payload():
    return {
        "layout_det_res": {
            "boxes": [
                {"label": "table", "coordinate": [0, 0, 400, 150], "score": 0.93}
            ]
        },
        "table_res_list": [
            {
                "pred_html": (
                    "<table><tr><th rowspan='2'>Mark</th><th>Size</th></tr>"
                    "<tr><td>#5</td></tr></table>"
                ),
                "cell_box_list": [
                    [0, 0, 200, 150],
                    [200, 0, 400, 75],
                    [200, 75, 400, 150],
                ],
                "table_ocr_pred": {
                    "rec_texts": ["F1", "24 in", "#5"],
                    "rec_scores": [0.98, 0.96, 0.94],
                    "rec_boxes": [
                        [40, 40, 100, 70],
                        [240, 20, 330, 55],
                        [240, 95, 300, 125],
                    ],
                },
            }
        ],
    }


def make_page(root: Path):
    pdf = root / "table.pdf"
    document = pymupdf.open()
    page = document.new_page(width=144, height=72)
    page.insert_text((10, 20), "FOOTING SCHEDULE")
    document.save(pdf)
    document.close()
    return render_pdf_page(pdf, 1, root / "renders")


def context():
    return OCRPageContext(
        document_id="doc-structural",
        document_name="plans.pdf",
        page_number=1,
        page_width_points=144,
        page_height_points=72,
        document_type="STRUCTURAL_OR_DRAWING_SET",
    )


def region():
    return DocumentRegion(
        region_id="region-table",
        document_id="doc-structural",
        page_number=1,
        region_type=RegionType.TABLE_OR_SCHEDULE,
        route=RegionRoute.PP_STRUCTURE_TABLE,
        polygon_pdf=((0, 0), (144, 0), (144, 72), (0, 72)),
        source=RegionSource.TRACE_C_HEURISTIC,
        confidence=None,
        source_label=None,
        token_ids=(),
    )


class PPStructureBackendTests(unittest.TestCase):
    def test_table_cells_keep_rows_columns_page_geometry_and_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rendered = make_page(root)
            predictor = FakeStructurePredictor(payload())
            backend = PPStructureBackend(
                predictor=predictor, package_version="3.7.0"
            )
            result = backend.process_table_region(
                rendered.image_path,
                image_sha256=rendered.metadata.image_sha256,
                crop_offset=(0, 0),
                crop_size=(600, 300),
                render=rendered.metadata,
                context=context(),
                region=region(),
            )
            self.assertEqual(len(result.table_cells), 3)
            self.assertEqual(
                [
                    (cell.row_index, cell.column_index, cell.row_span, cell.column_span)
                    for cell in result.table_cells
                ],
                [(0, 0, 2, 1), (0, 1, 1, 1), (1, 1, 1, 1)],
            )
            self.assertEqual(len(result.tokens), 3)
            self.assertEqual(result.tokens[2].table_row_index, 1)
            self.assertEqual(result.tokens[2].table_column_index, 1)
            self.assertEqual(result.tokens[0].region_id, "region-table")
            self.assertAlmostEqual(result.tokens[0].polygon_pdf[0][0], 9.6)
            self.assertEqual(result.warnings, ())
            self.assertFalse(
                predictor.calls[0][1]["use_formula_recognition"]
            )

    def test_missing_table_confidence_does_not_create_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rendered = make_page(root)
            missing = payload()
            missing["table_res_list"][0]["table_ocr_pred"].pop("rec_scores")
            backend = PPStructureBackend(
                predictor=FakeStructurePredictor(missing), package_version="3.7.0"
            )
            result = backend.process_table_region(
                rendered.image_path,
                image_sha256=rendered.metadata.image_sha256,
                crop_offset=(0, 0),
                crop_size=(600, 300),
                render=rendered.metadata,
                context=context(),
                region=region(),
            )
            self.assertEqual(len(result.table_cells), 3)
            self.assertEqual(result.tokens, ())
            self.assertTrue(
                any(warning.startswith("TABLE_OCR_ALIGNMENT_MISSING") for warning in result.warnings)
            )

    def test_missing_table_result_is_explicit_review_signal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rendered = make_page(root)
            backend = PPStructureBackend(
                predictor=FakeStructurePredictor(
                    {"layout_det_res": {"boxes": []}, "table_res_list": []}
                ),
                package_version="3.7.0",
            )
            result = backend.process_table_region(
                rendered.image_path,
                image_sha256=rendered.metadata.image_sha256,
                crop_offset=(0, 0),
                crop_size=(600, 300),
                render=rendered.metadata,
                context=context(),
                region=region(),
            )
            self.assertEqual(result.tokens, ())
            self.assertEqual(result.table_cells, ())
            self.assertIn("NO_TABLE_RECOGNIZED", result.warnings)


if __name__ == "__main__":
    unittest.main()
