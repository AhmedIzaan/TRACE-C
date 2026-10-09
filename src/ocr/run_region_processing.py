#!/usr/bin/env python3
"""Detect, route, and optionally structure OCR regions for Module 6."""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from .models import OCRPageContext, OCRToken
from .pp_structure_backend import PPStructureBackend, PPStructureConfig
from .regions import (
    LayoutDetection,
    RegionAnalysis,
    RegionConfig,
    RegionSource,
    RegionType,
    TableCell,
    analyze_regions,
    crop_region,
)
from .rendering import sha256_file
from .run_paddleocr import hash_directory, load_render


REGION_RESULT_SCHEMA = "TRACE_C_REGION_PROCESSING_V1"


@dataclass(frozen=True)
class ProcessedRegionPage:
    input_record: dict[str, Any]
    context: OCRPageContext
    analysis: RegionAnalysis
    structure_layout: tuple[LayoutDetection, ...] = ()
    status: str = "SUCCEEDED"
    processing_error: str | None = None


def _atomic_write(path: Path, content: str) -> None:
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


def _prepare_output(output_dir: Path, overwrite: bool) -> None:
    expected = {
        "region_page_results.jsonl",
        "ocr_regions.jsonl",
        "region_tokens.jsonl",
        "table_cells.jsonl",
        "region_run.json",
    }
    if output_dir.exists() and any(output_dir.iterdir()):
        if not overwrite:
            raise ValueError(
                f"Output directory is not empty: {output_dir}; use --overwrite intentionally"
            )
        unexpected = [path.name for path in output_dir.iterdir() if path.name not in expected]
        if unexpected:
            raise ValueError(
                "Refusing to overwrite a directory containing unrelated entries: "
                f"{sorted(unexpected)}"
            )
        for filename in expected:
            (output_dir / filename).unlink(missing_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)


def load_page_records(path: Path) -> list[dict[str, Any]]:
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError("OCR page-results file is empty")
    keys = []
    for record in records:
        context = record.get("context")
        if not isinstance(context, dict):
            continue
        document_id = context.get("document_id")
        page_number = context.get("page_number")
        if (
            isinstance(document_id, str)
            and document_id.strip()
            and isinstance(page_number, int)
            and not isinstance(page_number, bool)
            and page_number > 0
        ):
            keys.append((document_id, page_number))
    duplicates = sorted(key for key, count in Counter(keys).items() if count > 1)
    if duplicates:
        raise ValueError(f"OCR page-results file contains duplicate pages: {duplicates}")
    return records


def analyze_page_records(
    records: list[dict[str, Any]], config: RegionConfig
) -> list[ProcessedRegionPage]:
    pages: list[ProcessedRegionPage] = []
    for record in records:
        try:
            context = OCRPageContext.from_dict(record["context"])
            tokens = tuple(OCRToken.from_dict(value) for value in record.get("tokens", []))
            detections = tuple(LayoutDetection(d['label'], tuple(tuple(p) for p in d['polygon_pdf']),
                                                d.get('confidence'), RegionSource(d.get('source', 'PP_STRUCTURE_LAYOUT')))
                               for d in record.get('layout_detections', []))
            analysis = analyze_regions(context, tokens, config=config, layout_detections=detections)
            input_status = str(record.get("status") or "SUCCEEDED")
            if input_status == "FAILED":
                status = "FAILED"
                processing_error = str(
                    record.get("processing_error") or "Upstream OCR page failed"
                )
            elif not tokens:
                status = "REVIEW_REQUIRED"
                processing_error = None
            elif input_status in {"PARTIAL", "REVIEW_REQUIRED"}:
                status = input_status
                processing_error = None
            else:
                status = "SUCCEEDED"
                processing_error = None
            pages.append(
                ProcessedRegionPage(
                    record,
                    context,
                    analysis,
                    status=status,
                    processing_error=processing_error,
                )
            )
        except Exception as error:
            context = OCRPageContext(
                document_id=_fallback_context_value(
                    record, "document_id", "unknown-document"
                ),
                document_name=_fallback_context_value(
                    record, "document_name", "unknown.pdf"
                ),
                page_number=1,
                page_width_points=1.0,
                page_height_points=1.0,
                document_type=_fallback_context_value(
                    record, "document_type", "UNKNOWN"
                ),
            )
            pages.append(
                ProcessedRegionPage(
                    record,
                    context,
                    RegionAnalysis((), (), warnings=("REGION_ANALYSIS_FAILED",)),
                    status="FAILED",
                    processing_error=f"{type(error).__name__}: {error}",
                )
            )
    return pages


