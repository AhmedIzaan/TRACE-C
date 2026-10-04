import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.models import OCRPageContext, OCRSource, OCRToken
from src.ocr.regions import (
    LayoutDetection,
    RegionConfig,
    RegionRoute,
    RegionSource,
    RegionType,
    analyze_regions,
    crop_region,
)
from src.ocr.rendering import render_pdf_page


def polygon(x, y, width=80, height=20):
    return ((x, y), (x + width, y), (x + width, y + height), (x, y + height))


def token(identifier, text, x, y):
    return OCRToken(
        token_id=identifier,
        document_id="structural-doc",
        document_name="plans.pdf",
        page_number=1,
        text=text,
        polygon_pdf=polygon(x, y),
        confidence=0.95,
        engine="ocr_paddleocr",
        engine_version="3.7.0",
        source=OCRSource.OCR,
        model_name="models",
        model_version="PP-OCRv6",
        render_dpi=300,
    )


def context():
    return OCRPageContext(
        document_id="structural-doc",
        document_name="plans.pdf",
        page_number=1,
        page_width_points=1000,
        page_height_points=1000,
        document_type="STRUCTURAL_OR_DRAWING_SET",
    )


class RegionAnalysisTests(unittest.TestCase):
    def test_engineering_region_types_and_provenance_are_retained(self):
        tokens = (
            token("notes", "GENERAL NOTES", 40, 40),
            token("schedule", "FOOTING SCHEDULE", 600, 40),
            token("plan", "FOUNDATION PLAN", 40, 500),
            token("title-a", "ISSUE DATE SCALE", 700, 760),
            token("title-b", "DRAWN BY CHECKED BY JOB NUMBER", 700, 800),
        )
        result = analyze_regions(context(), tokens, config=RegionConfig())
        region_types = {region.region_type for region in result.regions}
        self.assertEqual(
            region_types,
            {
                RegionType.GENERAL_NOTES,
                RegionType.TABLE_OR_SCHEDULE,
                RegionType.PLAN_DETAIL_SECTION,
                RegionType.TITLE_OR_REVISION_BLOCK,
            },
        )
        self.assertEqual(len(result.tokens), len(tokens))
        for value in result.tokens:
            self.assertIsNotNone(value.region_id)
            self.assertIsNotNone(value.region_type)
            self.assertIsNotNone(value.region_polygon_pdf)
        table = next(
            region
            for region in result.regions
            if region.region_type == RegionType.TABLE_OR_SCHEDULE
        )
        self.assertEqual(table.route, RegionRoute.PP_STRUCTURE_TABLE)

    def test_generic_layout_label_is_mapped_but_preserved(self):
        detection = LayoutDetection(
            label="table", polygon_pdf=polygon(100, 100, 300, 200), confidence=0.91
        )
        value = token("cell-text", "F1 24 inches", 150, 150)
        result = analyze_regions(context(), (value,), layout_detections=(detection,))
        region = result.regions[0]
        self.assertEqual(region.region_type, RegionType.TABLE_OR_SCHEDULE)
        self.assertEqual(region.source, RegionSource.PP_STRUCTURE_LAYOUT)
        self.assertEqual(region.source_label, "table")
        self.assertEqual(region.confidence, 0.91)

    def test_region_crop_is_cached_and_hash_verified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "page.pdf"
            document = pymupdf.open()
            page = document.new_page(width=240, height=120)
            page.insert_text((20, 40), "FOOTING SCHEDULE")
            document.save(pdf)
            document.close()
            rendered = render_pdf_page(pdf, 1, root / "renders")
            page_context = OCRPageContext(
                document_id="structural-doc",
                document_name="page.pdf",
                page_number=1,
                page_width_points=240,
                page_height_points=120,
                document_type="STRUCTURAL_OR_DRAWING_SET",
            )
            analysis = analyze_regions(
                page_context,
                (token("schedule", "FOOTING SCHEDULE", 20, 20),),
            )
            region = analysis.regions[0]
            first = crop_region(
                rendered.image_path, rendered.metadata, region, root / "crops"
            )
            second = crop_region(
                rendered.image_path, rendered.metadata, region, root / "crops"
            )
            self.assertFalse(first.cache_hit)
            self.assertTrue(second.cache_hit)
            self.assertEqual(first.image_sha256, second.image_sha256)


if __name__ == "__main__":
    unittest.main()
