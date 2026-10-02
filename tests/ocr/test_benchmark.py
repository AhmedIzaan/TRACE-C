import json
import tempfile
import unittest
from pathlib import Path

from src.ocr.build_benchmark import (
    BenchmarkPage,
    _ground_truth_records,
    _project_id,
    _split_for_document,
    write_benchmark,
)


def benchmark_page(page_id="page-1"):
    return BenchmarkPage(
        benchmark_page_id=page_id,
        project_id="oaks",
        source_pdf="data/oaks/plans.pdf",
        project_relative_path="Plans/plans.pdf",
        document_id="doc-1",
        document_sha256="a" * 64,
        document_type="STRUCTURAL_OR_DRAWING_SET",
        page_number=20,
        sheet=None,
        page_width_points=2592,
        page_height_points=1728,
        native_text_chars=0,
        selection_reasons=("PIPELINE_NEEDS_OCR",),
        benchmark_role="OCR_REQUIRED",
        split="DEVELOPMENT",
    )


class OCRBenchmarkTests(unittest.TestCase):
    def test_project_id_trims_problematic_trailing_space(self):
        self.assertEqual(
            _project_id(Path("Oaks Stairway & Overlook Project ")),
            "oaks_stairway_overlook_project",
        )

    def test_split_is_stable_per_document(self):
        first = _split_for_document("oaks", "document")
        self.assertEqual(first, _split_for_document("oaks", "document"))
        self.assertIn(first, {"DEVELOPMENT", "HOLDOUT"})

    def test_write_outputs_without_copying_source_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "benchmark"
            write_benchmark([benchmark_page()], output)
            payload = json.loads(
                (output / "benchmark_manifest.jsonl").read_text(encoding="utf-8")
            )
            self.assertEqual(payload["source_pdf"], "data/oaks/plans.pdf")
            self.assertFalse((output / "plans.pdf").exists())

    def test_ground_truth_annotations_survive_regeneration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ground_truth_template.jsonl"
            existing = {
                "benchmark_page_id": "page-1",
                "review_status": "VERIFIED",
                "annotations": [{"text": "95% COMPACTION"}],
            }
            path.write_text(json.dumps(existing) + "\n", encoding="utf-8")
            records = _ground_truth_records([benchmark_page()], path)
            self.assertEqual(records, [existing])

    def test_removed_ground_truth_is_retained_as_orphan(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ground_truth_template.jsonl"
            existing = {
                "benchmark_page_id": "old-page",
                "review_status": "VERIFIED",
                "annotations": [{"text": "DO NOT LOSE"}],
            }
            path.write_text(json.dumps(existing) + "\n", encoding="utf-8")
            records = _ground_truth_records([benchmark_page()], path)
            orphan = next(item for item in records if item["benchmark_page_id"] == "old-page")
            self.assertTrue(orphan["orphaned_from_manifest"])
            self.assertEqual(orphan["annotations"][0]["text"], "DO NOT LOSE")


if __name__ == "__main__":
    unittest.main()
