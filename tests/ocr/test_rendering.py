import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pymupdf

from src.ocr.rendering import (
    COORDINATE_SPACE,
    PageCoordinateTransform,
    RenderConfig,
    render_pdf_page,
)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_pdf(
    path: Path,
    *,
    width: float = 144,
    height: float = 72,
    text: str | None = "Foundation note",
    rotation: int = 0,
) -> None:
    document = pymupdf.open()
    page = document.new_page(width=width, height=height)
    if text:
        page.insert_text((10, 30), text, fontsize=8)
    if rotation:
        page.set_rotation(rotation)
    document.save(path)
    document.close()


class CoordinateTransformTests(unittest.TestCase):
    def test_point_and_polygon_round_trip_with_fractional_scale(self):
        transform = PageCoordinateTransform(611.2, 791.7, 2547, 3299)
        points = ((0.0, 0.0), (12.345, 67.89), (611.2, 791.7))
        raster = transform.pdf_to_pixel_polygon(points)
        restored = transform.pixel_to_pdf_polygon(raster)
        for expected, actual in zip(points, restored):
            self.assertAlmostEqual(expected[0], actual[0], places=9)
            self.assertAlmostEqual(expected[1], actual[1], places=9)

    def test_invalid_transform_is_rejected(self):
        with self.assertRaises(ValueError):
            PageCoordinateTransform(0, 100, 300, 400)


