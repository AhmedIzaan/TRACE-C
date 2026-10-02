import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.pipeline.run_pipeline import run_pipeline


def make_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page()
    for index, line in enumerate(lines):
        page.insert_text((60, 80 + index * 18), line, fontsize=10)
    document.save(path)
    document.close()


class PipelineTests(unittest.TestCase):
    def test_combined_pipeline_writes_all_stage_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            output = root / "output"
            make_pdf(project / "reports/geotechnical_report.pdf", [
                "GEOTECHNICAL ENGINEERING REPORT",
                "FOUNDATION RECOMMENDATIONS",
                "Structural fill shall receive 90% relative compaction.",
                "Allowable bearing pressure is 2,000 psf.",
                "Subsurface conditions and soil borings were evaluated.",
            ])
            make_pdf(project / "drawings/structural_plans.pdf", [
                "GENERAL STRUCTURAL NOTES",
                "FOUNDATION PLAN",
                "Structural fill shall receive 95% relative compaction.",
                "Footing and slab-on-grade construction notes.",
                "Reinforcing steel shall conform to project requirements.",
            ])

            summary = run_pipeline(project, output)

            self.assertEqual(summary["separation"]["selected_documents"], 2)
            self.assertEqual(summary["baseline"]["pages"], 2)
            self.assertGreater(summary["baseline"]["candidates"], 0)
            self.assertTrue((output / "separated_documents/document_manifest.jsonl").is_file())
            self.assertTrue((output / "page_inventory.csv").is_file())
            self.assertTrue((output / "evidence_candidates.jsonl").is_file())
            self.assertTrue((output / "comparisons/comparison_inventory.jsonl").is_file())
            saved_summary = json.loads((output / "pipeline_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_summary["comparisons"]["topics"], 12)
            comparisons = [
                json.loads(line)
                for line in (output / "comparisons/comparison_inventory.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            compaction = next(item for item in comparisons if item["comparison_type"] == "compaction_requirement")
            self.assertEqual(compaction["status"], "VALUE_CANDIDATES_ON_BOTH_SIDES")


if __name__ == "__main__":
    unittest.main()
