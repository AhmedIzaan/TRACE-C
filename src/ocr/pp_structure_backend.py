"""Selective PP-StructureV3 adapter for TRACE-C table regions."""
from __future__ import annotations

import hashlib
import importlib
import json
import math
import struct
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Mapping, Protocol

from .models import OCRPageContext, OCRSource, OCRToken, make_ocr_token_id
from .paddle_backend import (
    PADDLEOCR_PACKAGE_SPEC,
    PADDLEPADDLE_PACKAGE_SPEC,
    PADDLEX_PACKAGE_SPEC,
)
from .regions import (
    DocumentRegion,
    LayoutDetection,
    RegionType,
    TableCell,
)
from .rendering import RenderMetadata, sha256_file


class StructurePredictor(Protocol):
    def predict(self, input: str, **kwargs: Any) -> Any:
        """Return one PP-StructureV3 result for a region crop."""


@dataclass(frozen=True)
class PPStructureConfig:
    pipeline_name: str = "PP-StructureV3"
    layout_detection_model_name: str = "PP-DocLayout_plus-L"
    text_detection_model_name: str = "PP-OCRv5_server_det"
    text_recognition_model_name: str = "PP-OCRv5_server_rec"
    table_classification_model_name: str = "PP-LCNet_x1_0_table_cls"
    wired_table_structure_model_name: str = "SLANeXt_wired"
    wireless_table_structure_model_name: str = "SLANet_plus"
    wired_table_cells_model_name: str = "RT-DETR-L_wired_table_cell_det"
    wireless_table_cells_model_name: str = "RT-DETR-L_wireless_table_cell_det"
    table_orientation_model_name: str = "PP-LCNet_x1_0_doc_ori"
    textline_orientation_model_name: str = "PP-LCNet_x1_0_textline_ori"
    device: str = "cpu"
    enable_mkldnn: bool = False
    cpu_threads: int = 4

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if isinstance(value, str) and not value.strip():
                raise ValueError(f"{key} cannot be empty")
        if self.cpu_threads <= 0:
            raise ValueError("cpu_threads must be positive")

    @property
    def config_id(self) -> str:
        canonical = json.dumps(
            asdict(self), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return "ppstructure-config-" + hashlib.sha256(canonical).hexdigest()[:20]

    @property
    def model_name(self) -> str:
        return "+".join(
            (
                self.layout_detection_model_name,
                self.text_detection_model_name,
                self.text_recognition_model_name,
                self.table_classification_model_name,
                self.wired_table_structure_model_name,
                self.wireless_table_structure_model_name,
                self.wired_table_cells_model_name,
                self.wireless_table_cells_model_name,
                self.table_orientation_model_name,
                self.textline_orientation_model_name,
            )
        )

    def predictor_kwargs(self) -> dict[str, Any]:
        return {
            "layout_detection_model_name": self.layout_detection_model_name,
            "text_detection_model_name": self.text_detection_model_name,
            "text_recognition_model_name": self.text_recognition_model_name,
            "table_classification_model_name": self.table_classification_model_name,
            "wired_table_structure_recognition_model_name": self.wired_table_structure_model_name,
            "wireless_table_structure_recognition_model_name": self.wireless_table_structure_model_name,
            "wired_table_cells_detection_model_name": self.wired_table_cells_model_name,
            "wireless_table_cells_detection_model_name": self.wireless_table_cells_model_name,
            "table_orientation_classify_model_name": self.table_orientation_model_name,
            "textline_orientation_model_name": self.textline_orientation_model_name,
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": True,
            "use_seal_recognition": False,
            "use_table_recognition": True,
            "use_formula_recognition": False,
            "use_chart_recognition": False,
            "use_region_detection": False,
            "device": self.device,
            "enable_mkldnn": self.enable_mkldnn,
            "cpu_threads": self.cpu_threads,
        }


@dataclass(frozen=True)
class StructureRegionResult:
    layout_detections: tuple[LayoutDetection, ...]
    tokens: tuple[OCRToken, ...]
    table_cells: tuple[TableCell, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class _HTMLCell:
    row: int
    column: int
    row_span: int
    column_span: int
    text: str


class _TableHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cells: list[_HTMLCell] = []
        self.row = -1
        self.column = 0
        self.occupied: set[tuple[int, int]] = set()
        self.current: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.casefold()
        if tag == "tr":
            self.row += 1
            self.column = 0
        elif tag in {"td", "th"}:
            if self.row < 0:
                self.row = 0
            while (self.row, self.column) in self.occupied:
                self.column += 1
            attributes = dict(attrs)
            row_span = _positive_span(attributes.get("rowspan"))
            column_span = _positive_span(attributes.get("colspan"))
            self.current = {
                "row": self.row,
                "column": self.column,
                "row_span": row_span,
                "column_span": column_span,
                "text": [],
            }
            for row in range(self.row, self.row + row_span):
                for column in range(self.column, self.column + column_span):
                    self.occupied.add((row, column))

    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.current["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() not in {"td", "th"} or self.current is None:
            return
        self.cells.append(
            _HTMLCell(
                row=self.current["row"],
                column=self.current["column"],
                row_span=self.current["row_span"],
                column_span=self.current["column_span"],
                text=" ".join("".join(self.current["text"]).split()),
            )
        )
        self.column += self.current["column_span"]
        self.current = None


def _positive_span(value: str | None) -> int:
    try:
        parsed = int(value or 1)
    except ValueError:
        return 1
    return max(1, parsed)


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError as error:
        raise RuntimeError(
            "PP-StructureV3 is optional. Install requirements-ocr.txt before enabling it."
        ) from error


def _plain_result(result: Any) -> Mapping[str, Any]:
    if isinstance(result, Mapping):
        payload = result
    else:
        payload = getattr(result, "json", None)
        if callable(payload):
            payload = payload()
    if not isinstance(payload, Mapping):
        raise ValueError("PP-StructureV3 returned an unsupported result object")
    if "res" in payload:
        payload = payload["res"]
    if not isinstance(payload, Mapping):
        raise ValueError("PP-StructureV3 result field 'res' must be an object")
    return payload


def _list(value: Any, field: str) -> list[Any]:
    if value is None:
        return []
    if hasattr(value, "tolist"):
        value = value.tolist()
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"PP-StructureV3 field {field} must be an array")
    return list(value)


def _rect(value: Any, field: str) -> tuple[float, float, float, float]:
    values = _list(value, field)
    if len(values) != 4:
        raise ValueError(f"{field} must contain x1, y1, x2, y2")
    x1, y1, x2, y2 = (float(item) for item in values)
    if not all(math.isfinite(item) for item in (x1, y1, x2, y2)) or x2 <= x1 or y2 <= y1:
        raise ValueError(f"{field} must be a finite positive rectangle")
    return x1, y1, x2, y2


def _polygon_from_rect(box: tuple[float, float, float, float]):
    x1, y1, x2, y2 = box
    return ((x1, y1), (x2, y1), (x2, y2), (x1, y2))


def _stable_id(prefix: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return prefix + hashlib.sha256(canonical).hexdigest()[:20]


class _PPStructureRuntime:
    def __init__(self, config: PPStructureConfig) -> None:
        module = importlib.import_module("paddleocr")
        self.pipeline = module.PPStructureV3(**config.predictor_kwargs())

    def predict(self, input: str, **kwargs: Any) -> Any:
        return self.pipeline.predict(input=input, **kwargs)


class PPStructureBackend:
    method = "ocr_pp_structurev3"

    def __init__(
        self,
        config: PPStructureConfig | None = None,
        *,
        predictor: StructurePredictor | None = None,
        package_version: str | None = None,
    ) -> None:
        self.config = config or PPStructureConfig()
        if predictor is None:
            package_version = _package_version("paddleocr")
            paddle_version = _package_version("paddlepaddle")
            paddlex_version = _package_version("paddlex")
            predictor = _PPStructureRuntime(self.config)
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
        self.required_packages = (
            PADDLEOCR_PACKAGE_SPEC,
            PADDLEPADDLE_PACKAGE_SPEC,
            PADDLEX_PACKAGE_SPEC,
        )

    def process_table_region(
        self,
        image_path: Path,
        *,
        image_sha256: str,
        crop_offset: tuple[int, int],
        crop_size: tuple[int, int],
        render: RenderMetadata,
        context: OCRPageContext,
        region: DocumentRegion,
    ) -> StructureRegionResult:
        if region.region_type != RegionType.TABLE_OR_SCHEDULE:
            raise ValueError("PP-StructureV3 table routing requires a table region")
        if region.document_id != context.document_id or region.page_number != context.page_number:
            raise ValueError("Table region provenance does not match the OCR page")
        if render.page_number != context.page_number or not math.isclose(
            render.page_width_points, context.page_width_points, abs_tol=1e-3
        ) or not math.isclose(
            render.page_height_points, context.page_height_points, abs_tol=1e-3
        ):
            raise ValueError("Render metadata does not match the OCR page context")
        if not image_path.is_file() or sha256_file(image_path) != image_sha256:
            raise ValueError("Region crop is missing or its hash does not match")
        if _png_dimensions(image_path) != crop_size:
            raise ValueError("Region crop dimensions do not match metadata")
        if crop_offset[0] < 0 or crop_offset[1] < 0:
            raise ValueError("Region crop offset cannot be negative")
        if crop_offset[0] + crop_size[0] > render.pixel_width or crop_offset[1] + crop_size[1] > render.pixel_height:
            raise ValueError("Region crop exceeds the rendered page")
        raw = list(
            self.predictor.predict(
                input=str(image_path),
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=True,
                use_seal_recognition=False,
                use_table_recognition=True,
                use_formula_recognition=False,
                use_chart_recognition=False,
                use_region_detection=False,
            )
        )
        if len(raw) != 1:
            raise ValueError(f"Expected one PP-StructureV3 result, received {len(raw)}")
        return self._convert(
            _plain_result(raw[0]), crop_offset, render, context, region
        )

    def _convert(
        self,
        payload: Mapping[str, Any],
        offset: tuple[int, int],
        render: RenderMetadata,
        context: OCRPageContext,
        region: DocumentRegion,
    ) -> StructureRegionResult:
        warnings: list[str] = []
        layout_detections: list[LayoutDetection] = []
        layout = payload.get("layout_det_res") or {}
        for index, box_info in enumerate(_list(layout.get("boxes"), "layout_det_res.boxes")):
            try:
                box = _rect(box_info.get("coordinate"), "layout coordinate")
                polygon = _to_page_polygon(box, offset, render)
                score = box_info.get("score")
                layout_detections.append(
                    LayoutDetection(
                        label=str(box_info.get("label") or "unknown"),
                        polygon_pdf=polygon,
                        confidence=float(score) if score is not None else None,
                    )
                )
            except (AttributeError, TypeError, ValueError) as error:
                warnings.append(f"INVALID_LAYOUT_BLOCK_SKIPPED:{index}:{error}")

        tokens: list[OCRToken] = []
        cells: list[TableCell] = []
        tables = _list(payload.get("table_res_list"), "table_res_list")
        if not tables:
            warnings.append("NO_TABLE_RECOGNIZED")
        for table_index, table in enumerate(tables):
            try:
                table_id = _stable_id(
                    "table-",
                    {
                        "region_id": region.region_id,
                        "table_index": table_index,
                        "html": str(table.get("pred_html") or ""),
                    },
                )
                parser = _TableHTMLParser()
                parser.feed(str(table.get("pred_html") or ""))
                cell_boxes = _list(table.get("cell_box_list"), "cell_box_list")
                if len(parser.cells) != len(cell_boxes):
                    warnings.append(
                        f"TABLE_CELL_HTML_BOX_COUNT_MISMATCH:{table_index}:"
                        f"{len(parser.cells)}:{len(cell_boxes)}"
                    )
                descriptors = parser.cells[: len(cell_boxes)]
                boxes = [
                    _rect(value, f"cell_box_list[{cell_index}]")
                    for cell_index, value in enumerate(cell_boxes[: len(descriptors)])
                ]
                ocr = table.get("table_ocr_pred") or {}
                rec_texts = _list(ocr.get("rec_texts"), "table_ocr_pred.rec_texts")
                rec_scores = _list(ocr.get("rec_scores"), "table_ocr_pred.rec_scores")
                rec_boxes = _list(ocr.get("rec_boxes"), "table_ocr_pred.rec_boxes")
                if not (len(rec_texts) == len(rec_scores) == len(rec_boxes)):
                    warnings.append(f"TABLE_OCR_ALIGNMENT_MISSING:{table_index}")
                    rec_texts, rec_scores, rec_boxes = [], [], []

                cell_token_ids: dict[int, list[str]] = {
                    index: [] for index in range(len(descriptors))
                }
                for ocr_index, (text_value, score_value, box_value) in enumerate(
                    zip(rec_texts, rec_scores, rec_boxes)
                ):
                    try:
                        text = " ".join(str(text_value).split())
                        score = float(score_value)
                        box = _rect(box_value, f"rec_boxes[{ocr_index}]")
                        if not text or not math.isfinite(score) or not 0 <= score <= 1:
                            raise ValueError("invalid table OCR text or confidence")
                        center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
                        cell_index = next(
                            (
                                index
                                for index, cell_box in enumerate(boxes)
                                if cell_box[0] <= center[0] <= cell_box[2]
                                and cell_box[1] <= center[1] <= cell_box[3]
                            ),
                            None,
                        )
                        if cell_index is None:
                            warnings.append(f"TABLE_OCR_OUTSIDE_CELL:{table_index}:{ocr_index}")
                            continue
                        descriptor = descriptors[cell_index]
                        polygon = _to_page_polygon(box, offset, render)
                        token_id = make_ocr_token_id(
                            document_id=context.document_id,
                            page_number=context.page_number,
                            text=text,
                            polygon_pdf=polygon,
                            engine=self.method,
                            occurrence=len(tokens),
                        )
                        token = OCRToken(
                            token_id=token_id,
                            document_id=context.document_id,
                            document_name=context.document_name,
                            page_number=context.page_number,
                            text=text,
                            polygon_pdf=polygon,
                            confidence=score,
                            engine=self.method,
                            engine_version=self.engine_version,
                            source=OCRSource.OCR,
                            model_name=self.config.model_name,
                            model_version=self.config.pipeline_name,
                            render_dpi=render.dpi,
                            region_id=region.region_id,
                            region_type=region.region_type.value,
                            region_polygon_pdf=region.polygon_pdf,
                            table_id=table_id,
                            table_row_index=descriptor.row,
                            table_column_index=descriptor.column,
                            table_row_span=descriptor.row_span,
                            table_column_span=descriptor.column_span,
                            line_id=f"table-{table_index}-ocr-{ocr_index}",
                        )
                        tokens.append(token)
                        cell_token_ids[cell_index].append(token_id)
                    except (TypeError, ValueError) as error:
                        warnings.append(
                            f"INVALID_TABLE_OCR_SKIPPED:{table_index}:{ocr_index}:{error}"
                        )

                for cell_index, (descriptor, box) in enumerate(zip(descriptors, boxes)):
                    polygon = _to_page_polygon(box, offset, render)
                    cell_id = _stable_id(
                        "cell-",
                        {
                            "table_id": table_id,
                            "row": descriptor.row,
                            "column": descriptor.column,
                            "polygon": [[round(x, 3), round(y, 3)] for x, y in polygon],
                        },
                    )
                    cells.append(
                        TableCell(
                            cell_id=cell_id,
                            table_id=table_id,
                            region_id=region.region_id,
                            document_id=context.document_id,
                            page_number=context.page_number,
                            row_index=descriptor.row,
                            column_index=descriptor.column,
                            row_span=descriptor.row_span,
                            column_span=descriptor.column_span,
                            text=descriptor.text,
                            polygon_pdf=polygon,
                            token_ids=tuple(cell_token_ids[cell_index]),
                        )
                    )
            except (AttributeError, TypeError, ValueError) as error:
                warnings.append(f"INVALID_TABLE_SKIPPED:{table_index}:{error}")
        return StructureRegionResult(
            tuple(layout_detections), tuple(tokens), tuple(cells), tuple(warnings)
        )


def _to_page_polygon(
    box: tuple[float, float, float, float],
    offset: tuple[int, int],
    render: RenderMetadata,
):
    local = _polygon_from_rect(box)
    page_pixels = tuple((x + offset[0], y + offset[1]) for x, y in local)
    return render.transform.pixel_to_pdf_polygon(page_pixels)


def _png_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as source:
        header = source.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("PP-StructureV3 input must be a valid PNG")
    return struct.unpack(">II", header[16:24])