def _fallback_context_value(
    record: dict[str, Any], field: str, fallback: str
) -> str:
    context = record.get("context")
    if not isinstance(context, dict):
        return fallback
    value = context.get(field)
    return str(value) if value else fallback


def enrich_table_regions(
    pages: list[ProcessedRegionPage],
    *,
    backend: PPStructureBackend,
    render_records: dict[str, dict[str, Any]],
    workspace: Path,
    crop_cache: Path,
    progress: bool = False,
    max_crop_pixels: int = 16_000_000,
) -> list[ProcessedRegionPage]:
    enriched: list[ProcessedRegionPage] = []
    for page in pages:
        table_regions = [
            region
            for region in page.analysis.regions
            if region.region_type == RegionType.TABLE_OR_SCHEDULE
        ]
        if page.status == "FAILED" or not table_regions:
            enriched.append(page)
            continue
        try:
            render_id = str(page.input_record.get("render_id") or "")
            if render_id not in render_records:
                raise ValueError(
                    f"No Module 3 render record found for region page {render_id!r}"
                )
            render_record = render_records[render_id]
            render_image, render = load_render(render_record, workspace)
            structure_tokens: list[OCRToken] = []
            table_cells: list[TableCell] = []
            layout: list[LayoutDetection] = []
            warnings = list(page.analysis.warnings)
            for index, region in enumerate(table_regions, start=1):
                xs = [p[0] for p in region.polygon_pdf]
                ys = [p[1] for p in region.polygon_pdf]
                pixels = ((math.ceil(max(xs) * render.pixels_per_point_x)
                           - math.floor(min(xs) * render.pixels_per_point_x))
                          * (math.ceil(max(ys) * render.pixels_per_point_y)
                             - math.floor(min(ys) * render.pixels_per_point_y)))
                if pixels > max_crop_pixels:
                    warnings.append(f'PP_STRUCTURE_REGION_BUDGET_EXCEEDED:{region.region_id}')
                    continue
                if progress:
                    print(
                        f"PP-StructureV3 table region {index}/{len(table_regions)}: "
                        f"{region.region_id}",
                        flush=True,
                    )
                crop = crop_region(
                    render_image,
                    render,
                    region,
                    crop_cache / render.render_id,
                )
                try:
                    result = backend.process_table_region(
                        crop.image_path,
                        image_sha256=crop.image_sha256,
                        crop_offset=(crop.x, crop.y),
                        crop_size=(crop.width, crop.height),
                        render=render,
                        context=page.context,
                        region=region,
                    )
                    structure_tokens.extend(result.tokens)
                    table_cells.extend(result.table_cells)
                    layout.extend(result.layout_detections)
                    warnings.extend(
                        f"{region.region_id}:{warning}" for warning in result.warnings
                    )
                except Exception as error:
                    warnings.append(
                        f"PP_STRUCTURE_REGION_FAILED:{region.region_id}:"
                        f"{type(error).__name__}:{error}"
                    )
            status = "PARTIAL" if len(warnings) > len(page.analysis.warnings) else page.status
            enriched.append(
                ProcessedRegionPage(
                    page.input_record,
                    page.context,
                    RegionAnalysis(
                        page.analysis.regions,
                        page.analysis.tokens + tuple(structure_tokens),
                        tuple(table_cells),
                        tuple(warnings),
                    ),
                    tuple(layout),
                    status=status,
                )
            )
        except Exception as error:
            enriched.append(
                ProcessedRegionPage(
                    page.input_record,
                    page.context,
                    RegionAnalysis(
                        page.analysis.regions,
                        page.analysis.tokens,
                        page.analysis.table_cells,
                        page.analysis.warnings
                        + (f"PP_STRUCTURE_PAGE_FAILED:{type(error).__name__}:{error}",),
                    ),
                    status="PARTIAL",
                )
            )
    return enriched


def load_render_records(path: Path) -> dict[str, dict[str, Any]]:
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    result = {record["render_id"]: record for record in records}
    if len(result) != len(records):
        raise ValueError("Render manifest contains duplicate render IDs")
    return result


