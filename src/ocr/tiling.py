"""Deterministic large-sheet tiling and overlap-aware OCR token deduplication."""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import unicodedata
from dataclasses import asdict, dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

import pymupdf as fitz

from .models import OCRToken, make_ocr_token_id
from .rendering import RenderMetadata, sha256_file


TILE_SCHEMA_VERSION = 1


def _canonical_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class TileConfig:
    tile_width: int = 2048
    tile_height: int = 2048
    overlap_x: int = 256
    overlap_y: int = 256
    white_threshold: int = 245
    text_similarity_threshold: float = 0.82
    polygon_iou_threshold: float = 0.30
    polygon_containment_threshold: float = 0.65

    def __post_init__(self) -> None:
        if self.tile_width <= 0 or self.tile_height <= 0:
            raise ValueError("Tile dimensions must be positive")
        if not 0 <= self.overlap_x < self.tile_width:
            raise ValueError("overlap_x must be non-negative and smaller than tile_width")
        if not 0 <= self.overlap_y < self.tile_height:
            raise ValueError("overlap_y must be non-negative and smaller than tile_height")
        if not 0 <= self.white_threshold <= 255:
            raise ValueError("white_threshold must be between 0 and 255")
        for field in (
            "text_similarity_threshold",
            "polygon_iou_threshold",
            "polygon_containment_threshold",
        ):
            value = getattr(self, field)
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{field} must be between 0 and 1")

    @property
    def config_id(self) -> str:
        return "tile-config-" + _canonical_hash(asdict(self))[:20]


@dataclass(frozen=True)
class TileMetadata:
    schema_version: int
    tile_id: str
    render_id: str
    tile_config_id: str
    row: int
    column: int
    x: int
    y: int
    width: int
    height: int
    page_pixel_width: int
    page_pixel_height: int
    image_file: str
    image_sha256: str
    ink_fraction: float
    is_blank: bool

    def __post_init__(self) -> None:
        if self.schema_version != TILE_SCHEMA_VERSION:
            raise ValueError("Unsupported tile metadata schema")
        if not self.tile_id.startswith("tile-") or not self.render_id.startswith("render-"):
            raise ValueError("Invalid tile or render identifier")
        if not self.tile_config_id.startswith("tile-config-"):
            raise ValueError("Invalid tile configuration identifier")
        if self.row < 0 or self.column < 0 or self.x < 0 or self.y < 0:
            raise ValueError("Tile indices and offsets cannot be negative")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Tile dimensions must be positive")
        if self.page_pixel_width <= 0 or self.page_pixel_height <= 0:
            raise ValueError("Page pixel dimensions must be positive")
        if self.x + self.width > self.page_pixel_width or self.y + self.height > self.page_pixel_height:
            raise ValueError("Tile bounds exceed the rendered page")
        if Path(self.image_file).name != self.image_file or not self.image_file:
            raise ValueError("image_file must be a filename")
        if len(self.image_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.image_sha256
        ):
            raise ValueError("Invalid tile image SHA-256")
        if not math.isfinite(self.ink_fraction) or not 0 <= self.ink_fraction <= 1:
            raise ValueError("ink_fraction must be between 0 and 1")
        if not isinstance(self.is_blank, bool):
            raise ValueError("is_blank must be boolean")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TileMetadata":
        return cls(**payload)


@dataclass(frozen=True)
class TiledPage:
    render: RenderMetadata
    tiles: tuple[TileMetadata, ...]
    cache_dir: Path
    cache_hits: int

    def image_path(self, tile: TileMetadata) -> Path:
        return self.cache_dir / tile.image_file


def _axis_starts(length: int, tile_size: int, overlap: int) -> tuple[int, ...]:
    if length <= 0:
        raise ValueError("Axis length must be positive")
    if length <= tile_size:
        return (0,)
    final = length - tile_size
    step = tile_size - overlap
    count = math.ceil(final / step) + 1
    return tuple(round(index * final / (count - 1)) for index in range(count))


