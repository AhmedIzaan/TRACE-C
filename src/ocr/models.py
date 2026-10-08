"""Engine-neutral, traceable OCR data contracts for TRACE-C."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Optional


Point = tuple[float, float]
Polygon = tuple[Point, ...]


class OCRSource(str, Enum):
    NATIVE_PDF_TEXT = "NATIVE_PDF_TEXT"
    OCR = "OCR"


class OCRPageStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    PARTIAL = "PARTIAL"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class OCRPageContext:
    document_id: str
    document_name: str
    page_number: int
    page_width_points: float
    page_height_points: float
    document_type: str
    sheet: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.document_id.strip():
            raise ValueError("document_id cannot be empty")
        if not self.document_name.strip():
            raise ValueError("document_name cannot be empty")
        if self.page_number <= 0:
            raise ValueError("page_number must be positive")
        if self.page_width_points <= 0 or self.page_height_points <= 0:
            raise ValueError("page dimensions must be positive")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "OCRPageContext":
        return cls(**payload)


@dataclass(frozen=True)
class OCRRegion:
    region_id: str
    region_type: str
    polygon_pdf: Polygon

    def __post_init__(self) -> None:
        _validate_polygon(self.polygon_pdf)
        if not self.region_id.strip() or not self.region_type.strip():
            raise ValueError("OCR region identifiers and types cannot be empty")


@dataclass(frozen=True)
class OCRPageRequest:
    context: OCRPageContext
    reason_codes: tuple[str, ...]
    render_dpi: int = 300
    regions: tuple[OCRRegion, ...] = ()

    def __post_init__(self) -> None:
        if self.render_dpi <= 0:
            raise ValueError("render_dpi must be positive")
        if not self.reason_codes:
            raise ValueError("At least one OCR reason code is required")


@dataclass(frozen=True)
class OCRToken:
    token_id: str
    document_id: str
    document_name: str
    page_number: int
    text: str
    polygon_pdf: Polygon
    confidence: Optional[float]
    engine: str
    engine_version: str
    source: OCRSource
    model_name: Optional[str] = None
    model_version: Optional[str] = None
    detection_confidence: Optional[float] = None
    orientation_degrees: Optional[float] = None
    render_dpi: Optional[int] = None
    region_id: Optional[str] = None
    region_type: Optional[str] = None
    region_polygon_pdf: Optional[Polygon] = None
    tile_id: Optional[str] = None
    line_id: Optional[str] = None
    table_id: Optional[str] = None
    table_row_index: Optional[int] = None
    table_column_index: Optional[int] = None
    table_row_span: Optional[int] = None
    table_column_span: Optional[int] = None
    native_unclipped_polygon_pdf: Optional[Polygon] = None
    reading_warnings: tuple[str, ...] = ()
    stitching_source_token_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.token_id.strip():
            raise ValueError("token_id cannot be empty")
        if not self.document_id.strip() or not self.document_name.strip():
            raise ValueError("OCR token document fields cannot be empty")
        if self.page_number <= 0:
            raise ValueError("page_number must be positive")
        if not self.text.strip():
            raise ValueError("OCR token text cannot be empty")
        _validate_polygon(self.polygon_pdf)
        if any(not isinstance(w, str) or not w for w in self.reading_warnings):
            raise ValueError("Reading warnings must be nonempty strings")
        if len(set(self.stitching_source_token_ids)) != len(self.stitching_source_token_ids):
            raise ValueError("Duplicate stitching source token IDs")
        if self.native_unclipped_polygon_pdf is not None:
            if self.source != OCRSource.NATIVE_PDF_TEXT:
                raise ValueError("Unclipped native geometry is only valid for native PDF text")
            _validate_polygon(self.native_unclipped_polygon_pdf)
        if self.confidence is None:
            if self.source != OCRSource.NATIVE_PDF_TEXT:
                raise ValueError("Only native PDF text may have no OCR confidence")
        else:
            _validate_confidence(self.confidence, "confidence")
        if self.detection_confidence is not None:
            _validate_confidence(self.detection_confidence, "detection_confidence")
        if not self.engine.strip() or not self.engine_version.strip():
            raise ValueError("OCR engine and version cannot be empty")
        if (self.model_name is None) != (self.model_version is None):
            raise ValueError("model_name and model_version must be provided together")
        if self.model_name is not None and (
            not self.model_name.strip() or not self.model_version.strip()
        ):
            raise ValueError("OCR model name and version cannot be empty")
        if self.render_dpi is not None and self.render_dpi <= 0:
            raise ValueError("render_dpi must be positive")
        if self.orientation_degrees is not None and not math.isfinite(self.orientation_degrees):
            raise ValueError("orientation_degrees must be finite")
        if self.tile_id is not None and not self.tile_id.startswith("tile-"):
            raise ValueError("tile_id must use the tile- identifier prefix")
        region_values = (self.region_id, self.region_type, self.region_polygon_pdf)
        if (self.region_id is not None or self.region_polygon_pdf is not None) and not all(
            value is not None for value in region_values
        ):
            raise ValueError(
                "region_id, region_type, and region_polygon_pdf must be provided together"
            )
        if self.region_id is not None:
            if not self.region_id.startswith("region-") or not self.region_type.strip():
                raise ValueError("Invalid OCR region identity")
            _validate_polygon(self.region_polygon_pdf)
        table_values = (
            self.table_id,
            self.table_row_index,
            self.table_column_index,
            self.table_row_span,
            self.table_column_span,
        )
        if any(value is not None for value in table_values) and not all(
            value is not None for value in table_values
        ):
            raise ValueError("Table identity, coordinates, and spans must be provided together")
        if self.table_id is not None:
            if self.region_id is None or self.region_type != "TABLE_OR_SCHEDULE":
                raise ValueError("Structured table tokens require a table region")
            if not self.table_id.startswith("table-"):
                raise ValueError("table_id must use the table- identifier prefix")
            if self.table_row_index < 0 or self.table_column_index < 0:
                raise ValueError("Table row and column indices cannot be negative")
            if self.table_row_span <= 0 or self.table_column_span <= 0:
                raise ValueError("Table row and column spans must be positive")

    @property
    def bbox_pdf(self) -> tuple[float, float, float, float]:
        xs = [point[0] for point in self.polygon_pdf]
        ys = [point[1] for point in self.polygon_pdf]
        return min(xs), min(ys), max(xs), max(ys)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["source"] = self.source.value
        payload["polygon_pdf"] = [list(point) for point in self.polygon_pdf]
        if self.region_polygon_pdf is not None:
            payload["region_polygon_pdf"] = [
                list(point) for point in self.region_polygon_pdf
            ]
        if self.native_unclipped_polygon_pdf is not None:
            payload["native_unclipped_polygon_pdf"] = [list(point) for point in self.native_unclipped_polygon_pdf]
        payload["bbox_pdf"] = list(self.bbox_pdf)
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "OCRToken":
        values = dict(payload)
        values.pop("bbox_pdf", None)
        for name in ('reading_warnings', 'stitching_source_token_ids'):
            values[name] = tuple(values.get(name, ()))
        values["source"] = OCRSource(values["source"])
        values["polygon_pdf"] = tuple(
            tuple(float(coordinate) for coordinate in point)
            for point in values["polygon_pdf"]
        )
        if values.get("region_polygon_pdf") is not None:
            values["region_polygon_pdf"] = tuple(
                tuple(float(coordinate) for coordinate in point)
                for point in values["region_polygon_pdf"]
            )
        if values.get("native_unclipped_polygon_pdf") is not None:
            values["native_unclipped_polygon_pdf"] = tuple(tuple(float(coordinate) for coordinate in point)
                                                           for point in values["native_unclipped_polygon_pdf"])
        return cls(**values)


@dataclass(frozen=True)
class OCRPageResult:
    context: OCRPageContext
    status: OCRPageStatus
    engine: str
    engine_version: str
    model_name: Optional[str] = None
    model_version: Optional[str] = None
    tokens: tuple[OCRToken, ...] = ()
    warnings: tuple[str, ...] = ()
    processing_error: Optional[str] = None
    elapsed_ms: Optional[float] = None

    def __post_init__(self) -> None:
        if not self.engine.strip() or not self.engine_version.strip():
            raise ValueError("OCR engine and version cannot be empty")
        if (self.model_name is None) != (self.model_version is None):
            raise ValueError("model_name and model_version must be provided together")
        if self.elapsed_ms is not None and (not math.isfinite(self.elapsed_ms) or self.elapsed_ms < 0):
            raise ValueError("elapsed_ms must be finite and non-negative")
        if self.status == OCRPageStatus.FAILED and not self.processing_error:
            raise ValueError("FAILED OCR results require processing_error")
        for token in self.tokens:
            if token.document_id != self.context.document_id or token.page_number != self.context.page_number:
                raise ValueError("OCR token provenance does not match its page result")
            if token.engine != self.engine or token.engine_version != self.engine_version:
                raise ValueError("OCR token engine does not match its page result")
            if (token.model_name, token.model_version) != (
                self.model_name,
                self.model_version,
            ):
                raise ValueError("OCR token model does not match its page result")

    def to_dict(self) -> dict[str, Any]:
        return {
            "context": asdict(self.context),
            "status": self.status.value,
            "engine": self.engine,
            "engine_version": self.engine_version,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "tokens": [token.to_dict() for token in self.tokens],
            "warnings": list(self.warnings),
            "processing_error": self.processing_error,
            "elapsed_ms": self.elapsed_ms,
        }


def make_ocr_token_id(
    *,
    document_id: str,
    page_number: int,
    text: str,
    polygon_pdf: Polygon,
    engine: str,
    occurrence: int = 0,
    tile_id: Optional[str] = None,
) -> str:
    """Build a deterministic ID after tile/engine detections have been resolved."""
    _validate_polygon(polygon_pdf)
    if page_number <= 0 or occurrence < 0:
        raise ValueError("page_number must be positive and occurrence cannot be negative")
    normalized_text = re.sub(r"\s+", " ", text).strip()
    if not normalized_text:
        raise ValueError("text cannot be empty")
    stable_polygon = [[round(x, 3), round(y, 3)] for x, y in polygon_pdf]
    identity = {
        "document_id": document_id,
        "page_number": page_number,
        "text": normalized_text,
        "polygon_pdf": stable_polygon,
        "engine": engine,
        "occurrence": occurrence,
    }
    if tile_id is not None:
        if not tile_id.startswith("tile-"):
            raise ValueError("tile_id must use the tile- identifier prefix")
        identity["tile_id"] = tile_id
    canonical = json.dumps(
        identity,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "ocr-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


def _validate_polygon(polygon: Polygon) -> None:
    if len(polygon) < 4:
        raise ValueError("A text polygon requires at least four points")
    for point in polygon:
        if len(point) != 2 or not all(math.isfinite(value) for value in point):
            raise ValueError("Polygon coordinates must be finite x/y pairs")


def _validate_confidence(value: float, name: str) -> None:
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
