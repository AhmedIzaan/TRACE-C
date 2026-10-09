"""Controlled Module 8 mechanics tests, not real-document accuracy references."""
import csv
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pymupdf

from src.ingestion.document_pair import create_explicit_pair
from src.ocr.artifacts import native_tokens, validate_page_tokens
from src.ocr.integration import IntegratedOCRConfig, run_pair_ocr
from src.ocr.models import OCRPageContext, OCRSource, OCRToken
from src.ocr.paddle_backend import PaddleOCRBackend
from src.ocr.rendering import RenderConfig, render_pdf_page
from src.ocr.tiling import TileConfig
from src.pipeline.run_pipeline import main as pipeline_main, run_pipeline
from src.comparison.build_comparison_inventory import _candidate_summary, build_inventory
from tests.ocr.test_run_secondary_ocr import FakeBackend as SecondaryBackend
from tests.ocr.test_run_region_processing import FakeStructurePredictor
from src.ocr.pp_structure_backend import PPStructureBackend


def make_pdf(path, texts, *, rotation=0):
    document = pymupdf.open()
    for text in texts:
        page = document.new_page(width=300, height=240)
        page.insert_textbox((20, 20, 280, 220), text, fontsize=8)
        page.set_rotation(rotation)
    document.save(path)
    document.close()


class Predictor:
    def __init__(self, text="Footing allowable bearing pressure is 2,000 psf.", score=.99, fail_on=None, polygon=None):
        self.text, self.score, self.fail_on, self.calls = text, score, fail_on, 0
        self.polygon = polygon or [[40, 40], [700, 40], [700, 100], [40, 100]]

    def predict(self, input):
        self.calls += 1
        if self.calls == self.fail_on:
            raise RuntimeError("Controlled page failure")
        polygon = self.polygon
        return [{"res": {"dt_polys": [polygon], "dt_scores": [.98],
                         "rec_polys": [polygon], "rec_texts": [self.text],
                         "rec_scores": [self.score], "textline_orientation_angles": [0]}}]


