"""Optional PaddleOCR 3.x adapter for deterministic TRACE-C page artifacts."""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import math
import re
import struct
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Mapping, Protocol

from .models import (
    OCRPageContext,
    OCRPageResult,
    OCRPageStatus,
    OCRSource,
    OCRToken,
    make_ocr_token_id,
)
from .rendering import RenderMetadata, sha256_file


PADDLEOCR_PACKAGE_SPEC = "paddleocr==3.7.0"
PADDLEPADDLE_PACKAGE_SPEC = "paddlepaddle==3.3.1"
PADDLEX_PACKAGE_SPEC = "paddlex==3.7.2"
PADDLEOCR_RESULT_SCHEMA = "PADDLEOCR_3_X_GENERAL_OCR"


class Predictor(Protocol):
    def predict(self, input: str) -> Any:
        """Return PaddleOCR Result objects for one image path."""


@dataclass(frozen=True)
class PaddleOCRConfig:
    """Explicit settings needed to reproduce a PaddleOCR prediction run."""

    lang: str = "en"
    ocr_version: str = "PP-OCRv6"
    text_detection_model_name: str = "PP-OCRv6_medium_det"
    text_recognition_model_name: str = "PP-OCRv6_medium_rec"
    textline_orientation_model_name: str = "PP-LCNet_x1_0_textline_ori"
    device: str = "cpu"
    engine: str = "paddle"
    enable_mkldnn: bool = False
    cpu_threads: int = 4
    use_doc_orientation_classify: bool = False
    use_doc_unwarping: bool = False
    use_textline_orientation: bool = True
    text_det_limit_side_len: int = 4000
    text_det_limit_type: str = "max"
    text_det_thresh: float = 0.3
    text_det_box_thresh: float = 0.6
    text_det_unclip_ratio: float = 1.5
    text_rec_score_thresh: float = 0.0

    def __post_init__(self) -> None:
        if not self.lang.strip() or not self.ocr_version.strip():
            raise ValueError("PaddleOCR language and OCR version are required")
        if not all(
            name.strip()
            for name in (
                self.text_detection_model_name,
                self.text_recognition_model_name,
                self.textline_orientation_model_name,
            )
        ):
            raise ValueError("PaddleOCR model names cannot be empty")
        if not self.device.strip() or not self.engine.strip():
            raise ValueError("PaddleOCR device and inference engine are required")
        if self.cpu_threads <= 0:
            raise ValueError("cpu_threads must be positive")
        if self.text_det_limit_side_len <= 0:
            raise ValueError("text_det_limit_side_len must be positive")
        if self.text_det_limit_type not in {"min", "max"}:
            raise ValueError("text_det_limit_type must be min or max")
        for name in ("text_det_thresh", "text_det_box_thresh", "text_rec_score_thresh"):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if not math.isfinite(self.text_det_unclip_ratio) or self.text_det_unclip_ratio <= 0:
            raise ValueError("text_det_unclip_ratio must be positive")

    @property
    def model_name(self) -> str:
        return "+".join(
            (
                self.text_detection_model_name,
                self.text_recognition_model_name,
                self.textline_orientation_model_name,
            )
        )

    @property
    def config_id(self) -> str:
        canonical = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return "paddle-config-" + hashlib.sha256(canonical).hexdigest()[:20]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def predictor_kwargs(self) -> dict[str, Any]:
        payload = self.to_dict()
        # Exact model names supersede these convenience selectors in PaddleOCR 3.7.
        payload.pop("lang")
        payload.pop("ocr_version")
        return payload


def paddleocr_is_available() -> bool:
    return (
        importlib.util.find_spec("paddleocr") is not None
        and importlib.util.find_spec("paddle") is not None
    )


