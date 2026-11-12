"""T0.4 checks that need no stack, no PDFs and no Gemini calls.

    python validation/test18_versions_cache.py

1. The OCR cache: the same image is read by Tesseract once; a different image is read again.
2. The offline switch: an offline Gemini answers from the cache, counts what it could not answer, and never
   connects (no key needed).
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import gemini, ingest  # noqa: E402

TSV = b"level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n" \
      b"5\t1\t1\t1\t1\t1\t10\t20\t30\t8\t96\tHELLO\n"


def test_ocr_cache():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ingest, "OCR_CACHE", Path(tmp)), \
            mock.patch.object(ingest.subprocess, "run") as run:
        run.return_value.stdout = TSV
        first = ingest._tesseract(b"image-a")
        again = ingest._tesseract(b"image-a")
        assert first == again == [("1", [("HELLO", 96.0, 10, 20, 40, 28)])]
        assert run.call_count == 1, "the second read of the same image must come from the cache"
        ingest._tesseract(b"image-b")
        assert run.call_count == 2
        assert not list(Path(tmp).glob("*.part")), "no half-written files left behind"


def test_offline_gemini():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(gemini, "CACHE", Path(tmp)):
        g = gemini.Gemini(offline=True)
        assert g.ask("not cached", label="x") is None and g.misses == 1
        digest = __import__("hashlib").sha256(g.model.encode() + b"cached").hexdigest()[:24]
        (Path(tmp) / f"{digest}.json").write_text(json.dumps({"answer": "yes"}), encoding="utf-8")
        assert g.ask("cached") == "yes" and g.misses == 1, "a cache hit is not a miss"
        assert g.client is None, "offline never connects"


if __name__ == "__main__":
    test_ocr_cache()
    test_offline_gemini()
    print("ok")
