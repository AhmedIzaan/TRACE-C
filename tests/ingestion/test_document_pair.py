import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ingestion.document_pair import (
    DocumentPairResolutionError,
    create_explicit_pair,
    materialize_pair,
    resolve_classified_pair,
)
from src.ingestion.separate_project_documents import classify_project


def make_pdf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((60, 80), text)
    document.save(path)
    document.close()


class DocumentPairTests(unittest.TestCase):
    def test_explicit_pair_is_hashed_and_materialized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            geo = root / "geo.pdf"
            structural = root / "structural.pdf"
            make_pdf(geo, "Geotechnical report")
            make_pdf(structural, "Structural plans")
            pair = create_explicit_pair(
                geo,
                structural,
                project_id="Example Project",
                workspace=root,
            )
            materialized = materialize_pair(
                pair,
                root / "separated",
                mode="copy",
                workspace=root,
            )
            self.assertEqual(materialized.project_id, "example_project")
            self.assertNotEqual(
                materialized.geotechnical.document_sha256,
                materialized.structural.document_sha256,
            )
            self.assertTrue(
                (root / "separated/confirmed_pair/geotechnical/geo.pdf").is_file()
            )
            manifest = json.loads(
                (root / "separated/document_pair_manifest.json").read_text()
            )
            self.assertEqual(manifest["selection_method"], "DIRECT_INPUT")

    def test_folder_fallback_requires_exactly_one_per_role(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            make_pdf(
                project / "geo-1.pdf",
                "GEOTECHNICAL ENGINEERING REPORT FOUNDATION RECOMMENDATIONS",
            )
            make_pdf(
                project / "geo-2.pdf",
                "GEOTECHNICAL ENGINEERING REPORT SUBSURFACE EXPLORATION",
            )
            make_pdf(
                project / "structural.pdf",
                "GENERAL STRUCTURAL NOTES FOUNDATION PLAN",
            )
            records = classify_project(project, root / "separated")
            with self.assertRaises(DocumentPairResolutionError):
                resolve_classified_pair(records, project, workspace=root)

    def test_folder_fallback_resolves_one_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            make_pdf(
                project / "geotechnical.pdf",
                "GEOTECHNICAL ENGINEERING REPORT FOUNDATION RECOMMENDATIONS",
            )
            make_pdf(
                project / "structural.pdf",
                "GENERAL STRUCTURAL NOTES FOUNDATION PLAN",
            )
            records = classify_project(project, root / "separated")
            pair = resolve_classified_pair(records, project, workspace=root)
            self.assertEqual(pair.selection_method, "FOLDER_CLASSIFICATION")
            self.assertEqual(pair.geotechnical.document_type, "GEOTECHNICAL")
            self.assertEqual(
                pair.structural.document_type,
                "STRUCTURAL_OR_DRAWING_SET",
            )

    def test_same_file_cannot_fill_both_roles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "same.pdf"
            make_pdf(path, "Combined report")
            with self.assertRaises(DocumentPairResolutionError):
                create_explicit_pair(path, path)


if __name__ == "__main__":
    unittest.main()