def enrich_ruled_regions(pages, *, render_records, workspace, crop_cache,
                         progress=False, max_crop_pixels=4_000_000):
    """Attach detected cell topology to existing readings; no new OCR inference."""
    from .ruled_tables import assign_ruled_cells
    enriched = []
    for page in pages:
        regions = [r for r in page.analysis.regions if r.region_type == RegionType.TABLE_OR_SCHEDULE]
        if page.status == 'FAILED' or not regions:
            enriched.append(page)
            continue
        tokens = {t.token_id: t for t in page.analysis.tokens}
        cells = list(page.analysis.table_cells)
        warnings = list(page.analysis.warnings)
        for region in regions:
            try:
                render_image, render = load_render(render_records[str(page.input_record.get('render_id') or '')], workspace)
                xs, ys = zip(*region.polygon_pdf)
                pixels = ((math.ceil(max(xs)*render.pixels_per_point_x)-math.floor(min(xs)*render.pixels_per_point_x))
                          * (math.ceil(max(ys)*render.pixels_per_point_y)-math.floor(min(ys)*render.pixels_per_point_y)))
                if pixels > max_crop_pixels:
                    raise ValueError('Ruled region exceeds pixel budget')
                if progress:
                    print(f'Detected ruled-grid region: {region.region_id}', flush=True)
                crop = crop_region(render_image, render, region, crop_cache / render.render_id)
                readings = tuple(t for t in tokens.values() if t.region_id == region.region_id)
                updated, detected, notes = assign_ruled_cells(crop.image_path, readings, render.transform, region,
                    pixel_offset=(crop.x, crop.y), max_pixels=max_crop_pixels)
                tokens.update({t.token_id: t for t in updated})
                cells.extend(detected)
                warnings.extend(f'{region.region_id}:{note}' for note in notes)
            except Exception as error:
                warnings.append(f'RULED_TABLE_REGION_FAILED:{region.region_id}:{type(error).__name__}:{error}')
        enriched.append(replace(page, analysis=replace(page.analysis, tokens=tuple(tokens.values()),
                                                     table_cells=tuple(cells), warnings=tuple(warnings)),
                                status='PARTIAL' if len(warnings)>len(page.analysis.warnings) else page.status))
    return enriched


