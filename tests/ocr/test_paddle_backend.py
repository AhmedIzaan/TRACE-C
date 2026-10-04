import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.models import OCRPageContext, OCRPageStatus
from src.ocr.paddle_backend import PaddleOCRBackend, PaddleOCRConfig
from src.ocr.rendering import render_pdf_page
from src.ocr.tiling import TileConfig, build_tiles


class FakePredictor:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0

    def predict(self, input):
        self.calls += 1
        if self.error:
            raise self.error
        return [{"res": self.payload}]


def make_render(root: Path, *, blank: bool = False):
    pdf = root / ("blank.pdf" if blank else "page.pdf")
    document = pymupdf.open()
    page = document.new_page(width=72, height=72)
    if not blank:
        page.insert_text((10, 30), "Foundation")
    document.save(pdf)
    document.close()
    return render_pdf_page(pdf, 1, root / "renders")


def context(render):
    return OCRPageContext(
        document_id="doc-structural",
        document_name="plans.pdf",
        page_number=1,
        page_width_points=render.metadata.page_width_points,
        page_height_points=render.metadata.page_height_points,
        document_type="STRUCTURAL_OR_DRAWING_SET",
    )


def valid_payload():
    polygon = [[30, 40], [180, 40], [180, 80], [30, 80]]
    return {
        "dt_polys": [polygon],
        "dt_scores": [0.91],
        "textline_orientation_angles": [1],
        "rec_texts": ['#5 @ 12" O.C.'],
        "rec_scores": [0.96],
        "rec_polys": [polygon],
    }


class PaddleOCRBackendTests(unittest.TestCase):
    def test_prediction_converts_confidences_orientation_and_polygon(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            render = make_render(root)
            backend = PaddleOCRBackend(
                PaddleOCRConfig(),
                predictor=FakePredictor(valid_payload()),
                package_version="3.7.0",
            )
            result = backend.process_page(
                render.image_path, render.metadata, context(render)
            )
            self.assertEqual(result.status, OCRPageStatus.SUCCEEDED)
            self.assertEqual(result.model_version, "PP-OCRv6")
            self.assertEqual(len(result.tokens), 1)
            token = result.tokens[0]
            self.assertEqual(token.text, '#5 @ 12" O.C.')
            self.assertEqual(token.confidence, 0.96)
            self.assertEqual(token.detection_confidence, 0.91)
            self.assertEqual(token.orientation_degrees, 180.0)
            self.assertEqual(token.render_dpi, 300)
            self.assertAlmostEqual(token.polygon_pdf[0][0], 7.2)
            self.assertAlmostEqual(token.polygon_pdf[0][1], 9.6)

    def test_one_bad_recognition_is_skipped_without_losing_valid_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            render = make_render(root)
            payload = valid_payload()
            payload["rec_texts"].append("bad")
            payload["rec_scores"].append(0.8)
            payload["rec_polys"].append([[1, 2]])
            backend = PaddleOCRBackend(
                predictor=FakePredictor(payload), package_version="3.7.0"
            )
            result = backend.process_page(
                render.image_path, render.metadata, context(render)
            )
            self.assertEqual(result.status, OCRPageStatus.PARTIAL)
            self.assertEqual(len(result.tokens), 1)
            self.assertTrue(
                any(warning.startswith("INVALID_RECOGNITION_SKIPPED") for warning in result.warnings)
            )

    def test_predictor_failure_is_isolated_as_failed_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            render = make_render(root)
            backend = PaddleOCRBackend(
                predictor=FakePredictor(error=RuntimeError("model failure")),
                package_version="3.7.0",
            )
            result = backend.process_page(
                render.image_path, render.metadata, context(render)
            )
            self.assertEqual(result.status, OCRPageStatus.FAILED)
            self.assertIn("model failure", result.processing_error)

    def test_missing_detection_scores_are_reported_without_fabrication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            render = make_render(root)
            payload = valid_payload()
            payload.pop("dt_scores")
            backend = PaddleOCRBackend(
                predictor=FakePredictor(payload), package_version="3.7.0"
            )
            result = backend.process_page(
                render.image_path, render.metadata, context(render)
            )
            self.assertEqual(result.status, OCRPageStatus.PARTIAL)
            self.assertIsNone(result.tokens[0].detection_confidence)
            self.assertIn("DETECTION_CONFIDENCE_NOT_AVAILABLE", result.warnings)

    def test_blank_page_abstains_without_calling_predictor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            render = make_render(root, blank=True)
            predictor = FakePredictor(valid_payload())
            backend = PaddleOCRBackend(
                predictor=predictor, package_version="3.7.0"
            )
            result = backend.process_page(
                render.image_path, render.metadata, context(render)
            )
            self.assertEqual(result.status, OCRPageStatus.REVIEW_REQUIRED)
            self.assertEqual(result.tokens, ())
            self.assertEqual(predictor.calls, 0)

    def test_config_identifier_is_stable_and_setting_sensitive(self):
        first = PaddleOCRConfig()
        second = PaddleOCRConfig()
        changed = PaddleOCRConfig(text_det_box_thresh=0.7)
        self.assertEqual(first.config_id, second.config_id)
        self.assertNotEqual(first.config_id, changed.config_id)

    def test_tile_polygon_is_translated_to_page_coordinates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            render = make_render(root)
            tiled = build_tiles(
                render.image_path,
                render.metadata,
                root / "tiles",
                TileConfig(tile_width=180, tile_height=180, overlap_x=60, overlap_y=60),
            )
            tile = next(value for value in tiled.tiles if value.x > 0)
            payload = valid_payload()
            backend = PaddleOCRBackend(
                predictor=FakePredictor(payload), package_version="3.7.0"
            )
            result = backend.process_tile(
                tiled.image_path(tile),
                render.metadata,
                context(render),
                tile_id=tile.tile_id,
                tile_sha256=tile.image_sha256,
                x=tile.x,
                y=tile.y,
                width=tile.width,
                height=tile.height,
                is_blank=False,
            )
            self.assertEqual(result.status, OCRPageStatus.SUCCEEDED)
            self.assertEqual(result.tokens[0].tile_id, tile.tile_id)
            expected_x = (tile.x + 30) / render.metadata.pixels_per_point_x
            self.assertAlmostEqual(result.tokens[0].polygon_pdf[0][0], expected_x)
            invalid = backend.process_tile(
                tiled.image_path(tile),
                render.metadata,
                context(render),
                tile_id=tile.tile_id,
                tile_sha256=tile.image_sha256,
                x=tile.x,
                y=tile.y,
                width=tile.width - 1,
                height=tile.height,
                is_blank=False,
            )
            self.assertEqual(invalid.status, OCRPageStatus.FAILED)
            self.assertIn("dimensions do not match", invalid.processing_error)


if __name__ == "__main__":
    unittest.main()
