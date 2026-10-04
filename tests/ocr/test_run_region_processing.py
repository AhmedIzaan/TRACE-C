import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.models import OCRPageContext, OCRSource, OCRToken
from src.ocr.pp_structure_backend import PPStructureBackend
from src.ocr.regions import RegionConfig
from src.ocr.render_pages import write_render_manifest
from src.ocr.rendering import render_pdf_page
from src.ocr.run_region_processing import (
    analyze_page_records,
    enrich_table_regions,
    load_page_records,
    load_render_records,
    write_outputs,
)


class FakeStructurePredictor:
    def __init__(self):
        self.calls = 0

    def predict(self, input, **kwargs):
        self.calls += 1
        return [
            {
                "res": {
                    "layout_det_res": {
                        "boxes": [
                            {
                                "label": "table",
                                "coordinate": [0, 0, 250, 100],
                                "score": 0.9,
                            }
                        ]
                    },
                    "table_res_list": [
                        {
                            "pred_html": "<table><tr><td>F1</td><td>24 in</td></tr></table>",
                            "cell_box_list": [[0, 0, 125, 100], [125, 0, 250, 100]],
                            "table_ocr_pred": {
                                "rec_texts": ["F1", "24 in"],
                                "rec_scores": [0.98, 0.96],
                                "rec_boxes": [[20, 20, 70, 50], [150, 20, 220, 50]],
                            },
                        }
                    ],
                }
            }
        ]


def token(context, identifier, text, x, y):
    polygon = ((x, y), (x + 70, y), (x + 70, y + 16), (x, y + 16))
    return OCRToken(
        token_id=identifier,
        document_id=context.document_id,
        document_name=context.document_name,
        page_number=context.page_number,
        text=text,
        polygon_pdf=polygon,
        confidence=0.95,
        engine="ocr_paddleocr",
        engine_version="3.7.0",
        source=OCRSource.OCR,
        model_name="models",
        model_version="PP-OCRv6",
        render_dpi=300,
    )


def make_input(root: Path, text="GENERAL NOTES"):
    context = OCRPageContext(
        document_id="doc-1",
        document_name="plans.pdf",
        page_number=1,
        page_width_points=240,
        page_height_points=120,
        document_type="STRUCTURAL_OR_DRAWING_SET",
    )
    pdf = root / "plans.pdf"
    document = pymupdf.open()
    page = document.new_page(width=240, height=120)
    page.insert_text((20, 40), text)
    document.save(pdf)
    document.close()
    rendered = render_pdf_page(pdf, 1, root / "renders" / "cache")
    render_record = rendered.metadata.to_dict()
    render_record.update(
        {
            "image_path": str(rendered.image_path),
            "metadata_path": str(rendered.metadata_path),
            "document_id": context.document_id,
            "document_type": context.document_type,
        }
    )
    page_record = {
        "context": {
            "document_id": context.document_id,
            "document_name": context.document_name,
            "page_number": context.page_number,
            "page_width_points": context.page_width_points,
            "page_height_points": context.page_height_points,
            "document_type": context.document_type,
            "sheet": None,
        },
        "render_id": rendered.metadata.render_id,
        "tokens": [token(context, "token-1", text, 20, 20).to_dict()],
    }
    pages_path = root / "pages.jsonl"
    pages_path.write_text(json.dumps(page_record) + "\n", encoding="utf-8")
    manifest = write_render_manifest([render_record], root / "render-input")
    return pages_path, manifest, page_record


class RegionRunnerTests(unittest.TestCase):
    def test_outputs_are_deterministic_and_tokens_keep_region_polygon(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pages_path, _, record = make_input(root)
            config = RegionConfig()
            pages = analyze_page_records([record], config)
            first = write_outputs(
                pages,
                root / "first",
                input_pages=pages_path,
                region_config=config,
            )
            second = write_outputs(
                pages,
                root / "second",
                input_pages=pages_path,
                region_config=config,
            )
            for key in first:
                self.assertEqual(first[key].read_bytes(), second[key].read_bytes())
            self.assertIsNotNone(pages[0].analysis.tokens[0].region_polygon_pdf)

    def test_only_table_region_is_sent_to_pp_structure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, record = make_input(root, "FOOTING SCHEDULE")
            pages = analyze_page_records([record], RegionConfig())
            predictor = FakeStructurePredictor()
            backend = PPStructureBackend(
                predictor=predictor, package_version="3.7.0"
            )
            enriched = enrich_table_regions(
                pages,
                backend=backend,
                render_records=load_render_records(manifest),
                workspace=root,
                crop_cache=root / "region-cache",
            )
            self.assertEqual(predictor.calls, 1)
            self.assertEqual(len(enriched[0].analysis.table_cells), 2)
            self.assertEqual(enriched[0].analysis.table_cells[1].column_index, 1)
            self.assertEqual(
                enriched[0].analysis.tokens[-1].region_type, "TABLE_OR_SCHEDULE"
            )

    def test_non_table_region_does_not_call_pp_structure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, record = make_input(root, "GENERAL NOTES")
            pages = analyze_page_records([record], RegionConfig())
            predictor = FakeStructurePredictor()
            backend = PPStructureBackend(
                predictor=predictor, package_version="3.7.0"
            )
            enriched = enrich_table_regions(
                pages,
                backend=backend,
                render_records=load_render_records(manifest),
                workspace=root,
                crop_cache=root / "region-cache",
            )
            self.assertEqual(predictor.calls, 0)
            self.assertEqual(enriched, pages)

    def test_bad_page_does_not_discard_good_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, _, good = make_input(root)
            bad = {"context": {"document_id": "bad", "page_number": 2}, "tokens": []}
            pages = analyze_page_records([good, bad], RegionConfig())
            self.assertEqual(
                sorted(page.status for page in pages), ["FAILED", "SUCCEEDED"]
            )

    def test_malformed_page_number_is_isolated_after_loading(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pages_path, _, good = make_input(root)
            malformed = {
                "context": {"document_id": "bad", "page_number": "not-a-number"},
                "tokens": [],
            }
            pages_path.write_text(
                json.dumps(good) + "\n" + json.dumps(malformed) + "\n",
                encoding="utf-8",
            )
            records = load_page_records(pages_path)
            pages = analyze_page_records(records, RegionConfig())
            self.assertEqual(
                sorted(page.status for page in pages), ["FAILED", "SUCCEEDED"]
            )


if __name__ == "__main__":
    unittest.main()