def write_outputs(
    pages: list[ProcessedRegionPage],
    output_dir: Path,
    *,
    input_pages: Path,
    region_config: RegionConfig,
    structure_backend: PPStructureBackend | None = None,
    render_manifest: Path | None = None,
    model_artifacts: dict[str, str] | None = None,
    ruled_tables_enabled: bool = False,
) -> dict[str, Path]:
    page_records: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []
    tokens: list[dict[str, Any]] = []
    cells: list[dict[str, Any]] = []
    for page in pages:
        page_regions = [region.to_dict() for region in page.analysis.regions]
        page_tokens = [token.to_dict() for token in page.analysis.tokens]
        page_cells = [cell.to_dict() for cell in page.analysis.table_cells]
        regions.extend(page_regions)
        tokens.extend(page_tokens)
        cells.extend(page_cells)
        page_records.append(
            {
                "context": asdict(page.context),
                "status": page.status,
                "processing_error": page.processing_error,
                "render_id": page.input_record.get("render_id"),
                "region_count": len(page_regions),
                "token_count": len(page_tokens),
                "table_cell_count": len(page_cells),
                "warnings": list(page.analysis.warnings),
                "structure_layout_detections": [
                    {
                        "label": detection.label,
                        "polygon_pdf": [list(point) for point in detection.polygon_pdf],
                        "confidence": detection.confidence,
                    }
                    for detection in page.structure_layout
                ],
            }
        )
    statuses = Counter(record["status"] for record in page_records)
    routes = Counter(record["route"] for record in regions)
    summary = {
        "schema_version": 1,
        "result_schema": REGION_RESULT_SCHEMA,
        "input_page_results_sha256": sha256_file(input_pages),
        "render_manifest_sha256": sha256_file(render_manifest) if render_manifest else None,
        "region_config_id": region_config.config_id,
        "region_config": asdict(region_config),
        "pp_structure_enabled": structure_backend is not None,
        "ruled_tables_enabled": ruled_tables_enabled,
        "pp_structure_config_id": (
            structure_backend.config.config_id if structure_backend else None
        ),
        "pp_structure_config": (
            asdict(structure_backend.config) if structure_backend else None
        ),
        "pp_structure_engine_version": (
            structure_backend.engine_version if structure_backend else None
        ),
        "runtime_versions": (
            structure_backend.runtime_versions if structure_backend else {}
        ),
        "required_packages": (
            list(structure_backend.required_packages) if structure_backend else []
        ),
        "model_artifact_sha256": model_artifacts or {},
        "page_count": len(page_records),
        "region_count": len(regions),
        "token_count": len(tokens),
        "table_cell_count": len(cells),
        "status_counts": dict(sorted(statuses.items())),
        "route_counts": dict(sorted(routes.items())),
    }
    paths = {
        "pages": output_dir / "region_page_results.jsonl",
        "regions": output_dir / "ocr_regions.jsonl",
        "tokens": output_dir / "region_tokens.jsonl",
        "cells": output_dir / "table_cells.jsonl",
        "summary": output_dir / "region_run.json",
    }
    for key, records in (
        ("pages", page_records),
        ("regions", regions),
        ("tokens", tokens),
        ("cells", cells),
    ):
        _atomic_write(
            paths[key],
            "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
        )
    _atomic_write(paths["summary"], json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return paths


def _model_hashes(model_cache: Path, config: PPStructureConfig) -> dict[str, str]:
    names = [
        value
        for key, value in asdict(config).items()
        if key.endswith("model_name")
    ]
    root = model_cache / "official_models"
    return {
        name: hash_directory(root / name)
        for name in names
        if (root / name).is_dir()
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ocr-pages", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--render-manifest", type=Path)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--region-cache", type=Path, default=Path("outputs/ocr_region_cache"))
    parser.add_argument("--model-cache", type=Path, default=Path("outputs/paddlex_cache"))
    parser.add_argument("--enable-pp-structure", action="store_true")
    parser.add_argument("--enable-ruled-tables", action="store_true", help="Detect visible closed cells without new OCR/table models")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--enable-mkldnn", action="store_true")
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.enable_pp_structure and args.enable_ruled_tables:
        raise ValueError('Choose only one table backend')
    if (args.enable_pp_structure or args.enable_ruled_tables) and args.render_manifest is None:
        raise ValueError('Table processing requires --render-manifest')
    _prepare_output(args.output, args.overwrite)
    region_config = RegionConfig()
    records = load_page_records(args.ocr_pages)
    pages = analyze_page_records(records, region_config)
    backend = None
    model_artifacts: dict[str, str] = {}
    if args.enable_pp_structure and any(
        region.region_type == RegionType.TABLE_OR_SCHEDULE
        for page in pages
        for region in page.analysis.regions
    ):
        os.environ["PADDLE_PDX_CACHE_HOME"] = str(args.model_cache.resolve())
        backend = PPStructureBackend(
            PPStructureConfig(
                device=args.device,
                enable_mkldnn=args.enable_mkldnn,
                cpu_threads=args.cpu_threads,
            )
        )
        pages = enrich_table_regions(
            pages,
            backend=backend,
            render_records=load_render_records(args.render_manifest),
            workspace=args.workspace,
            crop_cache=args.region_cache,
            progress=True,
        )
        model_artifacts = _model_hashes(args.model_cache.resolve(), backend.config)
    elif args.enable_ruled_tables:
        pages = enrich_ruled_regions(pages, render_records=load_render_records(args.render_manifest),
                                     workspace=args.workspace, crop_cache=args.region_cache, progress=True)
    elif any(
        region.region_type == RegionType.TABLE_OR_SCHEDULE
        for page in pages
        for region in page.analysis.regions
    ):
        pages = [
            replace(
                page,
                analysis=replace(
                    page.analysis,
                    warnings=page.analysis.warnings + ("TABLE_STRUCTURE_NOT_ENABLED",),
                ),
                status="PARTIAL" if page.status == "SUCCEEDED" else page.status,
            )
            if any(
                region.region_type == RegionType.TABLE_OR_SCHEDULE
                for region in page.analysis.regions
            )
            else page
            for page in pages
        ]
    paths = write_outputs(
        pages,
        args.output,
        input_pages=args.ocr_pages,
        region_config=region_config,
        structure_backend=backend,
        render_manifest=args.render_manifest,
        model_artifacts=model_artifacts,
        ruled_tables_enabled=args.enable_ruled_tables,
    )
    failed = sum(page.status == "FAILED" for page in pages)
    print(
        f"Region processing completed {len(pages)} page(s), "
        f"{sum(len(page.analysis.regions) for page in pages)} region(s), "
        f"{sum(len(page.analysis.table_cells) for page in pages)} table cell(s); "
        f"failed_pages={failed}; summary={paths['summary']}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
