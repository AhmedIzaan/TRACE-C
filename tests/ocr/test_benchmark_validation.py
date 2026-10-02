import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.extraction.baseline_candidate_extractor import sha256
from src.ocr.validate_benchmark import validate_benchmark


class OCRBenchmarkValidationTests(unittest.TestCase):
    def make_benchmark(self, root: Path, status="UNLABELED", annotations=None):
        pdf = root / "source.pdf"
        document = pymupdf.open()
        document.new_page(width=600, height=800)
        document.new_page(width=600, height=800)
        document.save(pdf)
        document.close()
        page = {
            "benchmark_page_id": "page-1",
            "project_id": "project",
            "source_pdf": "source.pdf",
            "project_relative_path": "source.pdf",
            "document_id": "doc",
            "document_sha256": sha256(pdf),
            "document_type": "STRUCTURAL_OR_DRAWING_SET",
            "page_number": 1,
            "sheet": None,
            "page_width_points": 600,
            "page_height_points": 800,
            "native_text_chars": 0,
            "selection_reasons": ["PIPELINE_NEEDS_OCR"],
            "benchmark_role": "OCR_REQUIRED",
            "split": "HOLDOUT",
        }
        control = {
            **page,
            "benchmark_page_id": "page-2",
            "page_number": 2,
            "benchmark_role": "NATIVE_TEXT_CONTROL",
        }
        benchmark = root / "benchmark"
        benchmark.mkdir()
        (benchmark / "benchmark_manifest.jsonl").write_text(
            json.dumps(page) + "\n" + json.dumps(control) + "\n",
            encoding="utf-8",
        )
        truth = [
            {
                "benchmark_page_id": item["benchmark_page_id"],
                "review_status": status,
                "annotations": annotations or [],
            }
            for item in (page, control)
        ]
        (benchmark / "ground_truth_template.jsonl").write_text(
            "".join(json.dumps(item) + "\n" for item in truth),
            encoding="utf-8",
        )
        return benchmark

    def test_unlabeled_benchmark_is_valid_but_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = validate_benchmark(self.make_benchmark(root), workspace=root)
            self.assertTrue(report["structurally_valid"])
            self.assertFalse(report["ground_truth_complete"])
            self.assertEqual(report["unreviewed_pages"], 2)

    def test_verified_annotations_complete_the_benchmark(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            annotation = {
                "annotation_id": "a1",
                "text": "95% COMPACTION",
                "polygon_pdf": [[10, 10], [100, 10], [100, 30], [10, 30]],
                "reviewer": "reviewer",
            }
            benchmark = self.make_benchmark(root, status="VERIFIED", annotations=[annotation])
            records = [
                json.loads(line)
                for line in (benchmark / "ground_truth_template.jsonl").read_text().splitlines()
            ]
            records[1]["annotations"][0]["annotation_id"] = "a2"
            (benchmark / "ground_truth_template.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in records)
            )
            report = validate_benchmark(benchmark, workspace=root)
            self.assertTrue(report["structurally_valid"])
            self.assertTrue(report["ground_truth_complete"])

    def test_out_of_bounds_polygon_fails_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            annotation = {
                "annotation_id": "a1",
                "text": "TEXT",
                "polygon_pdf": [[-1, 10], [100, 10], [100, 30], [10, 30]],
                "reviewer": "reviewer",
            }
            benchmark = self.make_benchmark(root, status="VERIFIED", annotations=[annotation])
            report = validate_benchmark(benchmark, workspace=root)
            self.assertFalse(report["structurally_valid"])
            self.assertTrue(any("invalid polygon_pdf" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main()
