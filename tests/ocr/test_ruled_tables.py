"""Artificial grid mechanics, never real-project reference evidence."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import pymupdf as fitz

from src.ocr.ruled_tables import assign_ruled_cells
from src.ocr.regions import DocumentRegion, RegionRoute, RegionSource, RegionType
from src.ocr.rendering import PageCoordinateTransform
from tests.ocr.test_regions import token, polygon


class RuledTableTests(unittest.TestCase):
    def reading(self, identifier, text, x, y, region):
        return replace(token(identifier, text, x, y), region_id=region.region_id,
                       region_type=region.region_type.value, region_polygon_pdf=region.polygon_pdf)

    def grid(self, root, closed=True):
        with fitz.open() as document:
            page = document.new_page(width=240, height=160)
            if closed:
                for x in (10, 110, 230):
                    page.draw_line((x, 10), (x, 150), width=1)
                for y in (10, 70, 150):
                    page.draw_line((10, y), (230, y), width=1)
            path = root / 'grid.png'
            page.get_pixmap().save(path)
        region = DocumentRegion('region-controlled', 'structural-doc', 1, RegionType.TABLE_OR_SCHEDULE,
                                RegionRoute.PP_STRUCTURE_TABLE, polygon(0, 0, 240, 160),
                                RegionSource.TRACE_C_RULED_GRID, None, 'CONTROLLED_FIXTURE', ())
        transform = PageCoordinateTransform(240, 160, 240, 160)
        return path, region, transform

    def test_complete_readings_map_to_real_cells_without_rewriting(self):
        with tempfile.TemporaryDirectory() as directory:
            path, region, transform = self.grid(Path(directory))
            readings = [self.reading('a', 'Concrete', 20, 20, region),
                        self.reading('b', '3000', 120, 90, region),
                        self.reading('cross', 'Across cells', 80, 90, region)]
            updated, cells, warnings = assign_ruled_cells(path, readings, transform, region)
            self.assertEqual(len(cells), 4)
            self.assertEqual((updated[0].table_row_index, updated[0].table_column_index), (0, 0))
            self.assertEqual((updated[1].table_row_index, updated[1].table_column_index), (1, 1))
            self.assertIsNone(updated[2].table_id)
            for old, new in zip(readings, updated):
                for field in ('text', 'confidence', 'engine', 'polygon_pdf', 'token_id'):
                    self.assertEqual(getattr(old, field), getattr(new, field))
            self.assertIn('UNASSIGNED_TABLE_TEXT_REMAINS_REVIEW_ONLY', warnings)

    def test_no_grid_and_budget_never_invent_cells(self):
        with tempfile.TemporaryDirectory() as directory:
            path, region, transform = self.grid(Path(directory), closed=False)
            reading = self.reading('a', '3000', 20, 20, region)
            updated, cells, warnings = assign_ruled_cells(path, [reading], transform, region)
            self.assertEqual(cells, ())
            self.assertIsNone(updated[0].table_id)
            self.assertIn('NO_CLOSED_RULED_GRID', warnings)
            with self.assertRaisesRegex(ValueError, 'pixel budget'):
                assign_ruled_cells(path, [reading], transform, region, max_pixels=1)
