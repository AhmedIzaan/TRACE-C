"""Deterministic PDF page rendering and pixel/PDF coordinate transforms."""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

import pymupdf as fitz


RENDER_SCHEMA_VERSION = 1
SUPPORTED_DPI = (300, 400)
COORDINATE_SPACE = "ROTATED_PAGE_POINTS"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class RenderConfig:
    """Settings that affect rendered pixels or page-usability checks."""

    dpi: int = 300
    colorspace: str = "RGB"
    alpha: bool = False
    max_pixel_count: int = 160_000_000
    blank_check_dpi: int = 36
    white_threshold: int = 245

    def __post_init__(self) -> None:
        if self.dpi not in SUPPORTED_DPI:
            raise ValueError(f"dpi must be one of {SUPPORTED_DPI}")
        if self.colorspace != "RGB":
            raise ValueError("Module 3 currently supports RGB rendering only")
        if self.alpha:
            raise ValueError("Module 3 renders an opaque white page background")
        if self.max_pixel_count <= 0:
            raise ValueError("max_pixel_count must be positive")
        if self.blank_check_dpi <= 0:
            raise ValueError("blank_check_dpi must be positive")
        if not 0 <= self.white_threshold <= 255:
            raise ValueError("white_threshold must be between 0 and 255")


@dataclass(frozen=True)
class PageCoordinateTransform:
    """Linear transform between raster pixels and rotated-page PDF points.

    PyMuPDF renders pages in their displayed orientation. Therefore PDF coordinates
    here are in ``ROTATED_PAGE_POINTS``: origin at the displayed page's top-left,
    x to the right, and y down. This matches Module 2 reference polygons.
    """

    page_width_points: float
    page_height_points: float
    pixel_width: int
    pixel_height: int

    def __post_init__(self) -> None:
        if (
            not math.isfinite(self.page_width_points)
            or not math.isfinite(self.page_height_points)
            or self.page_width_points <= 0
            or self.page_height_points <= 0
        ):
            raise ValueError("PDF page dimensions must be finite and positive")
        if self.pixel_width <= 0 or self.pixel_height <= 0:
            raise ValueError("Pixel dimensions must be positive")

    @property
    def pixels_per_point_x(self) -> float:
        return self.pixel_width / self.page_width_points

    @property
    def pixels_per_point_y(self) -> float:
        return self.pixel_height / self.page_height_points

    def pdf_to_pixel_point(self, point: tuple[float, float]) -> tuple[float, float]:
        self._validate_point(point)
        return (
            point[0] * self.pixels_per_point_x,
            point[1] * self.pixels_per_point_y,
        )

    def pixel_to_pdf_point(self, point: tuple[float, float]) -> tuple[float, float]:
        self._validate_point(point)
        return (
            point[0] / self.pixels_per_point_x,
            point[1] / self.pixels_per_point_y,
        )

    def pdf_to_pixel_polygon(
        self, polygon: Iterable[tuple[float, float]]
    ) -> tuple[tuple[float, float], ...]:
        return tuple(self.pdf_to_pixel_point(point) for point in polygon)

    def pixel_to_pdf_polygon(
        self, polygon: Iterable[tuple[float, float]]
    ) -> tuple[tuple[float, float], ...]:
        return tuple(self.pixel_to_pdf_point(point) for point in polygon)

    @staticmethod
    def _validate_point(point: tuple[float, float]) -> None:
        if len(point) != 2 or not all(math.isfinite(value) for value in point):
            raise ValueError("Coordinates must be finite x/y pairs")


@dataclass(frozen=True)
class RegionCoordinateTransform(PageCoordinateTransform):
    """Local clipped pixels mapped to the original displayed PDF page."""
    scale: float
    origin: tuple[int, int]

    @property
    def pixels_per_point_x(self):
        return self.scale

    @property
    def pixels_per_point_y(self):
        return self.scale

    def pdf_to_pixel_point(self, point):
        self._validate_point(point)
        return tuple(point[i] * self.scale - self.origin[i] for i in range(2))

    def pixel_to_pdf_point(self, point):
        self._validate_point(point)
        return tuple((point[i] + self.origin[i]) / self.scale for i in range(2))


def region_pixel_geometry(box, dpi):
    if len(box) != 4 or not all(math.isfinite(v) for v in box) or box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError('Invalid PDF region bounds')
    scale = dpi / 72
    rect = (fitz.Rect(box) * fitz.Matrix(scale, scale)).irect
    return rect.x0, rect.y0, rect.width, rect.height


