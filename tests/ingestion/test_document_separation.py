import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ingestion.separate_project_documents import classify_project


def make_pdf(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page()
    if text:
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 750), text, fontsize=10)
    document.save(path)
    document.close()


class DocumentSeparationTests(unittest.TestCase):
    def test_classifies_preserves_paths_and_leaves_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            output = root / "separated"
            make_pdf(project / "reports" / "Geotechnical Report.pdf", "Geotechnical engineering report. Subsurface conditions.")
            make_pdf(project / "drawings" / "Structural Plans.PDF", "General structural notes. Foundation plan.")
            make_pdf(
                project / "contracts" / "proposal.pdf",
                "Invitation to bid and general conditions. "
                "The contractor shall submit insurance, schedules, bonds, and product data before work begins.",
            )
            make_pdf(project / "scans" / "unknown.pdf")

            records = classify_project(project, output)
            categories = {record.relative_path: record.separation_category for record in records}

            self.assertEqual(categories["reports/Geotechnical Report.pdf"], "GEOTECHNICAL")
            self.assertEqual(categories["drawings/Structural Plans.PDF"], "STRUCTURAL_OR_DRAWING_SET")
            self.assertEqual(categories["contracts/proposal.pdf"], "OTHER")
            self.assertEqual(categories["scans/unknown.pdf"], "REVIEW_REQUIRED")
            self.assertTrue((output / "selected/geotechnical/reports/Geotechnical Report.pdf").is_file())
            self.assertTrue((output / "selected/structural/drawings/Structural Plans.PDF").is_file())
            self.assertTrue((project / "reports/Geotechnical Report.pdf").is_file())
            self.assertTrue((output / "document_manifest.csv").is_file())
            summary = json.loads((output / "separation_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["selected_documents"], 2)
            self.assertEqual(summary["review_required"], 1)

    def test_manual_override_can_select_an_other_document(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            output = root / "separated"
            make_pdf(project / "unhelpful-name.pdf", "Project information")
            records = classify_project(
                project,
                output,
                overrides={"unhelpful-name.pdf": "GEOTECHNICAL"},
            )
            self.assertEqual(records[0].separation_category, "GEOTECHNICAL")
            self.assertEqual(records[0].confidence, "MANUAL")
            self.assertTrue((output / "selected/geotechnical/unhelpful-name.pdf").is_file())

    def test_nonempty_output_requires_explicit_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            output = root / "separated"
            make_pdf(project / "geotechnical.pdf", "Geotechnical engineering report")
            output.mkdir()
            (output / "keep.txt").write_text("user content", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                classify_project(project, output)
            self.assertEqual((output / "keep.txt").read_text(encoding="utf-8"), "user content")

    def test_exact_duplicate_is_preserved_but_not_selected_twice(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            output = root / "separated"
            first = project / "a/geotechnical_report.pdf"
            second = project / "b/geotechnical_report_copy.pdf"
            make_pdf(first, "Geotechnical engineering report. Subsurface conditions.")
            second.parent.mkdir(parents=True)
            second.write_bytes(first.read_bytes())

            records = classify_project(project, output)
            selected = [r for r in records if r.separation_category == "GEOTECHNICAL"]
            duplicates = [r for r in records if r.separation_category == "DUPLICATE"]

            self.assertEqual(len(selected), 1)
            self.assertEqual(len(duplicates), 1)
            self.assertEqual(duplicates[0].duplicate_of, selected[0].relative_path)
            self.assertTrue(
                (output / "excluded/duplicates/b/geotechnical_report_copy.pdf").is_file()
            )


if __name__ == "__main__":
    unittest.main()