def _package_version(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError as error:
        raise RuntimeError(
            "PaddleOCR is optional and is not installed. Install the pinned CPU "
            "dependencies with: projenv/bin/python -m pip install -r "
            "requirements-ocr.txt"
        ) from error


def _major(version_value: str) -> int:
    match = re.match(r"(\d+)", version_value)
    if not match:
        raise RuntimeError(f"Cannot parse package version: {version_value}")
    return int(match.group(1))


def _plain_result(result: Any) -> Mapping[str, Any]:
    if isinstance(result, Mapping):
        payload = result
    else:
        payload = getattr(result, "json", None)
        if callable(payload):
            payload = payload()
    if not isinstance(payload, Mapping):
        raise ValueError("PaddleOCR returned an unsupported Result object")
    if "res" in payload:
        payload = payload["res"]
    if not isinstance(payload, Mapping):
        raise ValueError("PaddleOCR result field 'res' must be an object")
    return payload


def _as_list(value: Any, field: str) -> list[Any]:
    if value is None:
        return []
    if hasattr(value, "tolist"):
        value = value.tolist()
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"PaddleOCR field {field} must be an array")
    return list(value)


def _pixel_polygon(value: Any) -> tuple[tuple[float, float], ...]:
    points = _as_list(value, "rec_polys[]")
    if len(points) != 4:
        raise ValueError("PaddleOCR recognition polygons must have four points")
    polygon = []
    for point in points:
        coordinates = _as_list(point, "rec_polys[][]")
        if len(coordinates) != 2:
            raise ValueError("PaddleOCR polygon points must be x/y pairs")
        x, y = float(coordinates[0]), float(coordinates[1])
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("PaddleOCR polygon coordinates must be finite")
        polygon.append((x, y))
    return tuple(polygon)


def _png_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as source:
        header = source.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("OCR tile must be a valid PNG image")
    return struct.unpack(">II", header[16:24])