def records(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.geo, self.structural = self.root / "geo.pdf", self.root / "structural.pdf"
        self.output = self.root / "output"

    def pair(self, geo=None, structural=None, rotation=0):
        make_pdf(self.geo, geo or ["GEOTECHNICAL REPORT: Allowable bearing pressure is 2,000 psf. Soil conditions and foundations are evaluated."], rotation=rotation)
        make_pdf(self.structural, structural or ["GENERAL STRUCTURAL NOTES: Foundation construction shall use the allowable bearing pressure of 2,000 psf."], rotation=rotation)
        return create_explicit_pair(self.geo, self.structural, project_id="controlled", workspace=self.root)

    def run_pair(self, pair, config=None, predictor=None, **kwargs):
        return run_pair_ocr(pair, self.output, workspace=self.root,
                            config=config or IntegratedOCRConfig(secondary="none"),
                            cache_root=self.root / "cache",
                            primary_factory=lambda: PaddleOCRBackend(predictor=predictor or Predictor()), **kwargs)

    def test_native_only_stays_lazy_and_has_no_fabricated_confidence(self):
        pair = self.pair()
        def forbidden():
            self.fail("Reliable native pages must not initialize optional OCR")
        summary = run_pair_ocr(pair, self.output, workspace=self.root, config=IntegratedOCRConfig(),
                               cache_root=self.root / "cache", primary_factory=forbidden, secondary_factory=forbidden)
        self.assertEqual(summary["status_counts"], {"SUCCEEDED": 2})
        self.assertEqual(summary["ocr_page_count"], 0)
        tokens = records(self.output / "ocr_tokens.jsonl")
        self.assertTrue(tokens)
        self.assertTrue(all(token["source"] == "NATIVE_PDF_TEXT" and token["confidence"] is None for token in tokens))
        self.assertTrue(all(token["review_action"] == "NATIVE_NOT_SCORED" for token in tokens))
        self.assertFalse((self.root / "cache/renders").exists())

    def test_small_raster_deferral_keeps_native_evidence_and_unresolved_coverage(self):
        pair = self.pair()
        with pymupdf.open(self.geo) as document:
            image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 40, 40))
            image.clear_with(50)
            document[0].insert_image((210, 170, 260, 220), stream=image.tobytes('png'))
            changed = self.root / 'mixed.pdf'
            document.save(changed)
        pair = create_explicit_pair(changed, self.structural, project_id='controlled', workspace=self.root)
        def forbidden():
            self.fail('Small unresolved raster must not initialize whole-page OCR')
        summary = run_pair_ocr(pair, self.output, workspace=self.root, config=IntegratedOCRConfig(),
                               cache_root=self.root / 'cache', primary_factory=forbidden, secondary_factory=forbidden)
        self.assertEqual(summary['ocr_page_count'], 0)
        self.assertEqual(summary['status_counts'], {'REVIEW_REQUIRED': 1, 'SUCCEEDED': 1})
        geo_tokens = [t for t in records(self.output / 'ocr_tokens.jsonl') if t['role'] == 'geotechnical']
        self.assertTrue(geo_tokens)
        self.assertTrue(all(t['review_action'] == 'NATIVE_NOT_SCORED' for t in geo_tokens))
        self.assertTrue(any(c['extracted_values'] for c in records(self.output / 'evidence_candidates.jsonl')
                            if c['document_id'] == pair.geotechnical.document_id))
        review = next(r for r in records(self.output / 'ocr_review_queue.jsonl') if r['scope'] == 'RASTER_COVERAGE')
        self.assertEqual(review['coverage'], 'UNRESOLVED')
        self.assertTrue(review['unresolved_image_boxes'])
        with (self.output / 'ocr_page_inventory.csv').open() as stream:
            inventory = build_inventory(list(csv.DictReader(stream)), records(self.output / 'evidence_candidates.jsonl'))
        self.assertTrue(all(r['coverage_status'] == 'UNRESOLVED' and not r['absence_verified'] for r in inventory))

    def test_warm_render_over_budget_fails_without_loading_ocr(self):
        pair = self.pair(structural=["Foundation"])
        render_pdf_page(self.structural, 1, self.root / "cache/renders",
                        source_label=pair.structural.source_path)
        def forbidden():
            self.fail("An over-budget cached page must not initialize OCR")
        summary = run_pair_ocr(
            pair, self.output, workspace=self.root,
            config=IntegratedOCRConfig(secondary="none", render=RenderConfig(max_pixel_count=1)),
            cache_root=self.root / "cache", primary_factory=forbidden, secondary_factory=forbidden)
        self.assertEqual(summary["status_counts"], {"FAILED": 1, "SUCCEEDED": 1})
        self.assertEqual(summary["ocr_page_count"], 0)
        with (self.output / "ocr_page_inventory.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        failed = next(row for row in rows if row["ocr_status"] == "FAILED")
        self.assertIn("max_pixel_count", failed["processing_error"])

    def test_mixed_native_and_ocr_preserve_candidate_token_citations(self):
        pair = self.pair(structural=["Foundation"])
        predictor = Predictor()
        summary = self.run_pair(pair, predictor=predictor)
        self.assertEqual(summary["ocr_page_count"], 1)
        self.assertEqual(predictor.calls, 1)
        tokens = records(self.output / "ocr_tokens.jsonl")
        self.assertEqual({token["source"] for token in tokens}, {"NATIVE_PDF_TEXT", "OCR"})
        ids = {token["token_id"] for token in tokens}
        candidates = records(self.output / "evidence_candidates.jsonl")
        self.assertTrue(candidates)
        self.assertTrue(all(set(candidate["source_token_ids"]) <= ids for candidate in candidates))
        self.assertTrue(all(candidate["coordinate_frame"] == "ROTATED_PAGE_POINTS" for candidate in candidates))

    def test_rotated_native_and_ocr_polygons_use_displayed_page(self):
        pair = self.pair(structural=["Foundation"], rotation=90)
        self.run_pair(pair)
        for token in records(self.output / "ocr_tokens.jsonl"):
            self.assertTrue(all(0 <= x <= 240 and 0 <= y <= 300 for x, y in token["polygon_pdf"]))

    def test_secondary_conflict_preserves_both_readings_but_no_value_hints(self):
        pair = self.pair(structural=["Foundation"])
        summary = self.run_pair(pair, IntegratedOCRConfig(), secondary_factory=lambda: SecondaryBackend("Allowable bearing pressure is 8,000 psf."))
        tokens = records(self.output / "ocr_tokens.jsonl")
        self.assertIn("SECONDARY", {token["hypothesis_role"] for token in tokens})
        structural_candidates = [c for c in records(self.output / "evidence_candidates.jsonl") if c["document_id"] == pair.structural.document_id]
        self.assertTrue(structural_candidates)
        self.assertTrue(all(c["ocr_review_action"] == "REVIEW" and c["extracted_values"] == [] for c in structural_candidates))
        self.assertTrue(any(r["scope"] == "READING" for r in records(self.output / "ocr_review_queue.jsonl")))
        self.assertEqual(summary["status_counts"]["REVIEW_REQUIRED"], 1)

    def test_secondary_agreement_retains_primary_without_promoting_to_evidence(self):
        pair = self.pair(structural=["Foundation"])
        self.run_pair(pair, IntegratedOCRConfig(), secondary_factory=lambda: SecondaryBackend(Predictor().text))
        primary = [t for t in records(self.output / "ocr_tokens.jsonl") if t["source"] == "OCR" and t["hypothesis_role"] == "PRIMARY"]
        self.assertTrue(all(t["review_action"] == "KEEP_PRIMARY" and t["requires_semantic_validation"] for t in primary))

    def test_secondary_failure_preserves_primary_and_abstains(self):
        pair = self.pair(structural=["Foundation"])
        summary = self.run_pair(pair, IntegratedOCRConfig(), secondary_factory=lambda: SecondaryBackend(fail=True))
        self.assertEqual(summary["status_counts"], {"PARTIAL": 1, "SUCCEEDED": 1})
        self.assertTrue(any(t["review_action"] == "ABSTAIN" for t in records(self.output / "ocr_tokens.jsonl")))

    def test_stage_level_secondary_failure_still_exports_primary(self):
        pair = self.pair(structural=["Foundation"])
        with patch("src.ocr.integration.run_secondary_regions", side_effect=ValueError("controlled stage failure")):
            summary = self.run_pair(pair, IntegratedOCRConfig())
        self.assertEqual(summary["status_counts"], {"PARTIAL": 1, "SUCCEEDED": 1})
        self.assertTrue(any(t["review_action"] == "ABSTAIN" for t in records(self.output / "ocr_tokens.jsonl")))

    def test_primary_page_failure_does_not_erase_other_pages(self):
        pair = self.pair(structural=["Foundation", "Footing", "Slab"])
        summary = self.run_pair(pair, predictor=Predictor(fail_on=2))
        self.assertEqual(summary["page_count"], 4)
        self.assertEqual(summary["status_counts"], {"FAILED": 1, "SUCCEEDED": 3})
        self.assertEqual(len(records(self.output / "ocr_stages/primary_page_results.jsonl")), 3)
        with (self.output / "ocr_page_inventory.csv").open() as source:
            rows = list(csv.DictReader(source))
        failed = next(row for row in rows if row["ocr_status"] == "FAILED")
        self.assertEqual(failed["page"], "2")
        self.assertEqual(failed["document_id"], pair.structural.document_id)
        self.assertTrue(any(t["page_number"] == 3 for t in records(self.output / "ocr_tokens.jsonl") if t["source"] == "OCR"))

    def test_explicit_selector_forces_native_control_and_marks_other_ocr_pages_skipped(self):
        pair = self.pair(structural=["Foundation", "Footing"])
        summary = self.run_pair(pair, IntegratedOCRConfig(secondary="none", selected_pages=("geotechnical:1",)))
        self.assertEqual(summary["ocr_page_count"], 1)
        self.assertEqual(summary["status_counts"], {"REVIEW_REQUIRED": 2, "SUCCEEDED": 1})
        self.assertTrue(all(r["reason_code"] == "OCR_PAGE_NOT_SELECTED" for r in records(self.output / "ocr_review_queue.jsonl")))

    def test_bad_selector_and_changed_source_rejected_before_outputs(self):
        pair = self.pair()
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.run_pair(pair, IntegratedOCRConfig(selected_pages=("structural:10",)))
        self.assertFalse(self.output.exists())
        make_pdf(self.structural, ["Changed source"])
        with self.assertRaisesRegex(ValueError, "hash"):
            self.run_pair(pair)
        self.assertFalse(self.output.exists())

    def test_holdout_hash_blocks_all_pages_before_render_or_model_loading(self):
        pair = self.pair(structural=["Foundation", "Footing"])
        manifest = self.root / "benchmarks/ocr/benchmark_manifest.csv"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("document_sha256,split\n" + pair.structural.document_sha256 + ",HOLDOUT\n")
        with patch("src.ocr.integration.render_pdf_page", side_effect=AssertionError("Holdout must not render")):
            summary = self.run_pair(pair)
        self.assertEqual(summary["ocr_page_count"], 0)
        self.assertEqual(summary["status_counts"], {"REVIEW_REQUIRED": 2, "SUCCEEDED": 1})
        self.assertTrue(all(r["reason_code"] == "HOLDOUT_PROTECTED" for r in records(self.output / "ocr_review_queue.jsonl")))

    def test_no_secondary_low_confidence_is_reviewed_not_used_as_value(self):
        pair = self.pair(structural=["Foundation"])
        self.run_pair(pair, predictor=Predictor(score=.6))
        candidates = [c for c in records(self.output / "evidence_candidates.jsonl") if c["document_id"] == pair.structural.document_id]
        self.assertTrue(candidates)
        self.assertTrue(all(c["ocr_review_action"] == "REVIEW" and not c["extracted_values"] for c in candidates))

    def test_unprocessed_table_retains_text_with_explicit_review(self):
        pair = self.pair(structural=["Schedule"])
        self.run_pair(pair, predictor=Predictor("FOOTING SCHEDULE: footing width 24 inches"))
        tokens = [t for t in records(self.output / "ocr_tokens.jsonl") if t["source"] == "OCR"]
        self.assertTrue(tokens)
        self.assertTrue(all(t["region_type"] == "TABLE_OR_SCHEDULE" and t["review_action"] == "REVIEW" for t in tokens))

    def test_tiled_path_keeps_tile_identity_and_audit_records(self):
        pair = self.pair(structural=["Foundation"])
        config = IntegratedOCRConfig(secondary="none", large_sheet_points=100,
                                     tiles=TileConfig(tile_width=800, tile_height=800, overlap_x=100, overlap_y=100))
        summary = self.run_pair(pair, config)
        self.assertGreater(summary["token_count"], 0)
        tokens = [t for t in records(self.output / "ocr_tokens.jsonl") if t["source"] == "OCR"]
        self.assertTrue(all(t["tile_id"].startswith("tile-") for t in tokens))
        self.assertTrue(list((self.output / "ocr_stages/page_runs").glob("*.tiles.jsonl")))

    def test_enabled_tables_keep_cell_coordinates_and_source_hypotheses(self):
        pair = self.pair(structural=["Schedule"])
        predictor = Predictor("FOOTING SCHEDULE", polygon=[[40, 40], [700, 40], [700, 200], [40, 200]])
        self.run_pair(pair, IntegratedOCRConfig(secondary="none", enable_tables=True), predictor=predictor,
                      structure_factory=lambda: PPStructureBackend(predictor=FakeStructurePredictor()))
        tokens = records(self.output / "ocr_tokens.jsonl")
        cells = [t for t in tokens if t["table_id"]]
        self.assertEqual(len(cells), 2)
        self.assertEqual({t["table_column_index"] for t in cells}, {0, 1})
        self.assertTrue(all(t["region_id"] and t["table_row_span"] == 1 for t in cells))
        self.assertEqual(len(records(self.output / "ocr_stages/regions/table_cells.jsonl")), 2)

    def test_missing_primary_dependency_is_a_failed_page_not_lost_native_work(self):
        pair = self.pair(structural=["Foundation"])
        def missing():
            raise RuntimeError("Install optional primary dependency")
        summary = run_pair_ocr(pair, self.output, workspace=self.root,
                               config=IntegratedOCRConfig(secondary="none"), cache_root=self.root / "cache", primary_factory=missing)
        self.assertEqual(summary["status_counts"], {"FAILED": 1, "SUCCEEDED": 1})
        self.assertTrue(records(self.output / "ocr_tokens.jsonl"))

    def test_ruled_table_backend_is_explicit_and_never_initializes_pp_structure(self):
        pair = self.pair(structural=['Schedule'])
        predictor = Predictor('FOOTING SCHEDULE', polygon=[[40,40],[700,40],[700,200],[40,200]])
        def forbidden():
            self.fail('Ruled path must not initialize/download PP-Structure')
        summary = self.run_pair(pair, IntegratedOCRConfig(secondary='none',enable_tables=True,table_backend='ruled'),
                                predictor=predictor, structure_factory=forbidden)
        region_run = json.loads((self.output / 'ocr_stages/regions/region_run.json').read_text())
        self.assertTrue(region_run['ruled_tables_enabled'])
        self.assertFalse(region_run['pp_structure_enabled'])
        self.assertEqual(region_run['table_cell_count'], 0)  # No drawn grid in fixture.
        self.assertTrue(any('NO_CLOSED_RULED_GRID' in w for r in records(self.output / 'ocr_stages/regions/region_page_results.jsonl')
                            for w in r['warnings']))
        self.assertEqual(summary['status_counts']['PARTIAL'], 1)

    def test_unknown_table_backend_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'table_backend'):
            IntegratedOCRConfig(table_backend='guess')

    def test_strict_integrated_failure_still_publishes_completed_artifacts(self):
        self.pair(structural=["Foundation"])
        config = IntegratedOCRConfig(secondary="none", render=RenderConfig(max_pixel_count=1))
        with self.assertRaisesRegex(RuntimeError, "preserved"):
            run_pipeline(None, self.output, geotechnical_pdf=self.geo, structural_pdf=self.structural,
                         integrated_ocr=config, ocr_cache=self.root / "cache", strict=True)
        self.assertTrue((self.output / "pipeline_summary.json").exists())
        self.assertTrue((self.output / "comparisons/comparison_inventory.jsonl").exists())
        self.assertTrue(records(self.output / "ocr_tokens.jsonl"))

    def test_render_memory_failure_keeps_native_success(self):
        pair = self.pair(structural=["Foundation"])
        summary = self.run_pair(pair, IntegratedOCRConfig(secondary="none", render=RenderConfig(max_pixel_count=1)))
        self.assertEqual(summary["status_counts"], {"FAILED": 1, "SUCCEEDED": 1})
        self.assertTrue(records(self.output / "ocr_tokens.jsonl"))

    def test_repeat_same_output_is_deterministic_and_requires_overwrite(self):
        pair = self.pair(structural=["Foundation"])
        self.run_pair(pair)
        filenames = ("ocr_page_inventory.csv", "ocr_tokens.jsonl", "ocr_review_queue.jsonl", "ocr_run_summary.json", "evidence_candidates.jsonl")
        first = {name: (self.output / name).read_bytes() for name in filenames}
        with self.assertRaises(FileExistsError):
            self.run_pair(pair)
        self.run_pair(pair, overwrite=True)
        self.assertEqual(first, {name: (self.output / name).read_bytes() for name in filenames})

    def test_overwrite_drops_stale_secondary_stage_and_rejects_unrelated_files(self):
        pair = self.pair(structural=["Foundation"])
        self.run_pair(pair, IntegratedOCRConfig(), secondary_factory=lambda: SecondaryBackend(Predictor().text))
        self.assertTrue((self.output / "ocr_stages/secondary").exists())
        self.run_pair(pair, overwrite=True)
        self.assertFalse((self.output / "ocr_stages/secondary").exists())
        unrelated = self.output / "ocr_stages/notes.txt"
        unrelated.write_text("Keep user notes")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            self.run_pair(pair, overwrite=True)
        self.assertEqual(unrelated.read_text(), "Keep user notes")

    def test_native_null_confidence_round_trip_but_ocr_null_is_rejected(self):
        pair = self.pair()
        self.run_pair(pair)
        payload = records(self.output / "ocr_tokens.jsonl")[0]
        fields = {key: value for key, value in payload.items() if key in OCRToken.__dataclass_fields__}
        token = OCRToken.from_dict(fields)
        self.assertIsNone(token.confidence)
        with self.assertRaisesRegex(ValueError, "Only native"):
            replace(token, source=OCRSource.OCR)
        with self.assertRaisesRegex(ValueError, "outside"):
            validate_page_tokens((replace(token, polygon_pdf=((0, 0), (301, 0), (301, 20), (0, 20))),),
                                 OCRPageContext(token.document_id, token.document_name, 1, 300, 240, "GEOTECHNICAL"))

    def test_native_edge_geometry_retains_original_bounds_and_visible_polygon(self):
        page = unittest.mock.Mock()
        page.rotation_matrix = pymupdf.Matrix(1, 0, 0, 1, 0, 0)
        page.get_text.return_value = [(-3, 20, 30, 40, "Edge label", 0, 0)]
        context = OCRPageContext("doc", "report.pdf", 1, 300, 240, "GEOTECHNICAL")
        tokens = native_tokens(page, context)
        validate_page_tokens(tokens, context)
        self.assertEqual(tokens[0].polygon_pdf[0], (0, 20))
        self.assertEqual(tokens[0].native_unclipped_polygon_pdf[0], (-3, 20))
        self.assertEqual(OCRToken.from_dict(tokens[0].to_dict()), tokens[0])

    def test_native_page_edge_labels_go_to_review_without_losing_whole_page(self):
        self.pair()
        with pymupdf.open(self.geo) as document:
            document[0].insert_text((0, 5), "59.6", fontsize=7)
            document.saveIncr()
        pair = create_explicit_pair(self.geo, self.structural, project_id="controlled", workspace=self.root)
        summary = self.run_pair(pair)
        self.assertEqual(summary["status_counts"], {"REVIEW_REQUIRED": 1, "SUCCEEDED": 1})
        tokens = records(self.output / "ocr_tokens.jsonl")
        clipped = [token for token in tokens if token["native_unclipped_polygon_pdf"]]
        self.assertTrue(clipped)
        self.assertTrue(all(token["review_action"] == "REVIEW" and not token["value_hints_eligible"] for token in clipped))
        self.assertTrue(any(token["text"].startswith("GEOTECHNICAL") for token in tokens))

    def test_comparison_defensively_rejects_values_in_review_candidates(self):
        candidate = {"ocr_review_action": "REVIEW", "source_text": "Bearing 2,000 psf",
                     "extracted_values": [{"value": "2,000", "unit": "psf"}]}
        summary = _candidate_summary(candidate, ("psf",))
        self.assertEqual(summary["compatible_values"], [])
        self.assertEqual(summary["all_extracted_values"], [])
        self.assertEqual(summary["ocr_review_action"], "REVIEW")

    def test_full_pair_pipeline_includes_ocr_and_comparison_provenance(self):
        self.pair(structural=["Foundation"])
        with patch("src.ocr.integration.PaddleOCRBackend", side_effect=lambda config: PaddleOCRBackend(config, predictor=Predictor())):
            summary = run_pipeline(None, self.output, geotechnical_pdf=self.geo, structural_pdf=self.structural,
                                   integrated_ocr=IntegratedOCRConfig(secondary="none"), ocr_cache=self.root / "cache")
        self.assertEqual(summary["ocr"]["page_count"], 2)
        self.assertEqual(summary["baseline"]["ocr_pages"], 1)
        inventory = records(self.output / "comparisons/comparison_inventory.jsonl")
        references = [c for row in inventory for c in row["drawing_candidates"]]
        self.assertTrue(references)
        self.assertTrue(all(c["source_token_ids"] and c["coordinate_frame"] == "ROTATED_PAGE_POINTS" for c in references))

    def test_cli_rejects_ambiguous_engine_options_before_writes(self):
        self.pair()
        with self.assertRaisesRegex(SystemExit, "not both"):
            pipeline_main(["--geotechnical", str(self.geo), "--structural", str(self.structural),
                           "--output", str(self.output), "--ocr", "--ocr-engine", "paddle"])
        self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(SystemExit, "require"):
            pipeline_main(["--output", str(self.output), "--ocr-page", "structural:1"])

    def test_overwrite_cannot_delete_reports_inside_the_output_directory(self):
        self.pair()
        before = self.geo.read_bytes(), self.structural.read_bytes()
        with self.assertRaisesRegex(ValueError, "original input"):
            run_pipeline(None, self.root, geotechnical_pdf=self.geo, structural_pdf=self.structural,
                         integrated_ocr=IntegratedOCRConfig(), overwrite=True)
        self.assertEqual(before, (self.geo.read_bytes(), self.structural.read_bytes()))


if __name__ == "__main__":
    unittest.main()
