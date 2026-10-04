import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.models import OCRPageContext, OCRPageStatus
from src.ocr.paddle_backend import PaddleOCRBackend, PaddleOCRConfig
from src.ocr.render_pages import write_render_manifest
from src.ocr.rendering import render_pdf_page
from src.ocr.run_tiled_paddleocr import run_tiled_manifest, write_outputs
from src.ocr.tiling import TileConfig


class ScaleSensitivePredictor:
    """Controlled test double: small text is detectable only in a tile-sized image."""

    def predict(self, input):
        pixmap = pymupdf.Pixmap(input)
        if pixmap.width > 320:
            return [{"res": {"dt_polys": [], "dt_scores": [], "rec_texts": [], "rec_scores": [], "rec_polys": []}}]
        polygon = [[40, 40], [160, 40], [160, 75], [40, 75]]
        return [
            {
                "res": {
                    "dt_polys": [polygon],
                    "dt_scores": [0.92],
                    "textline_orientation_angles": [0],
                    "rec_texts": ["#5 @ 12 in. O.C."],
                    "rec_scores": [0.95],
                    "rec_polys": [polygon],
                }
            }
        ]


def make_record(root: Path):
    pdf = root / "sheet.pdf"
    document = pymupdf.open()
    page = document.new_page(width=144, height=72)
    page.insert_text((60, 36), "#5 @ 12 in. O.C.", fontsize=4)
    document.save(pdf)
    document.close()
    rendered = render_pdf_page(pdf, 1, root / "renders" / "cache")
    record = rendered.metadata.to_dict()
    record.update(
        {
            "image_path": str(rendered.image_path),
            "metadata_path": str(rendered.metadata_path),
            "document_id": "doc-structural",
            "document_type": "STRUCTURAL_OR_DRAWING_SET",
        }
    )
    return rendered, record


class TiledPaddleOCRRunnerTests(unittest.TestCase):
    def test_bad_render_does_not_discard_successful_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, good = make_record(root)
            bad = dict(good)
            bad["render_id"] = "render-missing"
            bad["metadata_path"] = str(root / "missing.json")
            manifest = write_render_manifest([good, bad], root / "input")
            backend = PaddleOCRBackend(
                predictor=ScaleSensitivePredictor(), package_version="3.7.0"
            )
            pages = run_tiled_manifest(
                manifest,
                workspace=root,
                tile_cache=root / "tiles",
                backend=backend,
                tile_config=TileConfig(
                    tile_width=300, tile_height=200, overlap_x=80, overlap_y=60
                ),
            )
            self.assertEqual(
                sorted(page.result.status.value for page in pages),
                ["FAILED", "SUCCEEDED"],
            )

    def test_tiling_recovers_controlled_annotation_missed_by_whole_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rendered, record = make_record(root)
            manifest = write_render_manifest([record], root / "input")
            backend = PaddleOCRBackend(
                predictor=ScaleSensitivePredictor(), package_version="3.7.0"
            )
            context = OCRPageContext(
                document_id="doc-structural",
                document_name="sheet.pdf",
                page_number=1,
                page_width_points=rendered.metadata.page_width_points,
                page_height_points=rendered.metadata.page_height_points,
                document_type="STRUCTURAL_OR_DRAWING_SET",
            )
            whole = backend.process_page(
                rendered.image_path, rendered.metadata, context
            )
            pages = run_tiled_manifest(
                manifest,
                workspace=root,
                tile_cache=root / "tiles",
                backend=backend,
                tile_config=TileConfig(
                    tile_width=300, tile_height=200, overlap_x=80, overlap_y=60
                ),
            )
            self.assertEqual(whole.status, OCRPageStatus.REVIEW_REQUIRED)
            self.assertEqual(len(whole.tokens), 0)
            self.assertGreater(len(pages[0].result.tokens), 0)
            self.assertEqual(
                len({token.token_id for token in pages[0].result.tokens}),
                len(pages[0].result.tokens),
            )

    def test_tiled_outputs_are_identical_after_cache_warmup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, record = make_record(root)
            manifest = write_render_manifest([record], root / "input")
            config = TileConfig(
                tile_width=300, tile_height=200, overlap_x=80, overlap_y=60
            )
            backend = PaddleOCRBackend(
                PaddleOCRConfig(),
                predictor=ScaleSensitivePredictor(),
                package_version="3.7.0",
            )
            first_pages = run_tiled_manifest(
                manifest,
                workspace=root,
                tile_cache=root / "tiles",
                backend=backend,
                tile_config=config,
            )
            second_pages = run_tiled_manifest(
                manifest,
                workspace=root,
                tile_cache=root / "tiles",
                backend=backend,
                tile_config=config,
            )
            first = write_outputs(
                first_pages,
                root / "first",
                render_manifest=manifest,
                tile_config=config,
                backend=backend,
            )
            second = write_outputs(
                second_pages,
                root / "second",
                render_manifest=manifest,
                tile_config=config,
                backend=backend,
            )
            for key in first:
                self.assertEqual(first[key].read_bytes(), second[key].read_bytes())


if __name__ == "__main__":
    unittest.main()
