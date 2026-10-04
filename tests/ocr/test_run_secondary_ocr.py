import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from src.ocr.disagreement import ComparisonConfig
from src.ocr.models import OCRSource, OCRToken
from src.ocr.regions import RegionConfig, analyze_regions
from src.ocr.run_region_processing import analyze_page_records, write_outputs as write_regions
from src.ocr.run_secondary_ocr import run_secondary_regions, write_outputs
from src.ocr.secondary_backend import SecondaryRegionResult
from tests.ocr.test_run_region_processing import make_input


def prepare(root, text="24 inches", status="SUCCEEDED"):
    pages_path, manifest, record = make_input(root, text)
    record["status"] = status
    pages = analyze_page_records([record], RegionConfig())
    directory = root / "regions"
    write_regions(pages, directory, input_pages=pages_path, region_config=RegionConfig())
    return directory, manifest, pages


class FakeBackend:
    method = "ocr_doctr"
    engine_version = "test-double"
    runtime_versions = {}

    def __init__(self, text="24 inches", fail=False):
        self.text, self.fail, self.calls = text, fail, 0

    def process_region(self, request):
        self.calls += 1
        if self.fail:
            raise RuntimeError("controlled engine failure")
        polygon = request.region.polygon_pdf
        token = OCRToken("secondary-" + request.region.region_id, request.context.document_id,
                         request.context.document_name, request.context.page_number, self.text,
                         polygon, .99, self.method, "test-double", OCRSource.OCR,
                         region_id=request.region.region_id, region_type=request.region.region_type.value,
                         region_polygon_pdf=polygon)
        return SecondaryRegionResult((token,))

    def provenance(self):
        return {"engine": self.method, "engine_version": self.engine_version}


