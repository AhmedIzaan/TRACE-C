"""Shared input and output contracts for optional region OCR backends."""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import Protocol

from .models import OCRPageContext, OCRSource, OCRToken, Polygon, make_ocr_token_id
from .regions import DocumentRegion, RegionCrop
from .rendering import RenderMetadata, sha256_file


@dataclass(frozen=True)
class SecondaryRegionInput:
    context: OCRPageContext
    region: DocumentRegion
    crop: RegionCrop
    render: RenderMetadata

    def validate(self) -> None:
        region, crop, render, context = self.region, self.crop, self.render, self.context
        if (region.document_id, region.page_number) != (context.document_id, context.page_number):
            raise ValueError("Region and page provenance disagree")
        if crop.region_id != region.region_id or crop.render_id != render.render_id:
            raise ValueError("Crop provenance disagrees with region or render")
        if render.page_number != context.page_number or not all(
            math.isclose(left, right, abs_tol=1e-3)
            for left, right in (
                (render.page_width_points, context.page_width_points),
                (render.page_height_points, context.page_height_points),
            )
        ):
            raise ValueError("Render and page geometry disagree")
        if crop.width <= 0 or crop.height <= 0 or crop.x < 0 or crop.y < 0:
            raise ValueError("Invalid crop dimensions or offset")
        if crop.x + crop.width > render.pixel_width or crop.y + crop.height > render.pixel_height:
            raise ValueError("Crop exceeds render dimensions")
        if not crop.image_path.is_file() or sha256_file(crop.image_path) != crop.image_sha256:
            raise ValueError("Crop is missing or its hash disagrees")
        with crop.image_path.open("rb") as image:
            header = image.read(24)
        if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise ValueError("Secondary OCR requires a PNG crop")
        if struct.unpack(">II", header[16:24]) != (crop.width, crop.height):
            raise ValueError("PNG dimensions disagree with crop metadata")

    def page_polygon(self, local_polygon: Polygon) -> Polygon:
        for x, y in local_polygon:
            if not math.isfinite(x) or not math.isfinite(y) or not (
                0 <= x <= self.crop.width and 0 <= y <= self.crop.height
            ):
                raise ValueError("Secondary OCR geometry exceeds the crop")
        return self.render.transform.pixel_to_pdf_polygon(
            (x + self.crop.x, y + self.crop.y) for x, y in local_polygon
        )

    def token(
        self, *, text: str, local_polygon: Polygon, confidence: float,
        engine: str, engine_version: str, model_name: str, model_version: str,
        occurrence: int, detection_confidence: float | None = None,
        orientation_degrees: float | None = None, line_id: str | None = None,
    ) -> OCRToken:
        polygon = self.page_polygon(local_polygon)
        # Crop identity separates overlapping requests without reusing a hypothesis ID.
        token_id = make_ocr_token_id(
            document_id=self.context.document_id, page_number=self.context.page_number,
            text=text, polygon_pdf=polygon, engine=engine + ":" + self.crop.crop_id,
            occurrence=occurrence,
        )
        return OCRToken(
            token_id=token_id, document_id=self.context.document_id,
            document_name=self.context.document_name, page_number=self.context.page_number,
            text=text, polygon_pdf=polygon, confidence=confidence,
            detection_confidence=detection_confidence, engine=engine,
            engine_version=engine_version, source=OCRSource.OCR,
            model_name=model_name, model_version=model_version, render_dpi=self.render.dpi,
            orientation_degrees=orientation_degrees, line_id=line_id,
            region_id=self.region.region_id, region_type=self.region.region_type.value,
            region_polygon_pdf=self.region.polygon_pdf,
        )


@dataclass(frozen=True)
class SecondaryRegionResult:
    tokens: tuple[OCRToken, ...]
    warnings: tuple[str, ...] = ()
    retry_attempts: tuple[dict, ...] = ()


class SecondaryOCRBackend(Protocol):
    method: str
    engine_version: str
    runtime_versions: dict[str, str]

    def process_region(self, request: SecondaryRegionInput) -> SecondaryRegionResult: ...

    def provenance(self) -> dict: ...