@dataclass(frozen=True)
class RenderMetadata:
    schema_version: int
    render_id: str
    document_sha256: str
    source_pdf: str
    page_number: int
    page_rotation_degrees: int
    coordinate_space: str
    page_width_points: float
    page_height_points: float
    pixel_width: int
    pixel_height: int
    pixels_per_point_x: float
    pixels_per_point_y: float
    dpi: int
    colorspace: str
    alpha: bool
    renderer: str
    renderer_version: str
    image_file: str
    image_sha256: str
    blank_check_dpi: int
    ink_fraction: float
    is_blank: bool
    is_usable: bool
    warnings: tuple[str, ...]
    clip_bbox_pdf: tuple[float, float, float, float] | None = None
    pixel_origin: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        if self.schema_version != RENDER_SCHEMA_VERSION:
            raise ValueError("Unsupported render metadata schema")
        if not self.render_id.startswith("render-"):
            raise ValueError("Invalid render_id")
        if len(self.document_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.document_sha256
        ):
            raise ValueError("Invalid document_sha256")
        if not self.source_pdf or self.page_number <= 0:
            raise ValueError("Render source and page number are required")
        if self.page_rotation_degrees not in {0, 90, 180, 270}:
            raise ValueError("Unsupported page rotation")
        if self.coordinate_space != COORDINATE_SPACE:
            raise ValueError("Unsupported coordinate space")
        PageCoordinateTransform(
            self.page_width_points,
            self.page_height_points,
            self.pixel_width,
            self.pixel_height,
        )
        if (
            not math.isfinite(self.pixels_per_point_x)
            or not math.isfinite(self.pixels_per_point_y)
            or self.pixels_per_point_x <= 0
            or self.pixels_per_point_y <= 0
        ):
            raise ValueError("Invalid coordinate scale")
        if self.dpi not in SUPPORTED_DPI or self.colorspace != "RGB" or self.alpha:
            raise ValueError("Unsupported render configuration in metadata")
        if not self.renderer or not self.renderer_version:
            raise ValueError("Renderer identity is required")
        if Path(self.image_file).name != self.image_file or not self.image_file:
            raise ValueError("image_file must be a filename")
        if len(self.image_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.image_sha256
        ):
            raise ValueError("Invalid image_sha256")
        if self.blank_check_dpi <= 0:
            raise ValueError("blank_check_dpi must be positive")
        if not math.isfinite(self.ink_fraction) or not 0 <= self.ink_fraction <= 1:
            raise ValueError("ink_fraction must be between 0 and 1")
        if not isinstance(self.is_blank, bool) or not isinstance(self.is_usable, bool):
            raise ValueError("Blank and usable flags must be booleans")
        if self.clip_bbox_pdf is not None:
            x, y, width, height = region_pixel_geometry(self.clip_bbox_pdf, self.dpi)
            if (self.pixel_origin != (x, y) or (self.pixel_width, self.pixel_height) != (width, height)
                    or self.clip_bbox_pdf[0] < 0 or self.clip_bbox_pdf[1] < 0
                    or self.clip_bbox_pdf[2] > self.page_width_points
                    or self.clip_bbox_pdf[3] > self.page_height_points
                    or self.pixels_per_point_x != self.dpi / 72 or self.pixels_per_point_y != self.dpi / 72):
                raise ValueError('Incompatible clip geometry or coordinate scale')
        elif self.pixel_origin is not None:
            raise ValueError('Pixel origin requires clip geometry')
        if any(not isinstance(warning, str) or not warning for warning in self.warnings):
            raise ValueError("Render warnings must be nonempty strings")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if self.clip_bbox_pdf is None:
            payload.pop('clip_bbox_pdf')
            payload.pop('pixel_origin')
        payload["warnings"] = list(self.warnings)
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "RenderMetadata":
        values = dict(payload)
        values["warnings"] = tuple(values.get("warnings", ()))
        if values.get('clip_bbox_pdf') is not None:
            values['clip_bbox_pdf'] = tuple(values['clip_bbox_pdf'])
            values['pixel_origin'] = tuple(values['pixel_origin'])
        return cls(**values)

    @property
    def transform(self) -> PageCoordinateTransform:
        if self.clip_bbox_pdf is not None:
            return RegionCoordinateTransform(self.page_width_points, self.page_height_points,
                self.pixel_width, self.pixel_height, self.dpi / 72, self.pixel_origin)
        return PageCoordinateTransform(
            page_width_points=self.page_width_points,
            page_height_points=self.page_height_points,
            pixel_width=self.pixel_width,
            pixel_height=self.pixel_height,
        )


