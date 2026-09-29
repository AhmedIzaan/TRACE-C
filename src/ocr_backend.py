"""Optional OCR interface used by the TRACE-C baseline extractor."""
from __future__ import annotations

import shutil
from typing import Protocol

import pymupdf as fitz


class OCRBackend(Protocol):
    method: str

    def extract_textpage(self, page: fitz.Page) -> fitz.TextPage:
        """Return a positioned text page for an image-based PDF page."""


class TesseractOCRBackend:
    method = "ocr_tesseract"

    def __init__(self, language: str = "eng", dpi: int = 300) -> None:
        if shutil.which("tesseract") is None:
            raise RuntimeError(
                "OCR was requested, but the 'tesseract' executable is not installed or not on PATH. "
                "Install Tesseract, then rerun with --ocr."
            )
        if dpi <= 0:
            raise ValueError("OCR DPI must be positive")
        self.language = language
        self.dpi = dpi

    def extract_textpage(self, page: fitz.Page) -> fitz.TextPage:
        return page.get_textpage_ocr(language=self.language, dpi=self.dpi, full=True)
