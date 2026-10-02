import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ingestion.document_pair import DocumentPairResolutionError
from src.pipeline.run_pipeline import run_pipeline


def make_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page()
    for index, line in enumerate(lines):
        page.insert_text((60, 80 + index * 18), line, fontsize=10)
    document.save(path)
    document.close()


def geo_lines() -> list[str]:
    return [
        "GEOTECHNICAL ENGINEERING REPORT",
        "FOUNDATION RECOMMENDATIONS",
        "Structural fill shall receive 90% relative compaction.",
        "Allowable bearing pressure is 2,000 psf.",
        "Subsurface conditions and soil borings were evaluated.",
    ]


def structural_lines() -> list[str]:
    return [
        "GENERAL STRUCTURAL NOTES",
        "FOUNDATION PLAN",
        "Structural fill shall receive 95% relative compaction.",
        "Footing and slab-on-grade construction notes.",
        "Reinforcing steel shall conform to project requirements.",
    ]


class PipelineTests(unittest.TestCase):
    def assert_pipeline_outputs(self, output: Path, summary: dict) -> None:
        self.assertEqual(summary["separation"]["selected_documents"], 2)
        self.assertEqual(summary["baseline"]["pages"], 2)
        self.assertGreater(summary["baseline"]["candidates"], 0)
        self.assertTrue(
            (output / "separated_documents/document_pair_manifest.json").is_file()
        )
        self.assertTrue(
            (output / "separated_documents/document_manifest.jsonl").is_file()
        )
        self.assertTrue((output / "page_inventory.csv").is_file())
        self.assertTrue((output / "evidence_candidates.jsonl").is_file())
        self.assertTrue(
            (output / "comparisons/comparison_inventory.jsonl").is_file()
        )
        saved_summary = json.loads(
            (output / "pipeline_summary.json").read_text(encoding="utf-8")
        )
        self.assertEqual(saved_summary["comparisons"]["topics"], 12)
        comparisons = [
            json.loads(line)
            for line in (
                output / "comparisons/comparison_inventory.jsonl"
            ).read_text(encoding="utf-8").splitlines()
        ]
        compaction = next(
            item
            for item in comparisons
            if item["comparison_type"] == "compaction_requirement"
        )
        self.assertEqual(
            compaction["status"],
            "VALUE_CANDIDATES_ON_BOTH_SIDES",
        )

    def test_folder_fallback_runs_when_exactly_one_pair_is_found(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            output = root / "output"
            make_pdf(project / "reports/geotechnical_report.pdf", geo_lines())
            make_pdf(project / "drawings/structural_plans.pdf", structural_lines())

            summary = run_pipeline(project, output)

            self.assertEqual(summary["input_mode"], "FOLDER_FALLBACK")
            self.assertEqual(
                summary["pair"]["selection_method"],
                "FOLDER_CLASSIFICATION",
            )
            self.assert_pipeline_outputs(output, summary)

    def test_explicit_pair_is_primary_input_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            geo = root / "incoming/geotechnical.pdf"
            structural = root / "incoming/structural.pdf"
            output = root / "output"
            make_pdf(geo, geo_lines())
            make_pdf(structural, structural_lines())

            summary = run_pipeline(
                None,
                output,
                geotechnical_pdf=geo,
                structural_pdf=structural,
                project_id="direct-project",
            )

            self.assertEqual(summary["input_mode"], "DIRECT_PAIR")
            self.assertEqual(summary["project_id"], "direct_project")
            self.assertEqual(summary["pair"]["selection_method"], "DIRECT_INPUT")
            self.assert_pipeline_outputs(output, summary)

    def test_folder_fallback_refuses_multiple_geotechnical_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            make_pdf(project / "geo-one.pdf", geo_lines())
            make_pdf(project / "geo-two.pdf", geo_lines() + ["Second version"])
            make_pdf(project / "structural.pdf", structural_lines())

            with self.assertRaises(DocumentPairResolutionError):
                run_pipeline(project, root / "output")


if __name__ == "__main__":
    unittest.main()
