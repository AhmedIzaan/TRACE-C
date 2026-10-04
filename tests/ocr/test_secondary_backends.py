import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from src.ocr.doctr_backend import DocTRBackend
from src.ocr.models import OCRPageContext
from src.ocr.regions import analyze_regions, crop_region
from src.ocr.secondary_backend import SecondaryRegionInput
from src.ocr.tesseract_backend import TesseractRegionBackend
from tests.ocr.test_run_region_processing import make_input


def make_request(root):
    _, manifest, record = make_input(root, "FOOTING SCHEDULE")
    context = OCRPageContext.from_dict(record["context"])
    from src.ocr.models import OCRToken
    from src.ocr.run_paddleocr import load_render
    import json
    render_record = json.loads(manifest.read_text().splitlines()[0])
    image, metadata = load_render(render_record, root)
    region = analyze_regions(context, (OCRToken.from_dict(record["tokens"][0]),)).regions[0]
    crop = crop_region(image, metadata, region, root / "crops")
    return SecondaryRegionInput(context, region, crop, metadata)


class FakeDocTR:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def predict(self, path):
        self.calls += 1
        return self.payload


def doctr_payload(request, geometry=None):
    return {"pages": [{"dimensions": [request.crop.height, request.crop.width], "blocks": [{"lines": [{"words": [
        {"value": "24", "confidence": 0.98, "objectness_score": 0.93,
         "crop_orientation": {"value": 0}, "geometry": geometry or [[0.1, 0.1], [0.7, 0.8]]}
    ]}]}]}]}


class SecondaryBackendTests(unittest.TestCase):
    def test_doctr_crop_offset_geometry_and_real_confidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = make_request(root)
            backend = DocTRBackend(model_cache=root / "models", predictor=FakeDocTR(doctr_payload(request)))
            result = backend.process_region(request)
            value = result.tokens[0]
            expected = request.render.transform.pixel_to_pdf_point((request.crop.x + request.crop.width * .1,
                                                                    request.crop.y + request.crop.height * .1))
            self.assertEqual(value.polygon_pdf[0], expected)
            self.assertEqual(value.confidence, .98)
            self.assertEqual(value.detection_confidence, .93)
            self.assertEqual(value.region_polygon_pdf, request.region.polygon_pdf)
            self.assertEqual(result.warnings, ())

    def test_doctr_rotated_geometry_remains_quadrilateral(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = make_request(root)
            geometry = [[.1, .2], [.7, .1], [.8, .7], [.2, .8]]
            backend = DocTRBackend(model_cache=root / "models", predictor=FakeDocTR(doctr_payload(request, geometry)))
            result = backend.process_region(request)
            self.assertEqual(len(result.tokens[0].polygon_pdf), 4)
            self.assertNotEqual(result.tokens[0].polygon_pdf[0][1], result.tokens[0].polygon_pdf[1][1])

    def test_missing_recognition_confidence_abstains_without_fabrication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = make_request(root)
            payload = doctr_payload(request)
            payload["pages"][0]["blocks"][0]["lines"][0]["words"][0].pop("confidence")
            result = DocTRBackend(model_cache=root / "models", predictor=FakeDocTR(payload)).process_region(request)
            self.assertEqual(result.tokens, ())
            self.assertIn("NO_SECONDARY_TEXT", result.warnings)

    def test_null_text_cannot_become_invented_literal_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = make_request(root)
            payload = doctr_payload(request)
            payload["pages"][0]["blocks"][0]["lines"][0]["words"][0]["value"] = None
            result = DocTRBackend(model_cache=root / "models", predictor=FakeDocTR(payload)).process_region(request)
            self.assertEqual(result.tokens, ())
            self.assertIn("NO_SECONDARY_TEXT", result.warnings)

    def test_corrupt_crop_is_rejected_before_predictor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = make_request(root)
            fake = FakeDocTR(doctr_payload(request))
            backend = DocTRBackend(model_cache=root / "models", predictor=fake)
            bad = replace(request, crop=replace(request.crop, image_sha256="0" * 64))
            with self.assertRaisesRegex(ValueError, "hash"):
                backend.process_region(bad)
            self.assertEqual(fake.calls, 0)

    def test_tesseract_tsv_preserves_score_without_detection_score(self):
        with tempfile.TemporaryDirectory() as directory:
            request = make_request(Path(directory))
            tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t5\t5\t20\t10\t96.25\t24\n"
            commands = []
            def fake(command, **kwargs):
                commands.append((command, kwargs))
                return subprocess.CompletedProcess(command, 0, tsv, "")
            result = TesseractRegionBackend(runner=fake).process_region(request)
            self.assertEqual(result.tokens[0].confidence, .9625)
            self.assertIsNone(result.tokens[0].detection_confidence)
            self.assertEqual(commands[0][0][-1], "tsv")
            self.assertEqual(commands[0][1]["timeout"], 120)


if __name__ == "__main__":
    unittest.main()