def tile_windows(
    pixel_width: int, pixel_height: int, config: TileConfig
) -> tuple[tuple[int, int, int, int, int, int], ...]:
    """Return row, column, x, y, width, height windows covering the full page."""
    xs = _axis_starts(pixel_width, config.tile_width, config.overlap_x)
    ys = _axis_starts(pixel_height, config.tile_height, config.overlap_y)
    return tuple(
        (
            row,
            column,
            x,
            y,
            min(config.tile_width, pixel_width - x),
            min(config.tile_height, pixel_height - y),
        )
        for row, y in enumerate(ys)
        for column, x in enumerate(xs)
    )


def _tile_id(
    render_id: str,
    config_id: str,
    x: int,
    y: int,
    width: int,
    height: int,
) -> str:
    return "tile-" + _canonical_hash(
        {
            "schema_version": TILE_SCHEMA_VERSION,
            "render_id": render_id,
            "tile_config_id": config_id,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
        }
    )[:24]


def _atomic_save_pixmap(pixmap: fitz.Pixmap, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}.", suffix=".png", dir=path.parent
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        pixmap.save(temporary_path)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            json.dump(payload, target, sort_keys=True, separators=(",", ":"))
            target.write("\n")
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _cached_tile(
    image_path: Path,
    metadata_path: Path,
    expected: dict[str, Any],
) -> TileMetadata | None:
    if not image_path.is_file() or not metadata_path.is_file():
        return None
    try:
        metadata = TileMetadata.from_dict(
            json.loads(metadata_path.read_text(encoding="utf-8"))
        )
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
    for key, value in expected.items():
        if getattr(metadata, key) != value:
            return None
    if metadata.image_file != image_path.name:
        return None
    if sha256_file(image_path) != metadata.image_sha256:
        return None
    return metadata


def build_tiles(
    render_image: Path,
    render: RenderMetadata,
    cache_dir: Path,
    config: TileConfig | None = None,
) -> TiledPage:
    """Crop and cache deterministic tiles from a verified Module 3 raster."""
    config = config or TileConfig()
    if not render_image.is_file():
        raise FileNotFoundError(f"Rendered page image is missing: {render_image}")
    if sha256_file(render_image) != render.image_sha256:
        raise ValueError("Rendered page image hash does not match Module 3 metadata")
    windows = tile_windows(render.pixel_width, render.pixel_height, config)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tiles: list[TileMetadata] = []
    cache_hits = 0
    missing: list[tuple[dict[str, Any], Path, Path]] = []
    for row, column, x, y, width, height in windows:
        tile_id = _tile_id(
            render.render_id, config.config_id, x, y, width, height
        )
        image_path = cache_dir / f"{tile_id}.png"
        metadata_path = cache_dir / f"{tile_id}.json"
        expected = {
            "schema_version": TILE_SCHEMA_VERSION,
            "tile_id": tile_id,
            "render_id": render.render_id,
            "tile_config_id": config.config_id,
            "row": row,
            "column": column,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "page_pixel_width": render.pixel_width,
            "page_pixel_height": render.pixel_height,
        }
        cached = _cached_tile(image_path, metadata_path, expected)
        if cached is not None:
            tiles.append(cached)
            cache_hits += 1
        else:
            missing.append((expected, image_path, metadata_path))

    if missing:
        page_pixmap = fitz.Pixmap(str(render_image))
        if (page_pixmap.width, page_pixmap.height) != (
            render.pixel_width,
            render.pixel_height,
        ):
            raise ValueError("Rendered PNG dimensions disagree with Module 3 metadata")
        if page_pixmap.alpha:
            raise ValueError("Module 5 requires the opaque Module 3 RGB render")
        for expected, image_path, metadata_path in missing:
            clip = fitz.IRect(
                expected["x"],
                expected["y"],
                expected["x"] + expected["width"],
                expected["y"] + expected["height"],
            )
            tile_pixmap = fitz.Pixmap(
                page_pixmap, page_pixmap.width, page_pixmap.height, clip
            )
            if (tile_pixmap.width, tile_pixmap.height) != (
                expected["width"],
                expected["height"],
            ):
                raise ValueError("Raster crop produced unexpected tile dimensions")
            _atomic_save_pixmap(tile_pixmap, image_path)
            top_fraction, top_color = tile_pixmap.color_topusage()
            white = bytes([255] * tile_pixmap.n)
            is_blank = top_fraction == 1.0 and top_color == white
            ink_fraction = 0.0 if is_blank else (
                max(0.0, 1.0 - top_fraction)
                if all(value >= config.white_threshold for value in top_color)
                else 1.0
            )
            metadata = TileMetadata(
                **expected,
                image_file=image_path.name,
                image_sha256=sha256_file(image_path),
                ink_fraction=ink_fraction,
                is_blank=is_blank,
            )
            _atomic_write(metadata_path, metadata.to_dict())
            tiles.append(metadata)

    tiles.sort(key=lambda tile: (tile.row, tile.column))
    return TiledPage(render, tuple(tiles), cache_dir, cache_hits)