class SecondaryRunnerTests(unittest.TestCase):
    def run_regions(self, root, directory, manifest, factory, **kwargs):
        return run_secondary_regions(directory, manifest, workspace=root, crop_cache=root / "crops",
                                     backend_factory=factory, config=ComparisonConfig(), **kwargs)

    def test_unselected_region_does_not_initialize_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root, "GENERAL NOTES")
            def factory():
                self.fail("Backend must remain lazy for ordinary high-confidence prose")
            result = self.run_regions(root, regions, manifest, factory)
            self.assertEqual(result["regions"][0]["status"], "SKIPPED")
            self.assertEqual(result["decisions"][0]["agreement"], "UNCHECKED")
            self.assertEqual(result["backends"], [])

    def test_number_conflict_is_reviewed_in_machine_readable_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root, "24 inches")
            result = self.run_regions(root, regions, manifest, lambda: FakeBackend("28 inches"))
            self.assertEqual(result["comparisons"][0]["reason_code"], "CRITICAL_READING_CONFLICT")
            self.assertEqual(result["pages"][0]["status"], "REVIEW_REQUIRED")
            self.assertFalse(result["decisions"][0]["chosen"])

    def test_failed_backend_abstains_and_preserves_primary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            result = self.run_regions(root, regions, manifest, lambda: FakeBackend(fail=True))
            self.assertEqual(result["decisions"][0]["review_action"], "ABSTAIN")
            self.assertEqual(result["tokens"], [])
            self.assertEqual(result["pages"][0]["status"], "PARTIAL")

    def test_fallback_only_runs_after_engine_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            fallback = FakeBackend()
            fallback.method = "ocr_tesseract"
            result = self.run_regions(root, regions, manifest, lambda: FakeBackend(fail=True),
                                      fallback_factory=lambda: fallback)
            self.assertEqual(fallback.calls, 1)
            self.assertEqual(len(result["regions"][0]["attempts"]), 2)
            self.assertEqual(result["comparisons"][0]["agreement"], "AGREEMENT")

    def test_fallback_cannot_override_an_engine_disagreement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            result = self.run_regions(
                root, regions, manifest, lambda: FakeBackend("28 inches"),
                fallback_factory=lambda: self.fail("Disagreement must not trigger a deciding vote"),
            )
            self.assertEqual(result["comparisons"][0]["agreement"], "DISAGREEMENT")
            self.assertEqual(len(result["regions"][0]["attempts"]), 1)

    def test_one_failed_region_does_not_discard_a_completed_region(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, pages = prepare(root)
            original = pages[0].analysis.tokens[0]
            additional = replace(
                original, token_id="primary-second", text="30 inches",
                polygon_pdf=((20, 75), (90, 75), (90, 91), (20, 91)),
                region_id=None, region_type=None, region_polygon_pdf=None,
            )
            analysis = analyze_regions(pages[0].context, (original, additional))
            page = replace(pages[0], analysis=analysis)
            write_regions([page], regions, input_pages=root / "pages.jsonl", region_config=RegionConfig())
            class PartlyFailingBackend(FakeBackend):
                def process_region(self, request):
                    if request.region.polygon_pdf[0][1] > 50:
                        raise RuntimeError("controlled single-region failure")
                    return super().process_region(request)
            result = self.run_regions(root, regions, manifest, PartlyFailingBackend)
            self.assertEqual(sorted(record["status"] for record in result["regions"]), ["FAILED", "SUCCEEDED"])
            self.assertEqual(len(result["tokens"]), 1)
            self.assertEqual(result["pages"][0]["status"], "PARTIAL")
            self.assertEqual({item["review_action"] for item in result["decisions"]}, {"ABSTAIN", "KEEP_PRIMARY"})

    def test_upstream_review_status_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root, status="REVIEW_REQUIRED")
            result = self.run_regions(root, regions, manifest, lambda: FakeBackend(fail=True))
            self.assertEqual(result["pages"][0]["upstream_status"], "REVIEW_REQUIRED")
            self.assertEqual(result["pages"][0]["status"], "REVIEW_REQUIRED")

    def test_holdout_is_skipped_before_any_crop_or_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            record = json.loads(manifest.read_text().strip())
            record["split"] = "HOLDOUT"
            manifest.write_text(json.dumps(record) + "\n")
            def factory():
                self.fail("Holdout must remain protected")
            result = self.run_regions(root, regions, manifest, factory)
            self.assertEqual(result["regions"][0]["skip_reason"], "HOLDOUT_PROTECTED")
            self.assertFalse((root / "crops").exists())

    def test_render_identity_mismatch_is_failed_before_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            record = json.loads(manifest.read_text().strip())
            record["document_id"] = "wrong-document"
            manifest.write_text(json.dumps(record) + "\n")
            result = self.run_regions(root, regions, manifest, lambda: self.fail("Wrong source must not reach OCR"))
            self.assertEqual(result["regions"][0]["status"], "FAILED")
            self.assertEqual(result["comparisons"][0]["review_action"], "ABSTAIN")

    def test_outputs_are_deterministic_and_input_artifacts_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            before = {path.name: path.read_bytes() for path in regions.iterdir()}
            result = self.run_regions(root, regions, manifest, lambda: FakeBackend())
            for name in ("first", "second"):
                write_outputs(result, root / name, directory=regions, render_manifest=manifest,
                              config=ComparisonConfig(), settings={})
            for path in (root / "first").iterdir():
                self.assertEqual(path.read_bytes(), (root / "second" / path.name).read_bytes())
            self.assertEqual(before, {path.name: path.read_bytes() for path in regions.iterdir()})

    def test_pixel_limit_abstains_before_crop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regions, manifest, _ = prepare(root)
            result = self.run_regions(root, regions, manifest, lambda: self.fail("Oversized crop must not load model"), max_crop_pixels=10)
            self.assertEqual(result["regions"][0]["status"], "FAILED")
            self.assertFalse((root / "crops").exists())


if __name__ == "__main__":
    unittest.main()
