import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.paddle_backend import PaddleOCRBackend, PaddleOCRConfig
from src.ocr.render_pages import write_render_manifest
from src.ocr.rendering import render_pdf_page
from src.ocr.run_paddleocr import run_render_manifest, write_outputs


class FakePredictor:
    def predict(self, input):
        return [
            {
                "res": {
                    "dt_polys": [[[10, 10], [100, 10], [100, 40], [10, 40]]],
                    "dt_scores": [0.9],
                    "textline_orientation_angles": [0],
                    "rec_texts": ["3,000 psf"],
                    "rec_scores": [0.95],
                    "rec_polys": [[[10, 10], [100, 10], [100, 40], [10, 40]]],
                }
            }
        ]


def make_record(root: Path):
    pdf = root / "source.pdf"
    document = pymupdf.open()
    page = document.new_page(width=72, height=72)
    page.insert_text((10, 30), "3,000 psf")
    document.save(pdf)
    document.close()
    rendered = render_pdf_page(pdf, 1, root / "renders" / "cache")
    record = rendered.metadata.to_dict()
    record.update(
        {
            "image_path": str(rendered.image_path),
            "metadata_path": str(rendered.metadata_path),
            "document_id": "doc-1",
            "document_type": "GEOTECHNICAL",
        }
    )
    return record


class PaddleOCRRunnerTests(unittest.TestCase):
    def test_unknown_requested_render_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = make_record(root)
            manifest = write_render_manifest([record], root / "input")
            backend = PaddleOCRBackend(
                predictor=FakePredictor(), package_version="3.7.0"
            )
            with self.assertRaisesRegex(ValueError, "Unknown requested render IDs"):
                run_render_manifest(
                    manifest,
                    workspace=root,
                    backend=backend,
                    selected_render_ids={"render-does-not-exist"},
                )

    def test_page_load_failure_does_not_discard_successful_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            good = make_record(root)
            bad = dict(good)
            bad["render_id"] = "render-missing"
            bad["metadata_path"] = str(root / "missing.json")
            manifest = write_render_manifest([good, bad], root / "input")
            backend = PaddleOCRBackend(
                predictor=FakePredictor(), package_version="3.7.0"
            )
            results = run_render_manifest(manifest, workspace=root, backend=backend)
            statuses = [result.status.value for _, result in results]
            self.assertEqual(statuses.count("SUCCEEDED"), 1)
            self.assertEqual(statuses.count("FAILED"), 1)

    def test_recorded_outputs_are_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = make_record(root)
            manifest = write_render_manifest([record], root / "input")
            config = PaddleOCRConfig()
            backend = PaddleOCRBackend(
                config, predictor=FakePredictor(), package_version="3.7.0"
            )
            results = run_render_manifest(manifest, workspace=root, backend=backend)
            first = write_outputs(
                results,
                root / "first",
                render_manifest=manifest,
                config=config,
                engine_version=backend.engine_version,
            )
            second = write_outputs(
                results,
                root / "second",
                render_manifest=manifest,
                config=config,
                engine_version=backend.engine_version,
            )
            for key in first:
                self.assertEqual(first[key].read_bytes(), second[key].read_bytes())
            summary = json.loads(first["summary"].read_text(encoding="utf-8"))
            self.assertEqual(summary["config_id"], config.config_id)
            self.assertEqual(summary["token_count"], 1)
            self.assertEqual(summary["status_counts"], {"SUCCEEDED": 1})


if __name__ == "__main__":
    unittest.main()