def normalize_ocr_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(value.split())


def text_similarity(left: str, right: str) -> float:
    left_normalized = normalize_ocr_text(left)
    right_normalized = normalize_ocr_text(right)
    if not left_normalized or not right_normalized:
        return 0.0
    if left_normalized == right_normalized:
        return 1.0
    return SequenceMatcher(None, left_normalized, right_normalized, autojunk=False).ratio()


def _signed_area(polygon: Iterable[tuple[float, float]]) -> float:
    points = tuple(polygon)
    return sum(
        x1 * y2 - x2 * y1
        for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1])
    ) / 2.0


def polygon_area(polygon: Iterable[tuple[float, float]]) -> float:
    return abs(_signed_area(tuple(polygon)))


def _line_intersection(
    first: tuple[float, float],
    second: tuple[float, float],
    clip_first: tuple[float, float],
    clip_second: tuple[float, float],
) -> tuple[float, float]:
    x1, y1 = first
    x2, y2 = second
    x3, y3 = clip_first
    x4, y4 = clip_second
    denominator = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denominator) < 1e-12:
        return second
    determinant_first = x1 * y2 - y1 * x2
    determinant_second = x3 * y4 - y3 * x4
    return (
        (determinant_first * (x3 - x4) - (x1 - x2) * determinant_second)
        / denominator,
        (determinant_first * (y3 - y4) - (y1 - y2) * determinant_second)
        / denominator,
    )


def polygon_intersection(
    subject: Iterable[tuple[float, float]],
    clip: Iterable[tuple[float, float]],
) -> tuple[tuple[float, float], ...]:
    output = list(subject)
    clip_points = tuple(clip)
    if len(output) < 3 or len(clip_points) < 3:
        return ()
    orientation = 1.0 if _signed_area(clip_points) >= 0 else -1.0

    def inside(
        point: tuple[float, float],
        edge_start: tuple[float, float],
        edge_end: tuple[float, float],
    ) -> bool:
        cross = (edge_end[0] - edge_start[0]) * (point[1] - edge_start[1]) - (
            edge_end[1] - edge_start[1]
        ) * (point[0] - edge_start[0])
        return orientation * cross >= -1e-9

    for edge_start, edge_end in zip(
        clip_points, clip_points[1:] + clip_points[:1]
    ):
        input_points = output
        output = []
        if not input_points:
            break
        previous = input_points[-1]
        for current in input_points:
            current_inside = inside(current, edge_start, edge_end)
            previous_inside = inside(previous, edge_start, edge_end)
            if current_inside:
                if not previous_inside:
                    output.append(
                        _line_intersection(previous, current, edge_start, edge_end)
                    )
                output.append(current)
            elif previous_inside:
                output.append(
                    _line_intersection(previous, current, edge_start, edge_end)
                )
            previous = current
    return tuple(output)


