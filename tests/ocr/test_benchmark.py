import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.extraction.baseline_candidate_extractor import sha256
from src.ocr.build_benchmark import (
    BenchmarkPage,
    SYNTHETIC_CASES,
    assign_project_splits,
    write_benchmark,
)


def make_pdf(path: Path, text: str = "Foundation notes 3,000 psf") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((40, 60), text)
    document.save(path)
    document.close()


def benchmark_page(
    source: Path,
    *,
    project_id: str = "project",
    document_id: str = "doc-1",
    document_type: str = "STRUCTURAL_OR_DRAWING_SET",
    role: str = "OCR_REQUIRED",
    page_id: str = "page-1",
) -> BenchmarkPage:
    is_control = role == "NATIVE_TEXT_CONTROL"
    return BenchmarkPage(
        benchmark_page_id=page_id,
        project_id=project_id,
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
        native_text_chars=30 if is_control else 0,
        selection_reasons=(
            "HIGH_NATIVE_TEXT_CONTROL" if is_control else "PIPELINE_NEEDS_OCR",
        ),
        benchmark_role=role,
        reference_kind=(
            "AUTO_NATIVE_TEXT" if is_control else "UNSCORED_CHALLENGE"
        ),
        content_tags=(
            "native_text_control" if is_control else "ocr_required",
            "structural_report",
        ),
        split="DEVELOPMENT",
    )


class OCRBenchmarkTests(unittest.TestCase):
    def test_project_split_is_stable_and_project_isolated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first_pdf = root / "first.pdf"
            second_pdf = root / "second.pdf"
            make_pdf(first_pdf)
            make_pdf(second_pdf)
            entries = [
                benchmark_page(first_pdf, project_id="alpha", page_id="a"),
                benchmark_page(second_pdf, project_id="beta", page_id="b"),
            ]
            assigned = assign_project_splits(
                entries,
                holdout_projects={"beta"},
            )
            self.assertEqual(
                {entry.split for entry in assigned if entry.project_id == "alpha"},
                {"DEVELOPMENT"},
            )
            self.assertEqual(
                {entry.split for entry in assigned if entry.project_id == "beta"},
                {"HOLDOUT"},
            )

    def test_single_project_cannot_claim_project_level_holdout(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "one.pdf"
            make_pdf(pdf)
            with self.assertRaises(ValueError):
                assign_project_splits([benchmark_page(pdf)])

    def test_write_outputs_without_copying_source_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "plans.pdf"
            make_pdf(pdf)
            output = root / "benchmark"
            write_benchmark(
                [benchmark_page(pdf)],
                output,
                workspace=root,
            )
            payload = json.loads(
                (output / "benchmark_manifest.jsonl").read_text(encoding="utf-8")
            )
            self.assertEqual(payload["source_pdf"], str(pdf))
            self.assertFalse((output / "plans.pdf").exists())
            self.assertTrue((output / "ocr_reference.jsonl").is_file())
            self.assertTrue((output / "synthetic_cases.jsonl").is_file())

    def test_native_control_receives_automatic_text_and_polygon_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "control.pdf"
            make_pdf(pdf, "Allowable bearing pressure = 3,000 psf")
            output = root / "benchmark"
            write_benchmark(
                [
                    benchmark_page(
                        pdf,
                        role="NATIVE_TEXT_CONTROL",
                    )
                ],
                output,
                workspace=root,
            )
            reference = json.loads(
                (output / "ocr_reference.jsonl").read_text(encoding="utf-8")
            )
            self.assertEqual(
                reference["reference_status"],
                "AUTO_VERIFIED_NATIVE",
            )
            self.assertEqual(
                reference["reference_source"],
                "PYMUPDF_NATIVE_TEXT",
            )
            self.assertIn(
                "3,000 psf",
                reference["annotations"][0]["text"],
            )
            self.assertEqual(
                len(reference["annotations"][0]["polygon_pdf"]),
                4,
            )

    def test_synthetic_cases_cover_engineering_numbers_and_units(self):
        categories = {case["category"] for case in SYNTHETIC_CASES}
        self.assertIn("bearing_pressure", categories)
        self.assertIn("reinforcement", categories)
        self.assertIn("seismic_parameter", categories)
        self.assertEqual(
            {case["split"] for case in SYNTHETIC_CASES},
            {"DEVELOPMENT", "HOLDOUT"},
        )


if __name__ == "__main__":
    unittest.main()