class PDFRenderingTests(unittest.TestCase):
    def test_300_and_400_dpi_have_expected_dimensions_and_distinct_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "page.pdf"
            make_pdf(pdf)
            first = render_pdf_page(
                pdf, 1, root / "renders", config=RenderConfig(dpi=300)
            )
            second = render_pdf_page(
                pdf, 1, root / "renders", config=RenderConfig(dpi=400)
            )
            self.assertEqual((first.metadata.pixel_width, first.metadata.pixel_height), (600, 300))
            self.assertEqual((second.metadata.pixel_width, second.metadata.pixel_height), (800, 400))
            self.assertNotEqual(first.metadata.render_id, second.metadata.render_id)
            self.assertEqual(first.metadata.coordinate_space, COORDINATE_SPACE)

    def test_all_cardinal_rotations_use_displayed_dimensions_and_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for rotation in (0, 90, 180, 270):
                with self.subTest(rotation=rotation):
                    pdf = root / f"rotated-{rotation}.pdf"
                    make_pdf(pdf, width=200, height=100, rotation=rotation)
                    result = render_pdf_page(pdf, 1, root / "renders")
                    metadata = result.metadata
                    expected_size = (200, 100) if rotation in (0, 180) else (100, 200)
                    self.assertEqual(metadata.page_rotation_degrees, rotation)
                    self.assertAlmostEqual(metadata.page_width_points, expected_size[0])
                    self.assertAlmostEqual(metadata.page_height_points, expected_size[1])
                    point = (
                        metadata.page_width_points * 0.275,
                        metadata.page_height_points * 0.725,
                    )
                    restored = metadata.transform.pixel_to_pdf_point(
                        metadata.transform.pdf_to_pixel_point(point)
                    )
                    self.assertAlmostEqual(restored[0], point[0], places=9)
                    self.assertAlmostEqual(restored[1], point[1], places=9)

    def test_render_is_cached_and_source_pdf_is_not_mutated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "source.pdf"
            make_pdf(pdf)
            before = file_hash(pdf)
            first = render_pdf_page(pdf, 1, root / "renders")
            first_image_hash = file_hash(first.image_path)
            second = render_pdf_page(pdf, 1, root / "renders")
            self.assertFalse(first.cache_hit)
            self.assertTrue(second.cache_hit)
            self.assertEqual(first.metadata.render_id, second.metadata.render_id)
            self.assertEqual(first_image_hash, file_hash(second.image_path))
            self.assertEqual(before, file_hash(pdf))
            stored = json.loads(second.metadata_path.read_text(encoding="utf-8"))
            self.assertEqual(stored["image_sha256"], first_image_hash)

    def test_blank_and_nonblank_pages_are_distinguished(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            blank_pdf = root / "blank.pdf"
            content_pdf = root / "content.pdf"
            make_pdf(blank_pdf, text=None)
            make_pdf(content_pdf, text="S1.1")
            blank = render_pdf_page(blank_pdf, 1, root / "renders")
            content = render_pdf_page(content_pdf, 1, root / "renders")
            self.assertTrue(blank.metadata.is_blank)
            self.assertFalse(blank.metadata.is_usable)
            self.assertIn("BLANK_PAGE", blank.metadata.warnings)
            self.assertFalse(content.metadata.is_blank)
            self.assertTrue(content.metadata.is_usable)
            self.assertGreater(content.metadata.ink_fraction, 0)

    def test_inconsistent_cache_metadata_is_not_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "source.pdf"
            make_pdf(pdf)
            first = render_pdf_page(pdf, 1, root / "renders")
            metadata = json.loads(first.metadata_path.read_text(encoding="utf-8"))
            metadata["pixel_width"] += 1
            first.metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            second = render_pdf_page(pdf, 1, root / "renders")
            self.assertFalse(second.cache_hit)
            self.assertEqual(second.metadata.pixel_width, 600)

    def test_pixel_guard_fails_before_large_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "page.pdf"
            make_pdf(pdf)
            with self.assertRaisesRegex(ValueError, "max_pixel_count"):
                render_pdf_page(
                    pdf,
                    1,
                    root / "renders",
                    config=RenderConfig(dpi=300, max_pixel_count=100),
                )
            self.assertFalse((root / "renders").exists())

    def test_current_pixel_budget_applies_before_cache_lookup_or_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "page.pdf"
            for rotation in (0, 90, 180, 270):
                for dpi in (300, 400):
                    with self.subTest(rotation=rotation, dpi=dpi):
                        pdf = root / f"page-{rotation}-{dpi}.pdf"
                        make_pdf(pdf, rotation=rotation)
                        first = render_pdf_page(pdf, 1, root / "warm", config=RenderConfig(dpi=dpi))
                        before = {p.name: p.read_bytes() for p in (root / "warm").iterdir()}
                        pixels = first.metadata.pixel_width * first.metadata.pixel_height
                        for cache, refresh in ((root / "cold", False), (root / "warm", False),
                                               (root / "warm", True)):
                            with patch("src.ocr.rendering._load_cache") as load_cache, \
                                 patch("src.ocr.rendering._blank_check") as blank_check, \
                                 patch("src.ocr.rendering.fitz.Page.get_pixmap") as rasterize:
                                with self.assertRaisesRegex(ValueError, "exceeds max_pixel_count"):
                                    render_pdf_page(pdf, 1, cache, refresh=refresh,
                                                    config=RenderConfig(dpi=dpi, max_pixel_count=pixels - 1))
                                load_cache.assert_not_called()
                                blank_check.assert_not_called()
                                rasterize.assert_not_called()
                        self.assertFalse((root / "cold").exists())
                        self.assertEqual(before, {p.name: p.read_bytes() for p in (root / "warm").iterdir()})
                        # Equal and increased limits reuse the original content key.
                        for limit in (pixels, pixels + 1):
                            reused = render_pdf_page(pdf, 1, root / "warm",
                                                     config=RenderConfig(dpi=dpi, max_pixel_count=limit))
                            self.assertTrue(reused.cache_hit)
                            self.assertEqual(first.metadata.render_id, reused.metadata.render_id)

    def test_cached_actual_dimensions_also_obey_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "page.pdf"
            make_pdf(pdf)
            first = render_pdf_page(pdf, 1, root / "warm")
            oversized = replace(first, metadata=replace(first.metadata, pixel_width=601), cache_hit=True)
            with patch("src.ocr.rendering._load_cache", return_value=oversized), \
                 patch("src.ocr.rendering._blank_check") as blank_check:
                with self.assertRaisesRegex(ValueError, "Cached image.*max_pixel_count"):
                    render_pdf_page(pdf, 1, root / "warm", config=RenderConfig(max_pixel_count=180000))
                blank_check.assert_not_called()


if __name__ == "__main__":
    unittest.main()