def polygon_overlap(
    left: Iterable[tuple[float, float]],
    right: Iterable[tuple[float, float]],
) -> tuple[float, float]:
    left_points, right_points = tuple(left), tuple(right)
    left_area, right_area = polygon_area(left_points), polygon_area(right_points)
    if left_area <= 0 or right_area <= 0:
        return 0.0, 0.0
    intersection = polygon_area(polygon_intersection(left_points, right_points))
    union = left_area + right_area - intersection
    return (
        intersection / union if union > 0 else 0.0,
        intersection / min(left_area, right_area),
    )


@dataclass(frozen=True)
class DeduplicationResult:
    tokens: tuple[OCRToken, ...]
    duplicate_groups: tuple[tuple[str, ...], ...]


def deduplicate_tokens(
    tokens: Iterable[OCRToken], config: TileConfig | None = None
) -> DeduplicationResult:
    """Merge overlap duplicates while retaining one traceable source token."""
    config = config or TileConfig()
    values = tuple(tokens)
    parents = list(range(len(values)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parents[max(left_root, right_root)] = min(left_root, right_root)

    def bboxes_intersect(left: OCRToken, right: OCRToken) -> bool:
        left_x1, left_y1, left_x2, left_y2 = left.bbox_pdf
        right_x1, right_y1, right_x2, right_y2 = right.bbox_pdf
        return not (
            left_x2 < right_x1
            or right_x2 < left_x1
            or left_y2 < right_y1
            or right_y2 < left_y1
        )

    for left_index, left in enumerate(values):
        for right_index in range(left_index + 1, len(values)):
            right = values[right_index]
            if left.document_id != right.document_id or left.page_number != right.page_number:
                continue
            if not bboxes_intersect(left, right):
                continue
            # Conflicting fragments/numbers are not duplicates. Their source
            # pixels must resolve the seam; confidence cannot select a value.
            if normalize_ocr_text(left.text) != normalize_ocr_text(right.text):
                continue
            iou, containment = polygon_overlap(left.polygon_pdf, right.polygon_pdf)
            if iou >= config.polygon_iou_threshold or containment >= config.polygon_containment_threshold:
                union(left_index, right_index)

    groups: dict[int, list[OCRToken]] = {}
    for index, token in enumerate(values):
        groups.setdefault(find(index), []).append(token)

    selected: list[OCRToken] = []
    duplicate_groups: list[tuple[str, ...]] = []
    for group in groups.values():
        group.sort(
            key=lambda token: (
                token.confidence,
                token.detection_confidence if token.detection_confidence is not None else -1.0,
                polygon_area(token.polygon_pdf),
                token.token_id,
            ),
            reverse=True,
        )
        warnings = tuple(sorted({w for token in group for w in token.reading_warnings}))
        seam_sources = tuple(sorted({i for token in group for i in token.stitching_source_token_ids}))
        selected.append(replace(group[0], reading_warnings=warnings,
                                stitching_source_token_ids=seam_sources))
        if len(group) > 1:
            duplicate_groups.append(tuple(sorted(token.token_id for token in group)))

    selected.sort(
        key=lambda token: (
            token.page_number,
            min(point[1] for point in token.polygon_pdf),
            min(point[0] for point in token.polygon_pdf),
            normalize_ocr_text(token.text),
            token.tile_id or "",
        )
    )
    stable_tokens = tuple(
        replace(
            token,
            token_id=make_ocr_token_id(
                document_id=token.document_id,
                page_number=token.page_number,
                text=token.text,
                polygon_pdf=token.polygon_pdf,
                engine=token.engine,
                occurrence=index,
            ),
        )
        for index, token in enumerate(selected)
    )
    if len({token.token_id for token in stable_tokens}) != len(stable_tokens):
        raise ValueError("Deduplication produced duplicate token IDs")
    return DeduplicationResult(stable_tokens, tuple(sorted(duplicate_groups)))
