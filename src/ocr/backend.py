"""Optional OCR interface used by the TRACE-C baseline extractor."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Protocol

import pymupdf as fitz


class OCRBackend(Protocol):
    method: str

    def extract_textpage(self, page: fitz.Page) -> fitz.TextPage:
        """Return a positioned text page for an image-based PDF page."""


class TesseractOCRBackend:
    method = "ocr_tesseract"

    def __init__(self, language: str = "eng", dpi: int = 300, tessdata: Path | str | None = None) -> None:
        if dpi <= 0:
            raise ValueError("OCR DPI must be positive")
        self.language = language
        self.dpi = dpi
        self.tessdata = self._find_tessdata(tessdata)

    def _find_tessdata(self, configured: Path | str | None) -> str:
        candidates = []
        if configured:
            candidates.append(Path(configured))
        environment_path = os.environ.get("TESSDATA_PREFIX")
        if environment_path:
            candidates.append(Path(environment_path))
        candidates.extend([
            Path(sys.prefix) / "share" / "tessdata",
            Path("/usr/share/tesseract-ocr/5/tessdata"),
            Path("/usr/share/tesseract-ocr/4.00/tessdata"),
        ])
        languages = [item for item in self.language.split("+") if item]
        for candidate in candidates:
            if candidate.is_dir() and all((candidate / f"{language}.traineddata").is_file() for language in languages):
                return str(candidate.resolve())
        try:
            discovered = Path(fitz.get_tessdata())
            if discovered.is_dir() and all((discovered / f"{language}.traineddata").is_file() for language in languages):
                return str(discovered.resolve())
        except RuntimeError:
            pass
        expected = ", ".join(f"{language}.traineddata" for language in languages)
        raise RuntimeError(
            f"OCR was requested, but no tessdata directory containing {expected} was found. "
            "Install Tesseract language data or pass --tessdata /path/to/tessdata."
        )

    def extract_textpage(self, page: fitz.Page) -> fitz.TextPage:
        return page.get_textpage_ocr(
            language=self.language,
            dpi=self.dpi,
            full=True,
            tessdata=self.tessdata,
        )