@dataclass(frozen=True)
class RenderedPage:
    metadata: RenderMetadata
    image_path: Path
    metadata_path: Path
    cache_hit: bool


def _canonical_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _cache_key(
    *,
    document_sha256: str,
    page_number: int,
    page_rotation_degrees: int,
    page_width_points: float,
    page_height_points: float,
    source_identity: str,
    config: RenderConfig,
) -> str:
    return "render-" + _canonical_hash(
        {
            "schema_version": RENDER_SCHEMA_VERSION,
            "document_sha256": document_sha256,
            "page_number": page_number,
            "page_rotation_degrees": page_rotation_degrees,
            "page_width_points": round(page_width_points, 6),
            "page_height_points": round(page_height_points, 6),
            "source_identity": source_identity,
            "dpi": config.dpi,
            "colorspace": config.colorspace,
            "alpha": config.alpha,
            "blank_check_dpi": config.blank_check_dpi,
            "white_threshold": config.white_threshold,
            "renderer": "PyMuPDF",
            "renderer_version": fitz.VersionBind,
        }
    )[:32]


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            target.write(content)
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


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


def _blank_check(page: fitz.Page, config: RenderConfig) -> tuple[float, bool]:
    scale = config.blank_check_dpi / 72.0
    preview = page.get_pixmap(
        matrix=fitz.Matrix(scale, scale),
        colorspace=fitz.csGRAY,
        alpha=False,
    )
    samples = preview.samples
    ink_pixels = sum(value < config.white_threshold for value in samples)
    ink_fraction = ink_pixels / max(1, preview.width * preview.height)
    return ink_fraction, ink_pixels == 0


def _load_cache(
    *,
    image_path: Path,
    metadata_path: Path,
    render_id: str,
    document_sha256: str,
    source_identity: str,
    page_number: int,
    page_rotation_degrees: int,
    page_width_points: float,
    page_height_points: float,
    config: RenderConfig,
    clip_bbox_pdf: tuple[float, float, float, float] | None = None,
) -> RenderedPage | None:
    if not image_path.is_file() or not metadata_path.is_file():
        return None
    try:
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata = RenderMetadata.from_dict(payload)
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
    expected_exact = (
        metadata.schema_version == RENDER_SCHEMA_VERSION,
        metadata.clip_bbox_pdf == clip_bbox_pdf,
        metadata.render_id == render_id,
        metadata.document_sha256 == document_sha256,
        metadata.source_pdf == source_identity,
        metadata.page_number == page_number,
        metadata.page_rotation_degrees == page_rotation_degrees,
        metadata.coordinate_space == COORDINATE_SPACE,
        metadata.dpi == config.dpi,
        metadata.colorspace == config.colorspace,
        metadata.alpha == config.alpha,
        metadata.renderer == "PyMuPDF",
        metadata.renderer_version == fitz.VersionBind,
        metadata.image_file == image_path.name,
        metadata.blank_check_dpi == config.blank_check_dpi,
        metadata.is_usable == (not metadata.is_blank),
    )
    if not all(expected_exact):
        return None
    if not math.isclose(metadata.page_width_points, page_width_points, abs_tol=1e-6):
        return None
    if not math.isclose(metadata.page_height_points, page_height_points, abs_tol=1e-6):
        return None
    try:
        transform = metadata.transform
    except (TypeError, ValueError):
        return None
    if not math.isclose(
        metadata.pixels_per_point_x,
        transform.pixels_per_point_x,
        rel_tol=1e-12,
    ) or not math.isclose(
        metadata.pixels_per_point_y,
        transform.pixels_per_point_y,
        rel_tol=1e-12,
    ):
        return None
    if sha256_file(image_path) != metadata.image_sha256:
        return None
    return RenderedPage(metadata, image_path, metadata_path, cache_hit=True)


