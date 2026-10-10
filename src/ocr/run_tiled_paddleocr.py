#!/usr/bin/env python3
"""Run PaddleOCR on overlapping tiles from deterministic Module 3 renders."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Callable

from .models import OCRPageContext, OCRPageResult, OCRPageStatus
from .paddle_backend import (
    PADDLEOCR_PACKAGE_SPEC,
    PADDLEPADDLE_PACKAGE_SPEC,
    PADDLEX_PACKAGE_SPEC,
    PaddleOCRBackend,
    PaddleOCRConfig,
)
from .rendering import sha256_file
from .checkpoints import Checkpoints, CheckpointError, TileCheckpointSession
from .run_paddleocr import context_from_render, load_render, model_artifact_hashes
from .tiling import (
    DeduplicationResult,
    TileConfig,
    TileMetadata,
    build_tiles,
    deduplicate_tokens,
)


TILED_RESULT_SCHEMA = "TRACE_C_TILED_PADDLEOCR_V1"


@dataclass(frozen=True)
class TiledOCRPage:
    render_record: dict[str, Any]
    result: OCRPageResult
    tiles: tuple[tuple[TileMetadata, OCRPageResult], ...]
    duplicate_groups: tuple[tuple[str, ...], ...]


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
        "tiled_page_results.jsonl",
        "tiled_tokens.jsonl",
        "tile_results.jsonl",
        "tiled_run.json",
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


def _page_result(
    backend: PaddleOCRBackend,
    context: Any,
    tile_results: list[tuple[TileMetadata, OCRPageResult]],
    deduplicated: DeduplicationResult,
) -> OCRPageResult:
    failed = [(tile, result) for tile, result in tile_results if result.status == OCRPageStatus.FAILED]
    partial = [(tile, result) for tile, result in tile_results if result.status == OCRPageStatus.PARTIAL]
    nonblank = [
        (tile, result)
        for tile, result in tile_results
        if "BLANK_TILE" not in result.warnings
    ]
    warnings = [
        f"TILE_FAILED:{tile.tile_id}:{result.processing_error}"
        for tile, result in failed
    ]
    warnings.extend(
        f"TILE_WARNING:{tile.tile_id}:{warning}"
        for tile, result in partial
        for warning in result.warnings
    )
    if any(t.reading_warnings for t in deduplicated.tokens):
        warnings.append('UNRESOLVED_TILE_SEAM')
    if deduplicated.tokens:
        status = OCRPageStatus.PARTIAL if failed or partial or warnings else OCRPageStatus.SUCCEEDED
        processing_error = None
    elif nonblank and len(failed) == len(nonblank):
        status = OCRPageStatus.FAILED
        processing_error = "Every nonblank tile failed OCR"
    else:
        status = OCRPageStatus.REVIEW_REQUIRED
        processing_error = None
        warnings.append("NO_TEXT_RECOGNIZED_ACROSS_TILES")
    return OCRPageResult(
        context=context,
        status=status,
        engine=backend.method,
        engine_version=backend.engine_version,
        model_name=backend.config.model_name,
        model_version=backend.config.ocr_version,
        tokens=deduplicated.tokens,
        warnings=tuple(warnings),
        processing_error=processing_error,
    )


def run_tiled_manifest(
    render_manifest: Path,
    *,
    workspace: Path,
    tile_cache: Path,
    backend: PaddleOCRBackend,
    tile_config: TileConfig,
    selected_render_ids: set[str] | None = None,
    progress: Callable[[int, int, TileMetadata], None] | None = None,
    selected_boxes_pdf: list[list[float]] | None = None,
    checkpoints: Checkpoints | None = None,
) -> list[TiledOCRPage]:
    records = [
        json.loads(line)
        for line in render_manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError("Render manifest is empty")
    ids = [record["render_id"] for record in records]
    duplicates = sorted(render_id for render_id, count in Counter(ids).items() if count > 1)
    if duplicates:
        raise ValueError(f"Render manifest contains duplicate IDs: {duplicates}")
    if selected_render_ids is not None:
        unknown = selected_render_ids - set(ids)
        if unknown:
            raise ValueError(f"Unknown requested render IDs: {sorted(unknown)}")
        records = [record for record in records if record["render_id"] in selected_render_ids]

    pages: list[TiledOCRPage] = []
    for record in sorted(records, key=lambda value: value["render_id"]):
        session = None
        try:
            image_path, render = load_render(record, workspace)
            context = context_from_render(record, render)
            tiled = build_tiles(
                image_path,
                render,
                tile_cache / render.render_id / tile_config.config_id,
                tile_config,
            )
            if checkpoints is not None:
                source_path = Path(str(record.get('source_pdf') or render.source_pdf))
                if not source_path.is_absolute():
                    source_path = workspace / source_path
                session = TileCheckpointSession(checkpoints, backend, render=render,
                    context=context, tiles=tiled.tiles, tile_config=tile_config,
                    source_path=source_path, image_path=image_path,
                    selected_boxes_pdf=selected_boxes_pdf)
            tile_results: list[tuple[TileMetadata, OCRPageResult]] = []
            for index, tile in enumerate(tiled.tiles, start=1):
                if selected_boxes_pdf is not None:
                    top_left = render.transform.pixel_to_pdf_point((tile.x, tile.y))
                    bottom_right = render.transform.pixel_to_pdf_point((tile.x + tile.width, tile.y + tile.height))
                    selected = any(not (bottom_right[0] < b[0] or b[2] < top_left[0]
                                        or bottom_right[1] < b[1] or b[3] < top_left[1])
                                   for b in selected_boxes_pdf)
                    if not selected:
                        if session is not None:
                            session.defer(tile)
                        tile_results.append((tile, OCRPageResult(
                            context, OCRPageStatus.REVIEW_REQUIRED, backend.method,
                            backend.engine_version, warnings=('TARGETING_DEFERRED_TILE',))))
                        continue
                if progress is not None:
                    progress(index, len(tiled.tiles), tile)
                result = (session or backend).process_tile(
                    tiled.image_path(tile),
                    render,
                    context,
                    tile_id=tile.tile_id,
                    tile_sha256=tile.image_sha256,
                    x=tile.x,
                    y=tile.y,
                    width=tile.width,
                    height=tile.height,
                    is_blank=tile.is_blank,
                )
                tile_results.append((tile, result))
            from .stitching import reread_seams
            stitched = reread_seams(
                (token for _, result in tile_results for token in result.tokens),
                image_path=image_path, render=render, context=context, backend=session or backend,
                cache_dir=tile_cache / render.render_id / 'seam_rereads')
            deduplicated = deduplicate_tokens(stitched, tile_config)
            page_result = _page_result(backend, context, tile_results, deduplicated)
            if any('TARGETING_DEFERRED_TILE' in t.warnings for _, t in tile_results):
                page_result = replace(page_result,
                    status=page_result.status if page_result.status == OCRPageStatus.FAILED else OCRPageStatus.PARTIAL,
                    warnings=page_result.warnings + ('TARGETED_OCR_INCOMPLETE_PAGE_COVERAGE',))
            if session is not None:
                session.finish()
            pages.append(
                TiledOCRPage(
                    render_record=record,
                    result=page_result,
                    tiles=tuple(tile_results),
                    duplicate_groups=deduplicated.duplicate_groups,
                )
            )
        except (KeyboardInterrupt, SystemExit) as error:
            if session is not None:
                session.record('INTERRUPTED', error=type(error).__name__)
            raise
        except CheckpointError:
            # Incompatible persisted inference is a run-level error, not OCR failure.
            raise
        except Exception as error:
            if session is not None:
                session.record('INCOMPLETE', error=type(error).__name__)
            context = OCRPageContext(
                document_id=str(record.get("document_id") or "unknown-document"),
                document_name=Path(str(record.get("source_pdf") or "unknown.pdf")).name,
                page_number=1,
                page_width_points=1.0,
                page_height_points=1.0,
                document_type=str(record.get("document_type") or "UNKNOWN"),
            )
            pages.append(
                TiledOCRPage(
                    render_record=record,
                    result=OCRPageResult(
                        context=context,
                        status=OCRPageStatus.FAILED,
                        engine=backend.method,
                        engine_version=backend.engine_version,
                        model_name=backend.config.model_name,
                        model_version=backend.config.ocr_version,
                        processing_error=f"{type(error).__name__}: {error}",
                    ),
                    tiles=(),
                    duplicate_groups=(),
                )
            )
    return pages


def write_outputs(
    pages: list[TiledOCRPage],
    output_dir: Path,
    *,
    render_manifest: Path,
    tile_config: TileConfig,
    backend: PaddleOCRBackend,
    model_artifacts: dict[str, str] | None = None,
) -> dict[str, Path]:
    page_records: list[dict[str, Any]] = []
    token_records: list[dict[str, Any]] = []
    tile_records: list[dict[str, Any]] = []
    for page in pages:
        page_payload = page.result.to_dict()
        page_payload.update(
            {
                "render_id": page.render_record["render_id"],
                "image_sha256": page.render_record.get("image_sha256"),
                "tile_config_id": tile_config.config_id,
                "tile_count": len(page.tiles),
                "duplicates_removed": sum(
                    len(group) - 1 for group in page.duplicate_groups
                ),
                "duplicate_groups": [list(group) for group in page.duplicate_groups],
            }
        )
        page_records.append(page_payload)
        token_records.extend(token.to_dict() for token in page.result.tokens)
        for tile, result in page.tiles:
            tile_payload = tile.to_dict()
            tile_payload.update(
                {
                    "status": result.status.value,
                    "token_count": len(result.tokens),
                    "warnings": list(result.warnings),
                    "processing_error": result.processing_error,
                }
            )
            tile_records.append(tile_payload)

    statuses = Counter(record["status"] for record in page_records)
    summary = {
        "schema_version": 1,
        "result_schema": TILED_RESULT_SCHEMA,
        "render_manifest_sha256": sha256_file(render_manifest),
        "tile_config_id": tile_config.config_id,
        "tile_config": asdict(tile_config),
        "paddle_config_id": backend.config.config_id,
        "paddle_config": backend.config.to_dict(),
        "runtime_versions": backend.runtime_versions,
        "required_packages": [
            PADDLEOCR_PACKAGE_SPEC,
            PADDLEPADDLE_PACKAGE_SPEC,
            PADDLEX_PACKAGE_SPEC,
        ],
        "model_name": backend.config.model_name,
        "model_version": backend.config.ocr_version,
        "model_artifact_sha256": model_artifacts or {},
        "page_count": len(page_records),
        "tile_count": len(tile_records),
        "token_count": len(token_records),
        "duplicates_removed": sum(record["duplicates_removed"] for record in page_records),
        "status_counts": dict(sorted(statuses.items())),
        "render_ids": [page.render_record["render_id"] for page in pages],
    }
    paths = {
        "pages": output_dir / "tiled_page_results.jsonl",
        "tokens": output_dir / "tiled_tokens.jsonl",
        "tiles": output_dir / "tile_results.jsonl",
        "summary": output_dir / "tiled_run.json",
    }
    _atomic_write(
        paths["pages"],
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in page_records),
    )
    _atomic_write(
        paths["tokens"],
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in token_records),
    )
    _atomic_write(
        paths["tiles"],
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in tile_records),
    )
    _atomic_write(paths["summary"], json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return paths


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--tile-cache", type=Path, default=Path("outputs/ocr_tile_cache"))
    parser.add_argument("--model-cache", type=Path, default=Path("outputs/paddlex_cache"))
    parser.add_argument("--render-id", action="append")
    parser.add_argument("--tile-width", type=int, default=2048)
    parser.add_argument("--tile-height", type=int, default=2048)
    parser.add_argument("--overlap-x", type=int, default=256)
    parser.add_argument("--overlap-y", type=int, default=256)
    parser.add_argument("--text-similarity-threshold", type=float, default=0.82)
    parser.add_argument("--polygon-iou-threshold", type=float, default=0.30)
    parser.add_argument("--polygon-containment-threshold", type=float, default=0.65)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--engine", default="paddle")
    parser.add_argument("--enable-mkldnn", action="store_true")
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument("--disable-textline-orientation", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument('--resume-from', type=Path,
                        help='Previous tiled output; resume into a fresh output directory')
    return parser


def main() -> int:
    args = build_parser().parse_args()
    tile_config = TileConfig(
        tile_width=args.tile_width,
        tile_height=args.tile_height,
        overlap_x=args.overlap_x,
        overlap_y=args.overlap_y,
        text_similarity_threshold=args.text_similarity_threshold,
        polygon_iou_threshold=args.polygon_iou_threshold,
        polygon_containment_threshold=args.polygon_containment_threshold,
    )
    paddle_config = PaddleOCRConfig(
        device=args.device,
        engine=args.engine,
        enable_mkldnn=args.enable_mkldnn,
        cpu_threads=args.cpu_threads,
        use_textline_orientation=not args.disable_textline_orientation,
    )
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(args.model_cache.resolve())
    if args.resume_from is not None:
        previous, destination = args.resume_from.resolve(), args.output.resolve()
        if previous == destination or previous in destination.parents or destination in previous.parents:
            raise ValueError('Resume into a fresh, non-overlapping output directory')
        if not (previous / 'checkpoints').is_dir():
            raise ValueError('Resume source has no tile checkpoints')
        if args.overwrite:
            raise ValueError('Resume requires a fresh output; do not use --overwrite')
    _prepare_output(args.output, args.overwrite)
    backend = PaddleOCRBackend(paddle_config)
    pages = run_tiled_manifest(
        args.render_manifest,
        workspace=args.workspace,
        tile_cache=args.tile_cache,
        backend=backend,
        tile_config=tile_config,
        checkpoints=Checkpoints(args.output / 'checkpoints',
            {'mode': 'STANDALONE_TILED_OCR', 'tile_config': asdict(tile_config),
             'paddle_config': paddle_config.to_dict(), 'render_ids': args.render_id},
            resume=args.resume_from / 'checkpoints' if args.resume_from else None,
            weight_roots=(args.model_cache.resolve(),)),
        selected_render_ids=set(args.render_id) if args.render_id else None,
        progress=lambda index, total, tile: print(
            f"OCR tile {index}/{total}: {tile.tile_id} "
            f"at ({tile.x}, {tile.y}) {tile.width}x{tile.height}",
            flush=True,
        ),
    )
    paths = write_outputs(
        pages,
        args.output,
        render_manifest=args.render_manifest,
        tile_config=tile_config,
        backend=backend,
        model_artifacts=model_artifact_hashes(args.model_cache.resolve(), paddle_config),
    )
    failed = sum(page.result.status == OCRPageStatus.FAILED for page in pages)
    print(
        f"Tiled PaddleOCR processed {len(pages)} page(s), "
        f"{sum(len(page.tiles) for page in pages)} tile(s), "
        f"{sum(len(page.result.tokens) for page in pages)} token(s); "
        f"failed_pages={failed}; summary={paths['summary']}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