def _polygon_key(polygon: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    return tuple((round(x, 3), round(y, 3)) for x, y in polygon)


def _orientation_degrees(value: Any) -> float | None:
    if value is None:
        return None
    angle = float(value)
    if not math.isfinite(angle) or angle < 0:
        return None
    if angle == 1:
        return 180.0
    if angle in {0, 90, 180, 270}:
        return angle
    raise ValueError(f"Unsupported PaddleOCR text-line orientation: {angle}")


class _PaddleRuntime:
    """Use public PaddleOCR APIs and restore detector scores omitted by OCRResult."""

    def __init__(self, module: Any, config: PaddleOCRConfig) -> None:
        self.ocr = module.PaddleOCR(**config.predictor_kwargs())
        self.detector = module.TextDetection(
            model_name=config.text_detection_model_name,
            device=config.device,
            engine=config.engine,
            enable_mkldnn=config.enable_mkldnn,
            cpu_threads=config.cpu_threads,
            limit_side_len=config.text_det_limit_side_len,
            limit_type=config.text_det_limit_type,
            thresh=config.text_det_thresh,
            box_thresh=config.text_det_box_thresh,
            unclip_ratio=config.text_det_unclip_ratio,
        )

    def predict(self, input: str) -> list[Any]:
        ocr_results = list(self.ocr.predict(input=input))
        detection_results = list(self.detector.predict(input=input))
        if len(ocr_results) != len(detection_results):
            raise ValueError("PaddleOCR and text detector returned different page counts")
        for ocr_result, detection_result in zip(ocr_results, detection_results):
            detection_payload = _plain_result(detection_result)
            ocr_result["trace_c_detection_polys"] = detection_payload.get(
                "dt_polys", []
            )
            ocr_result["trace_c_detection_scores"] = detection_payload.get(
                "dt_scores", []
            )
        return ocr_results


class PaddleOCRBackend:
    """Convert PaddleOCR 3.x predictions into Module 1 OCR contracts."""

    method = "ocr_paddleocr"

    def __init__(
        self,
        config: PaddleOCRConfig | None = None,
        *,
        predictor: Predictor | None = None,
        package_version: str | None = None,
    ) -> None:
        self.config = config or PaddleOCRConfig()
        if predictor is None:
            package_version = _package_version("paddleocr")
            paddle_version = _package_version("paddlepaddle")
            paddlex_version = _package_version("paddlex")
            if _major(package_version) != 3 or _major(paddle_version) != 3:
                raise RuntimeError(
                    "TRACE-C Module 4 requires PaddleOCR 3.x and PaddlePaddle 3.x"
                )
            try:
                module = importlib.import_module("paddleocr")
                predictor = _PaddleRuntime(module, self.config)
            except (ImportError, OSError) as error:
                raise RuntimeError(
                    "PaddleOCR could not be initialized; verify requirements-ocr.txt "
                    "and the selected inference device. If the home directory is not "
                    "writable, set PADDLE_PDX_CACHE_HOME to a writable model cache."
                ) from error
        elif package_version is None:
            package_version = "test-double"
            paddle_version = "test-double"
            paddlex_version = "test-double"
        else:
            paddle_version = "test-double"
            paddlex_version = "test-double"
        self.predictor = predictor
        self.engine_version = package_version
        self.runtime_versions = {
            "paddleocr": package_version,
            "paddlepaddle": paddle_version,
            "paddlex": paddlex_version,
        }

    def process_page(
        self,
        image_path: Path,
        render: RenderMetadata,
        context: OCRPageContext,
    ) -> OCRPageResult:
        warnings: list[str] = []
        try:
            self._validate_inputs(image_path, render, context)
            if not render.is_usable:
                return self._result(
                    context,
                    OCRPageStatus.REVIEW_REQUIRED,
                    warnings=("RENDER_NOT_USABLE",),
                )
            tokens = self._predict_tokens(
                image_path,
                render,
                context,
                warnings,
                pixel_width=render.pixel_width,
                pixel_height=render.pixel_height,
            )
            if not tokens:
                warnings.append("NO_TEXT_RECOGNIZED")
                status = OCRPageStatus.REVIEW_REQUIRED
            elif warnings:
                status = OCRPageStatus.PARTIAL
            else:
                status = OCRPageStatus.SUCCEEDED
            return self._result(context, status, tokens=tokens, warnings=tuple(warnings))
        except Exception as error:  # Page isolation boundary.
            return self._result(
                context,
                OCRPageStatus.FAILED,
                warnings=tuple(warnings),
                processing_error=f"{type(error).__name__}: {error}",
            )

    def process_tile(
        self,
        image_path: Path,
        render: RenderMetadata,
        context: OCRPageContext,
        *,
        tile_id: str,
        tile_sha256: str,
        x: int,
        y: int,
        width: int,
        height: int,
        is_blank: bool,
    ) -> OCRPageResult:
        """OCR one crop while preserving coordinates in the original page space."""
        warnings: list[str] = []
        try:
            self._validate_tile_inputs(
                image_path,
                render,
                context,
                tile_id=tile_id,
                tile_sha256=tile_sha256,
                x=x,
                y=y,
                width=width,
                height=height,
            )
            if is_blank:
                return self._result(
                    context,
                    OCRPageStatus.REVIEW_REQUIRED,
                    warnings=("BLANK_TILE",),
                )
            tokens = self._predict_tokens(
                image_path,
                render,
                context,
                warnings,
                pixel_width=width,
                pixel_height=height,
                pixel_offset=(x, y),
                tile_id=tile_id,
            )
            if not tokens:
                warnings.append("NO_TEXT_RECOGNIZED")
                status = OCRPageStatus.REVIEW_REQUIRED
            elif warnings:
                status = OCRPageStatus.PARTIAL
            else:
                status = OCRPageStatus.SUCCEEDED
            return self._result(context, status, tokens=tokens, warnings=tuple(warnings))
        except Exception as error:
            return self._result(
                context,
                OCRPageStatus.FAILED,
                warnings=tuple(warnings),
                processing_error=f"{type(error).__name__}: {error}",
            )

    def _predict_tokens(
        self,
        image_path: Path,
        render: RenderMetadata,
        context: OCRPageContext,
        warnings: list[str],
        *,
        pixel_width: int,
        pixel_height: int,
        pixel_offset: tuple[int, int] = (0, 0),
        tile_id: str | None = None,
    ) -> tuple[OCRToken, ...]:
        raw_results = list(self.predictor.predict(input=str(image_path)))
        if len(raw_results) != 1:
            raise ValueError(
                f"Expected one PaddleOCR result for one image, received {len(raw_results)}"
            )
        return self._tokens_from_payload(
            _plain_result(raw_results[0]),
            render,
            context,
            warnings,
            pixel_width=pixel_width,
            pixel_height=pixel_height,
            pixel_offset=pixel_offset,
            tile_id=tile_id,
        )

    def _validate_inputs(
        self, image_path: Path, render: RenderMetadata, context: OCRPageContext
    ) -> None:
        if not image_path.is_file():
            raise FileNotFoundError(f"Rendered page image is missing: {image_path}")
        if sha256_file(image_path) != render.image_sha256:
            raise ValueError("Rendered page image hash does not match its metadata")
        if context.page_number != render.page_number:
            raise ValueError("OCR context page does not match render metadata")
        if not math.isclose(
            context.page_width_points, render.page_width_points, abs_tol=1e-3
        ) or not math.isclose(
            context.page_height_points, render.page_height_points, abs_tol=1e-3
        ):
            raise ValueError("OCR context dimensions do not match render metadata")

    def _validate_tile_inputs(
        self,
        image_path: Path,
        render: RenderMetadata,
        context: OCRPageContext,
        *,
        tile_id: str,
        tile_sha256: str,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> None:
        if not tile_id.startswith("tile-"):
            raise ValueError("Invalid tile identifier")
        if not image_path.is_file():
            raise FileNotFoundError(f"Tile image is missing: {image_path}")
        if sha256_file(image_path) != tile_sha256:
            raise ValueError("Tile image hash does not match its metadata")
        if x < 0 or y < 0 or width <= 0 or height <= 0:
            raise ValueError("Invalid tile bounds")
        if x + width > render.pixel_width or y + height > render.pixel_height:
            raise ValueError("Tile bounds exceed the rendered page")
        if _png_dimensions(image_path) != (width, height):
            raise ValueError("Tile PNG dimensions do not match its metadata")
        if context.page_number != render.page_number:
            raise ValueError("OCR context page does not match render metadata")
        if not math.isclose(
            context.page_width_points, render.page_width_points, abs_tol=1e-3
        ) or not math.isclose(
            context.page_height_points, render.page_height_points, abs_tol=1e-3
        ):
            raise ValueError("OCR context dimensions do not match render metadata")

    def _tokens_from_payload(
        self,
        payload: Mapping[str, Any],
        render: RenderMetadata,
        context: OCRPageContext,
        warnings: list[str],
        *,
        pixel_width: int,
        pixel_height: int,
        pixel_offset: tuple[int, int] = (0, 0),
        tile_id: str | None = None,
    ) -> tuple[OCRToken, ...]:
        texts = _as_list(payload.get("rec_texts"), "rec_texts")
        scores = _as_list(payload.get("rec_scores"), "rec_scores")
        polygons_raw = _as_list(payload.get("rec_polys"), "rec_polys")
        if not (len(texts) == len(scores) == len(polygons_raw)):
            raise ValueError(
                "PaddleOCR rec_texts, rec_scores, and rec_polys lengths disagree"
            )

        detection_scores: defaultdict[Any, deque[float]] = defaultdict(deque)
        orientations: defaultdict[Any, deque[Any]] = defaultdict(deque)
        dt_polygons = _as_list(payload.get("dt_polys"), "dt_polys")
        confidence_polygons = _as_list(
            payload.get("trace_c_detection_polys", dt_polygons),
            "trace_c_detection_polys",
        )
        dt_scores = _as_list(
            payload.get("trace_c_detection_scores", payload.get("dt_scores")),
            "trace_c_detection_scores",
        )
        raw_orientations = _as_list(
            payload.get("textline_orientation_angles"),
            "textline_orientation_angles",
        )
        if dt_scores and len(dt_scores) != len(confidence_polygons):
            warnings.append("DETECTION_CONFIDENCE_ALIGNMENT_MISSING")
            dt_scores = []
        if texts and not dt_scores:
            warnings.append("DETECTION_CONFIDENCE_NOT_AVAILABLE")
        if raw_orientations and len(raw_orientations) != len(dt_polygons):
            warnings.append("ORIENTATION_ALIGNMENT_MISSING")
            raw_orientations = []
        for index, raw_polygon in enumerate(confidence_polygons):
            try:
                key = _polygon_key(_pixel_polygon(raw_polygon))
            except ValueError:
                continue
            if dt_scores:
                detection_scores[key].append(float(dt_scores[index]))
        for index, raw_polygon in enumerate(dt_polygons):
            try:
                key = _polygon_key(_pixel_polygon(raw_polygon))
            except ValueError:
                continue
            if raw_orientations:
                orientations[key].append(raw_orientations[index])

        tokens = []
        for index, (raw_text, raw_score, raw_polygon) in enumerate(
            zip(texts, scores, polygons_raw)
        ):
            try:
                text = " ".join(str(raw_text).split())
                if not text:
                    warnings.append(f"EMPTY_TEXT_SKIPPED:{index}")
                    continue
                confidence = float(raw_score)
                if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                    raise ValueError("recognition confidence must be between 0 and 1")
                pixel_polygon = _pixel_polygon(raw_polygon)
                clipped = tuple(
                    (
                        min(max(x, 0.0), float(pixel_width)),
                        min(max(y, 0.0), float(pixel_height)),
                    )
                    for x, y in pixel_polygon
                )
                if clipped != pixel_polygon:
                    warnings.append(f"POLYGON_CLIPPED_TO_PAGE:{index}")
                key = _polygon_key(pixel_polygon)
                detection_confidence = (
                    detection_scores[key].popleft() if detection_scores[key] else None
                )
                if dt_scores and detection_confidence is None:
                    warnings.append(f"DETECTION_CONFIDENCE_UNMATCHED:{index}")
                if detection_confidence is not None and (
                    not math.isfinite(detection_confidence)
                    or not 0 <= detection_confidence <= 1
                ):
                    raise ValueError("detection confidence must be between 0 and 1")
                orientation = (
                    _orientation_degrees(orientations[key].popleft())
                    if orientations[key]
                    else None
                )
                page_polygon = tuple(
                    (x + pixel_offset[0], y + pixel_offset[1]) for x, y in clipped
                )
                polygon_pdf = render.transform.pixel_to_pdf_polygon(page_polygon)
                token = OCRToken(
                    token_id=make_ocr_token_id(
                        document_id=context.document_id,
                        page_number=context.page_number,
                        text=text,
                        polygon_pdf=polygon_pdf,
                        engine=self.method,
                    occurrence=index,
                    tile_id=tile_id,
                    ),
                    document_id=context.document_id,
                    document_name=context.document_name,
                    page_number=context.page_number,
                    text=text,
                    polygon_pdf=polygon_pdf,
                    confidence=confidence,
                    engine=self.method,
                    engine_version=self.engine_version,
                    source=OCRSource.OCR,
                    model_name=self.config.model_name,
                    model_version=self.config.ocr_version,
                    detection_confidence=detection_confidence,
                    orientation_degrees=orientation,
                    render_dpi=render.dpi,
                    tile_id=tile_id,
                    line_id=f"line-{index + 1}",
                )
                tokens.append(token)
            except (TypeError, ValueError) as error:
                warnings.append(f"INVALID_RECOGNITION_SKIPPED:{index}:{error}")
        return tuple(tokens)

    def _result(
        self,
        context: OCRPageContext,
        status: OCRPageStatus,
        *,
        tokens: tuple[OCRToken, ...] = (),
        warnings: tuple[str, ...] = (),
        processing_error: str | None = None,
    ) -> OCRPageResult:
        return OCRPageResult(
            context=context,
            status=status,
            engine=self.method,
            engine_version=self.engine_version,
            model_name=self.config.model_name,
            model_version=self.config.ocr_version,
            tokens=tokens,
            warnings=warnings,
            processing_error=processing_error,
        )