def render_pdf_page(
    source_pdf: Path | str,
    page_number: int,
    output_dir: Path | str,
    *,
    config: RenderConfig | None = None,
    source_label: str | None = None,
    refresh: bool = False,
) -> RenderedPage:
    """Render one 1-based PDF page into a content-addressed PNG cache."""

    config = config or RenderConfig()
    source_path = Path(source_pdf).resolve()
    output_path = Path(output_dir)
    if not source_path.is_file():
        raise FileNotFoundError(f"Source PDF does not exist: {source_path}")
    if page_number <= 0:
        raise ValueError("page_number must be positive and 1-based")

    source_hash_before = sha256_file(source_path)
    source_identity = source_label or str(source_path)
    with fitz.open(source_path) as document:
        if page_number > document.page_count:
            raise ValueError(
                f"page_number {page_number} exceeds PDF page count {document.page_count}"
            )
        page = document.load_page(page_number - 1)
        page_rect = page.rect
        page_width = float(page_rect.width)
        page_height = float(page_rect.height)
        rotation = int(page.rotation)
        render_id = _cache_key(
            document_sha256=source_hash_before,
            page_number=page_number,
            page_rotation_degrees=rotation,
            page_width_points=page_width,
            page_height_points=page_height,
            source_identity=source_identity,
            config=config,
        )
        image_path = output_path / f"{render_id}.png"
        metadata_path = output_path / f"{render_id}.json"

        # The current resource policy applies even when pixels already exist in
        # the cache: downstream OCR still needs to load that full-size raster.
        # Keep the budget out of the content key so a valid image remains reusable
        # when the caller intentionally supplies a sufficient limit later.
        estimated_width = math.ceil(page_width * config.dpi / 72.0)
        estimated_height = math.ceil(page_height * config.dpi / 72.0)
        estimated_pixels = estimated_width * estimated_height
        if estimated_pixels > config.max_pixel_count:
            raise ValueError(
                "Render exceeds max_pixel_count: "
                f"{estimated_width}x{estimated_height}={estimated_pixels:,} > "
                f"{config.max_pixel_count:,}"
            )

        if not refresh:
            cached = _load_cache(
                image_path=image_path,
                metadata_path=metadata_path,
                render_id=render_id,
                document_sha256=source_hash_before,
                source_identity=source_identity,
                page_number=page_number,
                page_rotation_degrees=rotation,
                page_width_points=page_width,
                page_height_points=page_height,
                config=config,
            )
            if cached is not None:
                cached_pixels = cached.metadata.pixel_width * cached.metadata.pixel_height
                if cached_pixels > config.max_pixel_count:
                    raise ValueError(
                        f"Cached image has {cached_pixels:,} pixels, exceeding "
                        f"max_pixel_count {config.max_pixel_count:,}"
                    )
                return cached

        ink_fraction, is_blank = _blank_check(page, config)
        scale = config.dpi / 72.0
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(scale, scale),
            colorspace=fitz.csRGB,
            alpha=False,
        )
        actual_pixels = pixmap.width * pixmap.height
        if actual_pixels > config.max_pixel_count:
            raise ValueError(
                f"Rendered image has {actual_pixels:,} pixels, exceeding "
                f"max_pixel_count {config.max_pixel_count:,}"
            )
        transform = PageCoordinateTransform(
            page_width_points=page_width,
            page_height_points=page_height,
            pixel_width=pixmap.width,
            pixel_height=pixmap.height,
        )
        _atomic_save_pixmap(pixmap, image_path)

    source_hash_after = sha256_file(source_path)
    if source_hash_after != source_hash_before:
        image_path.unlink(missing_ok=True)
        raise RuntimeError("Source PDF changed while it was being rendered")

    warnings = ("BLANK_PAGE",) if is_blank else ()
    metadata = RenderMetadata(
        schema_version=RENDER_SCHEMA_VERSION,
        render_id=render_id,
        document_sha256=source_hash_before,
        source_pdf=source_identity,
        page_number=page_number,
        page_rotation_degrees=rotation,
        coordinate_space=COORDINATE_SPACE,
        page_width_points=page_width,
        page_height_points=page_height,
        pixel_width=transform.pixel_width,
        pixel_height=transform.pixel_height,
        pixels_per_point_x=transform.pixels_per_point_x,
        pixels_per_point_y=transform.pixels_per_point_y,
        dpi=config.dpi,
        colorspace=config.colorspace,
        alpha=config.alpha,
        renderer="PyMuPDF",
        renderer_version=fitz.VersionBind,
        image_file=image_path.name,
        image_sha256=sha256_file(image_path),
        blank_check_dpi=config.blank_check_dpi,
        ink_fraction=ink_fraction,
        is_blank=is_blank,
        is_usable=not is_blank,
        warnings=warnings,
    )
    _atomic_write_text(
        metadata_path,
        json.dumps(metadata.to_dict(), indent=2, sort_keys=True) + "\n",
    )
    return RenderedPage(metadata, image_path, metadata_path, cache_hit=False)


