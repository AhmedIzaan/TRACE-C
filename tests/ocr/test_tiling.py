import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import pymupdf

from src.ocr.models import OCRSource, OCRToken
from src.ocr.rendering import render_pdf_page
from src.ocr.tiling import (
    TileConfig,
    build_tiles,
    deduplicate_tokens,
    polygon_overlap,
    tile_windows,
)


POLYGON = ((10.0, 10.0), (30.0, 10.0), (30.0, 20.0), (10.0, 20.0))


def make_render(root: Path):
    pdf = root / "sheet.pdf"
    document = pymupdf.open()
    page = document.new_page(width=144, height=72)
    page.insert_text((65, 36), "#5 @ 12 inches O.C.", fontsize=5)
    document.save(pdf)
    document.close()
    return render_pdf_page(pdf, 1, root / "renders")


def token(identifier: str, text: str, polygon, confidence: float, tile_id: str):
    return OCRToken(
        token_id=identifier,
        document_id="doc-1",
        document_name="plans.pdf",
        page_number=1,
        text=text,
        polygon_pdf=polygon,
        confidence=confidence,
        detection_confidence=confidence,
        engine="ocr_paddleocr",
        engine_version="3.7.0",
        source=OCRSource.OCR,
        model_name="models",
        model_version="PP-OCRv6",
        render_dpi=300,
        tile_id=tile_id,
    )


class TileGeometryTests(unittest.TestCase):
    def test_windows_cover_page_with_overlap_and_no_duplicate_starts(self):
        config = TileConfig(tile_width=300, tile_height=200, overlap_x=50, overlap_y=40)
        windows = tile_windows(600, 400, config)
        self.assertEqual(windows[0][2:4], (0, 0))
        self.assertEqual(windows[-1][2:4], (300, 200))
        self.assertEqual(len({(window[2], window[3]) for window in windows}), len(windows))
        self.assertTrue(all(window[2] + window[4] <= 600 for window in windows))
        self.assertTrue(all(window[3] + window[5] <= 400 for window in windows))
        xs = sorted({window[2] for window in windows})
        ys = sorted({window[3] for window in windows})
        self.assertTrue(all(right - left <= 250 for left, right in zip(xs, xs[1:])))
        self.assertTrue(all(bottom - top <= 160 for top, bottom in zip(ys, ys[1:])))

    def test_tile_cache_is_deterministic_and_hash_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rendered = make_render(root)
            config = TileConfig(tile_width=300, tile_height=200, overlap_x=60, overlap_y=40)
            first = build_tiles(
                rendered.image_path, rendered.metadata, root / "tiles", config
            )
            second = build_tiles(
                rendered.image_path, rendered.metadata, root / "tiles", config
            )
            self.assertGreater(len(first.tiles), 1)
            self.assertEqual(first.tiles, second.tiles)
            self.assertEqual(second.cache_hits, len(second.tiles))
            self.assertEqual(first.tiles[-1].x + first.tiles[-1].width, 600)
            self.assertEqual(first.tiles[-1].y + first.tiles[-1].height, 300)
            corrupted_path = second.image_path(second.tiles[0])
            corrupted_path.write_bytes(b"corrupt")
            repaired = build_tiles(
                rendered.image_path, rendered.metadata, root / "tiles", config
            )
            self.assertEqual(repaired.cache_hits, len(repaired.tiles) - 1)
            self.assertNotEqual(corrupted_path.read_bytes(), b"corrupt")

    def test_polygon_overlap_handles_rotated_quadrilaterals(self):
        left = ((0.0, 1.0), (1.0, 0.0), (2.0, 1.0), (1.0, 2.0))
        right = ((0.5, 1.0), (1.5, 0.0), (2.5, 1.0), (1.5, 2.0))
        iou, containment = polygon_overlap(left, right)
        self.assertGreater(iou, 0.3)
        self.assertGreater(containment, 0.5)


class DeduplicationTests(unittest.TestCase):
    def test_overlap_duplicate_is_retained_exactly_once(self):
        first = token("source-a", '#5 @ 12" O.C.', POLYGON, 0.90, "tile-a")
        shifted = tuple((x + 0.4, y + 0.2) for x, y in POLYGON)
        second = token("source-b", '#5 @ 12" O.C.', shifted, 0.96, "tile-b")
        result = deduplicate_tokens((first, second))
        self.assertEqual(len(result.tokens), 1)
        self.assertEqual(result.tokens[0].tile_id, "tile-b")
        self.assertEqual(len(result.duplicate_groups), 1)

    def test_quote_variants_remain_separate_for_source_rereading(self):
        first = token('source-a', '#5 @ 12" O.C.', POLYGON, .90, 'tile-a')
        second = token('source-b', '#5 @ 12” O.C.', POLYGON, .96, 'tile-b')
        result = deduplicate_tokens((first, second))
        self.assertEqual(len(result.tokens), 2)
        self.assertEqual(len(result.duplicate_groups), 0)

    def test_same_text_in_separate_locations_is_not_merged(self):
        first = token("source-a", "TYP", POLYGON, 0.9, "tile-a")
        distant = tuple((x + 100, y) for x, y in POLYGON)
        second = token("source-b", "TYP", distant, 0.9, "tile-b")
        result = deduplicate_tokens((first, second))
        self.assertEqual(len(result.tokens), 2)
        self.assertEqual(len({value.token_id for value in result.tokens}), 2)

    def test_different_overlapping_text_is_not_merged(self):
        first = token("source-a", "3,000 psf", POLYGON, 0.9, "tile-a")
        second = replace(first, token_id="source-b", text="5,000 psi", tile_id="tile-b")
        result = deduplicate_tokens((first, second))
        self.assertEqual(len(result.tokens), 2)


if __name__ == "__main__":
    unittest.main()
