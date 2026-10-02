import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.extraction.baseline_candidate_extractor import sha256
from src.ocr.build_benchmark import (
    BenchmarkPage,
    assign_project_splits,
    write_benchmark,
)
from src.ocr.validate_benchmark import validate_benchmark


def make_pdf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((40, 60), text)
    document.save(path)
    document.close()


def page(
    source: Path,
    *,
    project: str,
    document_id: str,
    document_type: str,
    role: str,
) -> BenchmarkPage:
    control = role == "NATIVE_TEXT_CONTROL"
    return BenchmarkPage(
        benchmark_page_id=f"{project}-{document_id}",
        project_id=project,
        source_pdf=str(source),
        project_relative_path=source.name,
        document_id=document_id,
        document_sha256=sha256(source),
        document_type=document_type,
        page_number=1,
        sheet=None,
        page_width_points=600,
        page_height_points=800,
        page_rotation_degrees=0,
        native_text_chars=100 if control else 0,
        selection_reasons=(
            "HIGH_NATIVE_TEXT_CONTROL" if control else "PIPELINE_NEEDS_OCR",
        ),
        benchmark_role=role,
        reference_kind=(
            "AUTO_NATIVE_TEXT" if control else "UNSCORED_CHALLENGE"
        ),
        content_tags=(
            "native_text_control" if control else "ocr_required",
            (
                "geotechnical_report"
                if document_type == "GEOTECHNICAL"
                else "structural_report"
            ),
        ),
        split="DEVELOPMENT",
    )


class OCRBenchmarkValidationTests(unittest.TestCase):
    def make_benchmark(self, root: Path) -> Path:
        entries = []
        for project in ("development_project", "holdout_project"):
            geo = root / project / "geo.pdf"
            structural = root / project / "structural.pdf"
            make_pdf(geo, "Geotechnical bearing pressure 3,000 psf")
            make_pdf(structural, "Structural drawing image-only challenge")
            entries.extend(
                [
                    page(
                        geo,
                        project=project,
                        document_id=f"{project}-geo",
                        document_type="GEOTECHNICAL",
                        role="NATIVE_TEXT_CONTROL",
                    ),
                    page(
                        structural,
                        project=project,
                        document_id=f"{project}-structural",
                        document_type="STRUCTURAL_OR_DRAWING_SET",
                        role="OCR_REQUIRED",
                    ),
                ]
            )
        entries = assign_project_splits(
            entries,
            holdout_projects={"holdout_project"},
        )
        benchmark = root / "benchmark"
        write_benchmark(entries, benchmark, workspace=root)
        return benchmark

    def test_complete_automatic_benchmark_is_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = validate_benchmark(
                self.make_benchmark(root),
                workspace=root,
            )
            self.assertTrue(report["structurally_valid"])
            self.assertTrue(report["benchmark_ready"])
            self.assertEqual(report["auto_reference_pages"], 2)
            self.assertEqual(report["challenge_pages"], 2)
            self.assertEqual(
                report["project_splits"],
                {
                    "development_project": "DEVELOPMENT",
                    "holdout_project": "HOLDOUT",
                },
            )

    def test_challenge_cannot_be_marked_verified_empty_to_fake_truth(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            benchmark = self.make_benchmark(root)
            records = [
                json.loads(line)
                for line in (benchmark / "ocr_reference.jsonl")
                .read_text()
                .splitlines()
            ]
            challenge = next(
                record
                for record in records
                if record["reference_status"] == "UNSCORED_CHALLENGE"
            )
            challenge["reference_status"] = "AUTO_VERIFIED_NATIVE"
            challenge["reference_source"] = "PYMUPDF_NATIVE_TEXT"
            challenge["annotations"] = []
            (benchmark / "ocr_reference.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in records)
            )
            report = validate_benchmark(benchmark, workspace=root)
            self.assertFalse(report["structurally_valid"])
            self.assertTrue(
                any(
                    "expected reference_status" in error
                    for error in report["errors"]
                )
            )

    def test_out_of_bounds_native_polygon_fails_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            benchmark = self.make_benchmark(root)
            records = [
                json.loads(line)
                for line in (benchmark / "ocr_reference.jsonl")
                .read_text()
                .splitlines()
            ]
            control = next(
                record
                for record in records
                if record["reference_status"] == "AUTO_VERIFIED_NATIVE"
            )
            control["annotations"][0]["polygon_pdf"][0][0] = -1
            (benchmark / "ocr_reference.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in records)
            )
            report = validate_benchmark(benchmark, workspace=root)
            self.assertFalse(report["structurally_valid"])
            self.assertTrue(
                any("invalid polygon_pdf" in error for error in report["errors"])
            )

    def test_project_split_leakage_fails_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            benchmark = self.make_benchmark(root)
            records = [
                json.loads(line)
                for line in (benchmark / "benchmark_manifest.jsonl")
                .read_text()
                .splitlines()
            ]
            records[0]["split"] = "HOLDOUT"
            (benchmark / "benchmark_manifest.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in records)
            )
            report = validate_benchmark(benchmark, workspace=root)
            self.assertFalse(report["structurally_valid"])
            self.assertTrue(
                any("Project leaks" in error for error in report["errors"])
            )

    def test_missing_synthetic_category_fails_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            benchmark = self.make_benchmark(root)
            cases = [
                json.loads(line)
                for line in (benchmark / "synthetic_cases.jsonl")
                .read_text()
                .splitlines()
            ]
            cases = [
                case for case in cases if case["category"] != "bearing_pressure"
            ]
            (benchmark / "synthetic_cases.jsonl").write_text(
                "".join(json.dumps(case) + "\n" for case in cases)
            )
            report = validate_benchmark(benchmark, workspace=root)
            self.assertFalse(report["structurally_valid"])
            self.assertTrue(
                any(
                    "missing categories" in error
                    for error in report["errors"]
                )
            )


if __name__ == "__main__":
    unittest.main()