def render_pdf_region(source_pdf, page_number, output_dir, *, clip_bbox_pdf,
                      config=None, source_label=None, refresh=False):
    """Render a bounded displayed-page clip; never allocate a full-sheet raster.

    Clip metadata extends v1 additively. Legacy full-page serialization is unchanged.
    Both caches and tile checkpoints bind the original PDF and exact clip geometry.
    """
    config = config or RenderConfig()
    source = Path(source_pdf).resolve()
    digest = sha256_file(source)
    label = source_label or str(source)
    clip = tuple(float(v) for v in clip_bbox_pdf)
    if page_number < 1:
        raise ValueError('Page number must be positive')
    x, y, width, height = region_pixel_geometry(clip, config.dpi)
    if width * height > config.max_pixel_count:
        raise ValueError('Region render exceeds max_pixel_count')
    with fitz.open(source) as doc:
        page = doc[page_number-1]
        if clip[0] < 0 or clip[1] < 0 or clip[2] > page.rect.width or clip[3] > page.rect.height:
            raise ValueError('Clip lies outside original displayed page')
        key = _cache_key(document_sha256=digest, page_number=page_number,
            page_rotation_degrees=page.rotation, page_width_points=page.rect.width,
            page_height_points=page.rect.height, source_identity=label, config=config)
        render_id = 'render-' + _canonical_hash({'page_render':key, 'clip':clip,
            'pixel_origin':[x,y], 'direct_clip_version':1})[:32]
        image = Path(output_dir) / (render_id+'.png')
        metadata_path = image.with_suffix('.json')
        if not refresh:
            cached = _load_cache(image_path=image, metadata_path=metadata_path,
                render_id=render_id, document_sha256=digest, source_identity=label,
                page_number=page_number, page_rotation_degrees=page.rotation,
                page_width_points=page.rect.width, page_height_points=page.rect.height, config=config,
                clip_bbox_pdf=clip)
            if cached is not None and cached.metadata.clip_bbox_pdf == clip:
                pix = fitz.Pixmap(str(image))
                if (pix.width,pix.height) == (width,height) and sha256_file(source) == digest:
                    return cached
        # The preview is clipped too and is subject to the same pixel limit.
        _, _, pw, ph = region_pixel_geometry(clip, config.blank_check_dpi)
        if pw*ph > config.max_pixel_count:
            raise ValueError('Region preview exceeds max_pixel_count')
        preview = page.get_pixmap(matrix=fitz.Matrix(config.blank_check_dpi/72,config.blank_check_dpi/72),
            clip=fitz.Rect(clip), colorspace=fitz.csGRAY, alpha=False)
        ink = sum(v < config.white_threshold for v in preview.samples) / (preview.width*preview.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(config.dpi/72,config.dpi/72),
            clip=fitz.Rect(clip), colorspace=fitz.csRGB, alpha=False)
        if (pix.x,pix.y,pix.width,pix.height) != (x,y,width,height):
            raise ValueError('Renderer clip geometry disagrees with coordinate contract')
        _atomic_save_pixmap(pix,image)
        metadata = RenderMetadata(RENDER_SCHEMA_VERSION,render_id,digest,label,page_number,page.rotation,
            COORDINATE_SPACE,page.rect.width,page.rect.height,width,height,config.dpi/72,config.dpi/72,
            config.dpi,config.colorspace,config.alpha,'PyMuPDF',fitz.VersionBind,image.name,
            sha256_file(image),config.blank_check_dpi,ink,ink==0,ink!=0,
            ('BLANK_REGION',) if ink==0 else (),clip,(x,y))
    if sha256_file(source) != digest:
        raise RuntimeError('Source PDF changed while region was rendered')
    _atomic_write_text(metadata_path,json.dumps(metadata.to_dict(),sort_keys=True,indent=2)+'\n')
    return RenderedPage(metadata,image,metadata_path,False)
