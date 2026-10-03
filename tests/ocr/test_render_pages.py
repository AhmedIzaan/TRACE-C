import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from src.ocr.render_pages import render_benchmark, write_render_manifest
from src.ocr.rendering import RenderConfig


def make_pdf(path: Path, text: str) -> str:
    document = pymupdf.open()
    page = document.new_page(width=144, height=72)
    page.insert_text((10, 30), text, fontsize=8)
    document.save(path)
    document.close()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entry(path: Path, digest: str, *, page_id: str, split: str) -> dict:
    return {
        "benchmark_page_id": page_id,
        "project_id": "development" if split == "DEVELOPMENT" else "holdout",
        "source_pdf": path.name,
        "document_id": f"doc-{page_id}",
        "document_sha256": digest,
        "document_type": "STRUCTURAL_OR_DRAWING_SET",
        "page_number": 1,
        "page_rotation_degrees": 0,
        "page_width_points": 144,
        "page_height_points": 72,
        "benchmark_role": "OCR_REQUIRED",
        "split": split,
    }


class BenchmarkRenderingTests(unittest.TestCase):
    def test_empty_requested_split_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "source.pdf"
            digest = make_pdf(pdf, "Source")
            manifest = root / "benchmark.jsonl"
            manifest.write_text(
                json.dumps(
                    entry(pdf, digest, page_id="dev", split="DEVELOPMENT")
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "no HOLDOUT pages"):
                render_benchmark(
                    manifest,
                    root / "renders",
                    workspace=root,
                    split="HOLDOUT",
                    config=RenderConfig(),
                )

    def test_default_development_selection_does_not_render_holdout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dev_pdf = root / "dev.pdf"
            holdout_pdf = root / "holdout.pdf"
            dev_hash = make_pdf(dev_pdf, "Development")
            holdout_hash = make_pdf(holdout_pdf, "Holdout")
            manifest = root / "benchmark.jsonl"
            records = [
                entry(dev_pdf, dev_hash, page_id="dev-page", split="DEVELOPMENT"),
                entry(holdout_pdf, holdout_hash, page_id="hold-page", split="HOLDOUT"),
            ]
            manifest.write_text(
                "".join(json.dumps(record) + "\n" for record in records),
                encoding="utf-8",
            )
            rendered = render_benchmark(
                manifest,
                root / "renders",
                workspace=root,
                split="DEVELOPMENT",
                config=RenderConfig(),
            )
            self.assertEqual([item["benchmark_page_id"] for item in rendered], ["dev-page"])
            output_manifest = write_render_manifest(rendered, root / "renders")
            output = json.loads(output_manifest.read_text(encoding="utf-8"))
            self.assertEqual(output["split"], "DEVELOPMENT")
            self.assertTrue(Path(output["image_path"]).is_file())

    def test_benchmark_hash_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "source.pdf"
            make_pdf(pdf, "Source")
            manifest = root / "benchmark.jsonl"
            manifest.write_text(
                json.dumps(
                    entry(pdf, "0" * 64, page_id="bad", split="DEVELOPMENT")
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                render_benchmark(
                    manifest,
                    root / "renders",
                    workspace=root,
                    split="DEVELOPMENT",
                    config=RenderConfig(),
                )
            self.assertFalse((root / "renders" / "cache").exists())


if __name__ == "__main__":
    unittest.main()
