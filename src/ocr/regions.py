"""Engineering-aware region detection and routing for OCR page tokens."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, Iterable

import pymupdf as fitz

from .models import OCRPageContext, OCRToken, Polygon
from .rendering import RenderMetadata, sha256_file


class RegionType(str, Enum):
    GENERAL_NOTES = "GENERAL_NOTES"
    TABLE_OR_SCHEDULE = "TABLE_OR_SCHEDULE"
    TITLE_OR_REVISION_BLOCK = "TITLE_OR_REVISION_BLOCK"
    PLAN_DETAIL_SECTION = "PLAN_DETAIL_SECTION"
    OTHER_TEXT = "OTHER_TEXT"


class RegionRoute(str, Enum):
    PADDLEOCR_TEXT = "PADDLEOCR_TEXT"
    PP_STRUCTURE_TABLE = "PP_STRUCTURE_TABLE"
    TILED_DRAWING_TEXT = "TILED_DRAWING_TEXT"


class RegionSource(str, Enum):
    TRACE_C_HEURISTIC = "TRACE_C_HEURISTIC"
    PP_STRUCTURE_LAYOUT = "PP_STRUCTURE_LAYOUT"
    TRACE_C_RULED_GRID = "TRACE_C_RULED_GRID"


@dataclass(frozen=True)
class RegionConfig:
    horizontal_gap_fraction: float = 0.02
    vertical_gap_fraction: float = 0.015
    padding_points: float = 4.0
    title_right_fraction: float = 0.64
    title_bottom_fraction: float = 0.62
    max_region_width_points: float = 720.0
    max_region_height_points: float = 180.0

    def __post_init__(self) -> None:
        for name in (
            "horizontal_gap_fraction",
            "vertical_gap_fraction",
            "title_right_fraction",
            "title_bottom_fraction",
        ):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if not math.isfinite(self.padding_points) or self.padding_points < 0:
            raise ValueError("padding_points must be finite and non-negative")
        if any(not math.isfinite(v) or v <= 0 for v in
               (self.max_region_width_points, self.max_region_height_points)):
            raise ValueError('Region size bounds must be finite and positive')

    @property
    def config_id(self) -> str:
        canonical = json.dumps(
            asdict(self), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return "region-config-" + hashlib.sha256(canonical).hexdigest()[:20]


@dataclass(frozen=True)
class LayoutDetection:
    label: str
    polygon_pdf: Polygon
    confidence: float | None = None
    source: RegionSource = RegionSource.PP_STRUCTURE_LAYOUT

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("Layout label cannot be empty")
        _validate_polygon(self.polygon_pdf)
        if self.confidence is not None and (
            not math.isfinite(self.confidence) or not 0 <= self.confidence <= 1
        ):
            raise ValueError("Layout confidence must be between 0 and 1")


@dataclass(frozen=True)
class DocumentRegion:
    region_id: str
    document_id: str
    page_number: int
    region_type: RegionType
    route: RegionRoute
    polygon_pdf: Polygon
    source: RegionSource
    confidence: float | None
    source_label: str | None
    token_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.region_id.startswith("region-"):
            raise ValueError("Invalid region identifier")
        if not self.document_id.strip() or self.page_number <= 0:
            raise ValueError("Region document provenance is required")
        _validate_polygon(self.polygon_pdf)
        if self.confidence is not None and (
            not math.isfinite(self.confidence) or not 0 <= self.confidence <= 1
        ):
            raise ValueError("Region confidence must be between 0 and 1")
        if len(set(self.token_ids)) != len(self.token_ids):
            raise ValueError("Region token IDs must be unique")

    def to_dict(self) -> dict[str, Any]:
        return {
            "region_id": self.region_id,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "region_type": self.region_type.value,
            "route": self.route.value,
            "polygon_pdf": [list(point) for point in self.polygon_pdf],
            "source": self.source.value,
            "confidence": self.confidence,
            "source_label": self.source_label,
            "token_ids": list(self.token_ids),
        }


@dataclass(frozen=True)
class TableCell:
    cell_id: str
    table_id: str
    region_id: str
    document_id: str
    page_number: int
    row_index: int
    column_index: int
    row_span: int
    column_span: int
    text: str
    polygon_pdf: Polygon
    token_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.cell_id.startswith("cell-") or not self.table_id.startswith("table-"):
            raise ValueError("Invalid table or cell identifier")
        if not self.region_id.startswith("region-"):
            raise ValueError("Invalid cell region identifier")
        if not self.document_id.strip() or self.page_number <= 0:
            raise ValueError("Cell page provenance is required")
        if self.row_index < 0 or self.column_index < 0:
            raise ValueError("Cell row and column cannot be negative")
        if self.row_span <= 0 or self.column_span <= 0:
            raise ValueError("Cell spans must be positive")
        _validate_polygon(self.polygon_pdf)
        if len(set(self.token_ids)) != len(self.token_ids):
            raise ValueError("Cell token IDs must be unique")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["polygon_pdf"] = [list(point) for point in self.polygon_pdf]
        payload["token_ids"] = list(self.token_ids)
        return payload


@dataclass(frozen=True)
class RegionAnalysis:
    regions: tuple[DocumentRegion, ...]
    tokens: tuple[OCRToken, ...]
    table_cells: tuple[TableCell, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class RegionCrop:
    crop_id: str
    region_id: str
    render_id: str
    image_path: Path
    image_sha256: str
    x: int
    y: int
    width: int
    height: int
    cache_hit: bool


_NOTES = re.compile(
    r"\b(general|structural|foundation|fire\s+department|fire\s+dept|design)\s+notes?\b|\bdesign\s+criteria\b",
    re.IGNORECASE,
)
_TABLE = re.compile(
    r"\b(schedule|table|matrix|legend|member\s+size|reinforcing\s+schedule)\b",
    re.IGNORECASE,
)
_DRAWING = re.compile(
    r"\b(plan|detail|section|elevation|diagram|typical|enlarged)\b",
    re.IGNORECASE,
)
_TITLE_FIELDS = re.compile(
    r"\b(sheet|drawing|revision|rev\.?|issue\s+date|scale|drawn\s+by|checked\s+by|job\s+number|project\s+number)\b",
    re.IGNORECASE,
)


def _validate_polygon(polygon: Polygon) -> None:
    if len(polygon) < 4:
        raise ValueError("Region polygons require at least four points")
    for point in polygon:
        if len(point) != 2 or not all(math.isfinite(value) for value in point):
            raise ValueError("Region polygon coordinates must be finite")


def _bbox(polygon: Polygon) -> tuple[float, float, float, float]:
    xs = [point[0] for point in polygon]
    ys = [point[1] for point in polygon]
    return min(xs), min(ys), max(xs), max(ys)


def _rectangle(box: tuple[float, float, float, float]) -> Polygon:
    x1, y1, x2, y2 = box
    return ((x1, y1), (x2, y1), (x2, y2), (x1, y2))


def _contains(box: tuple[float, float, float, float], token: OCRToken) -> bool:
    x1, y1, x2, y2 = token.bbox_pdf
    center = ((x1 + x2) / 2, (y1 + y2) / 2)
    return box[0] <= center[0] <= box[2] and box[1] <= center[1] <= box[3]


def _route(region_type: RegionType) -> RegionRoute:
    if region_type == RegionType.TABLE_OR_SCHEDULE:
        return RegionRoute.PP_STRUCTURE_TABLE
    if region_type == RegionType.PLAN_DETAIL_SECTION:
        return RegionRoute.TILED_DRAWING_TEXT
    return RegionRoute.PADDLEOCR_TEXT


def _classify(
    text: str,
    box: tuple[float, float, float, float],
    context: OCRPageContext,
    source_label: str | None = None,
    config: RegionConfig | None = None,
) -> RegionType:
    config = config or RegionConfig()
    label = (source_label or "").casefold()
    document_type = context.document_type.casefold()
    is_structural = "structural" in document_type or "drawing" in document_type
    # Referring to an ACI table inside prose is not a table detection.
    if label in {"table", "table_title"} or (is_structural and re.match(
            r'^\s*(?:\w+\s+){0,3}(?:schedule|matrix|legend)\b', text, re.I)
            and len(text.split()) <= 18):
        return RegionType.TABLE_OR_SCHEDULE
    title_position = (
        (box[0] + box[2]) / 2 >= context.page_width_points * config.title_right_fraction
        and (box[1] + box[3]) / 2 >= context.page_height_points * config.title_bottom_fraction
    )
    if title_position and len(_TITLE_FIELDS.findall(text)) >= 2:
        return RegionType.TITLE_OR_REVISION_BLOCK
    if _NOTES.search(text):
        return RegionType.GENERAL_NOTES
    if is_structural and _DRAWING.search(text):
        return RegionType.PLAN_DETAIL_SECTION
    if label in {"doc_title", "header", "footer", "number"} and title_position:
        return RegionType.TITLE_OR_REVISION_BLOCK
    if label in {"text", "content", "paragraph_title", "aside_text"}:
        return RegionType.OTHER_TEXT
    if is_structural:
        return RegionType.PLAN_DETAIL_SECTION
    return RegionType.OTHER_TEXT


def _region_id(
    context: OCRPageContext,
    region_type: RegionType,
    polygon: Polygon,
    source: RegionSource,
    source_label: str | None,
) -> str:
    payload = {
        "document_id": context.document_id,
        "page_number": context.page_number,
        "region_type": region_type.value,
        "polygon_pdf": [[round(x, 3), round(y, 3)] for x, y in polygon],
        "source": source.value,
        "source_label": source_label,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return "region-" + hashlib.sha256(canonical).hexdigest()[:20]


def _expanded_intersects(
    left: OCRToken,
    right: OCRToken,
    horizontal_gap: float,
    vertical_gap: float,
) -> bool:
    lx1, ly1, lx2, ly2 = left.bbox_pdf
    rx1, ry1, rx2, ry2 = right.bbox_pdf
    return not (
        lx2 + horizontal_gap < rx1
        or rx2 + horizontal_gap < lx1
        or ly2 + vertical_gap < ry1
        or ry2 + vertical_gap < ly1
    )


def _token_clusters(
    tokens: tuple[OCRToken, ...], context: OCRPageContext, config: RegionConfig
) -> tuple[tuple[OCRToken, ...], ...]:
    # No transitive connected-components chain across columns/headings. Each
    # addition must remain aligned with the paragraph anchor and within a bound.
    groups = []
    for token in sorted(tokens, key=lambda t: (t.bbox_pdf[1], t.bbox_pdf[0], t.token_id)):
        box = token.bbox_pdf
        placed = False
        for group in reversed(groups):
            anchor, last = group[0].bbox_pdf, group[-1].bbox_pdf
            height = min(box[3] - box[1], last[3] - last[1])
            width = min(box[2] - box[0], anchor[2] - anchor[0])
            aligned = abs(box[0] - anchor[0]) <= min(18, .15 * width)
            vertical_gap = box[1] - last[3]
            bounds = (min(t.bbox_pdf[0] for t in group), min(t.bbox_pdf[1] for t in group),
                      max(t.bbox_pdf[2] for t in group), max(t.bbox_pdf[3] for t in group))
            bounded = (max(bounds[2], box[2]) - min(bounds[0], box[0]) <= config.max_region_width_points
                       and max(bounds[3], box[3]) - min(bounds[1], box[1]) <= config.max_region_height_points)
            if aligned and 0 <= vertical_gap <= min(10, height * .8) and bounded:
                group.append(token)
                placed = True
                break
        if not placed:
            groups.append([token])
    return tuple(tuple(group) for group in groups)


def _cluster_polygon(
    tokens: Iterable[OCRToken], context: OCRPageContext, padding: float
) -> Polygon:
    boxes = [token.bbox_pdf for token in tokens]
    return _rectangle(
        (
            max(0.0, min(box[0] for box in boxes) - padding),
            max(0.0, min(box[1] for box in boxes) - padding),
            min(context.page_width_points, max(box[2] for box in boxes) + padding),
            min(context.page_height_points, max(box[3] for box in boxes) + padding),
        )
    )


def analyze_regions(
    context: OCRPageContext,
    tokens: Iterable[OCRToken],
    *,
    layout_detections: Iterable[LayoutDetection] = (),
    config: RegionConfig | None = None,
) -> RegionAnalysis:
    """Assign every input token to one engineering-aware page region."""
    config = config or RegionConfig()
    values = tuple(tokens)
    for token in values:
        if token.document_id != context.document_id or token.page_number != context.page_number:
            raise ValueError("Token provenance does not match the region-analysis page")
    assigned: dict[str, DocumentRegion] = {}
    regions: list[DocumentRegion] = []

    detections = sorted(
        tuple(layout_detections),
        key=lambda detection: (
            (_bbox(detection.polygon_pdf)[2] - _bbox(detection.polygon_pdf)[0])
            * (_bbox(detection.polygon_pdf)[3] - _bbox(detection.polygon_pdf)[1]),
            detection.label,
        ),
    )
    for detection in detections:
        box = _bbox(detection.polygon_pdf)
        members = tuple(
            token for token in values if token.token_id not in assigned and _contains(box, token)
        )
        if not members and detection.label.casefold() != "table":
            continue
        text = " ".join(token.text for token in members)
        region_type = _classify(text, box, context, detection.label, config)
        region_id = _region_id(
            context,
            region_type,
            detection.polygon_pdf,
            detection.source,
            detection.label,
        )
        region = DocumentRegion(
            region_id=region_id,
            document_id=context.document_id,
            page_number=context.page_number,
            region_type=region_type,
            route=_route(region_type),
            polygon_pdf=detection.polygon_pdf,
            source=detection.source,
            confidence=detection.confidence,
            source_label=detection.label,
            token_ids=tuple(token.token_id for token in members),
        )
        regions.append(region)
        assigned.update((token.token_id, region) for token in members)

    remaining = tuple(token for token in values if token.token_id not in assigned)
    for cluster in _token_clusters(remaining, context, config):
        polygon = _cluster_polygon(cluster, context, config.padding_points)
        box = _bbox(polygon)
        text = " ".join(token.text for token in cluster)
        region_type = _classify(text, box, context, config=config)
        region_id = _region_id(
            context,
            region_type,
            polygon,
            RegionSource.TRACE_C_HEURISTIC,
            None,
        )
        region = DocumentRegion(
            region_id=region_id,
            document_id=context.document_id,
            page_number=context.page_number,
            region_type=region_type,
            route=_route(region_type),
            polygon_pdf=polygon,
            source=RegionSource.TRACE_C_HEURISTIC,
            confidence=None,
            source_label=None,
            token_ids=tuple(token.token_id for token in cluster),
        )
        regions.append(region)
        assigned.update((token.token_id, region) for token in cluster)

    derived = tuple(
        replace(
            token,
            region_id=assigned[token.token_id].region_id,
            region_type=assigned[token.token_id].region_type.value,
            region_polygon_pdf=assigned[token.token_id].polygon_pdf,
        )
        for token in values
    )
    if len(assigned) != len(values):
        raise ValueError("Every OCR token must be assigned to exactly one region")
    regions.sort(key=lambda region: (region.polygon_pdf[0][1], region.polygon_pdf[0][0], region.region_id))
    return RegionAnalysis(tuple(regions), derived)


def crop_region(
    render_image: Path,
    render: RenderMetadata,
    region: DocumentRegion,
    cache_dir: Path,
) -> RegionCrop:
    """Create a deterministic rectangular raster crop for a routed region."""
    if not render_image.is_file() or sha256_file(render_image) != render.image_sha256:
        raise ValueError("Module 3 render is missing or its hash does not match")
    x1, y1 = render.transform.pdf_to_pixel_point(
        (_bbox(region.polygon_pdf)[0], _bbox(region.polygon_pdf)[1])
    )
    x2, y2 = render.transform.pdf_to_pixel_point(
        (_bbox(region.polygon_pdf)[2], _bbox(region.polygon_pdf)[3])
    )
    left = max(0, math.floor(x1))
    top = max(0, math.floor(y1))
    right = min(render.pixel_width, math.ceil(x2))
    bottom = min(render.pixel_height, math.ceil(y2))
    if right <= left or bottom <= top:
        raise ValueError("Region does not cover a positive raster area")
    identity = {
        "render_id": render.render_id,
        "render_image_sha256": render.image_sha256,
        "region_id": region.region_id,
        "bounds": [left, top, right, bottom],
    }
    crop_id = "crop-" + hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:24]
    cache_dir.mkdir(parents=True, exist_ok=True)
    image_path = cache_dir / f"{crop_id}.png"
    metadata_path = cache_dir / f"{crop_id}.json"
    if image_path.is_file() and metadata_path.is_file():
        try:
            stored = json.loads(metadata_path.read_text(encoding="utf-8"))
            expected = {
                **identity,
                "crop_id": crop_id,
                "image_file": image_path.name,
                "width": right - left,
                "height": bottom - top,
            }
            if all(stored.get(key) == value for key, value in expected.items()):
                image_hash = sha256_file(image_path)
                if image_hash == stored.get("image_sha256"):
                    return RegionCrop(
                        crop_id,
                        region.region_id,
                        render.render_id,
                        image_path,
                        image_hash,
                        left,
                        top,
                        right - left,
                        bottom - top,
                        True,
                    )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

    page_pixmap = fitz.Pixmap(str(render_image))
    if (page_pixmap.width, page_pixmap.height) != (
        render.pixel_width,
        render.pixel_height,
    ):
        raise ValueError("Render PNG dimensions disagree with Module 3 metadata")
    crop_pixmap = fitz.Pixmap(
        page_pixmap,
        page_pixmap.width,
        page_pixmap.height,
        fitz.IRect(left, top, right, bottom),
    )
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{crop_id}.", suffix=".png", dir=cache_dir
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        crop_pixmap.save(temporary_path)
        os.replace(temporary_path, image_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    image_hash = sha256_file(image_path)
    metadata = {
        **identity,
        "crop_id": crop_id,
        "image_file": image_path.name,
        "width": right - left,
        "height": bottom - top,
        "image_sha256": image_hash,
    }
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{crop_id}.", suffix=".json", dir=cache_dir
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            json.dump(metadata, target, sort_keys=True, separators=(",", ":"))
            target.write("\n")
        os.replace(temporary_name, metadata_path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)
    return RegionCrop(
        crop_id,
        region.region_id,
        render.render_id,
        image_path,
        image_hash,
        left,
        top,
        right - left,
        bottom - top,
        False,
    )
