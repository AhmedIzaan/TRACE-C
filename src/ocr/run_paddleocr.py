#!/usr/bin/env python3
"""Run optional PaddleOCR over deterministic Module 3 render artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from .models import OCRPageContext, OCRPageResult, OCRPageStatus
from .paddle_backend import (
    PADDLEOCR_PACKAGE_SPEC,
    PADDLEOCR_RESULT_SCHEMA,
    PADDLEPADDLE_PACKAGE_SPEC,
    PADDLEX_PACKAGE_SPEC,
    PaddleOCRBackend,
    PaddleOCRConfig,
)
from .rendering import RenderMetadata, sha256_file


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


def _resolve(path_value: str, workspace: Path) -> Path:
    path = Path(path_value)
    return (path if path.is_absolute() else workspace / path).resolve()


def _hash_directory(path: Path) -> str:
    if not path.is_dir():
        raise FileNotFoundError(f"Expected model directory is missing: {path}")
    digest = hashlib.sha256()
    files = sorted(item for item in path.rglob("*") if item.is_file())
    if not files:
        raise ValueError(f"Model directory contains no files: {path}")
    for item in files:
        digest.update(item.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with item.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def model_artifact_hashes(model_cache: Path, config: PaddleOCRConfig) -> dict[str, str]:
    model_root = model_cache / "official_models"
    return {
        model_name: _hash_directory(model_root / model_name)
        for model_name in (
            config.text_detection_model_name,
            config.text_recognition_model_name,
            config.textline_orientation_model_name,
        )
    }


def load_render(record: dict[str, Any], workspace: Path) -> tuple[Path, RenderMetadata]:
    image_path = _resolve(record["image_path"], workspace)
    metadata_path = _resolve(record["metadata_path"], workspace)
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata = RenderMetadata.from_dict(payload)
    if metadata.render_id != record["render_id"]:
        raise ValueError("Render manifest and page metadata IDs disagree")
    if metadata.image_sha256 != record["image_sha256"]:
        raise ValueError("Render manifest and page metadata image hashes disagree")
    return image_path, metadata


def context_from_render(record: dict[str, Any], render: RenderMetadata) -> OCRPageContext:
    source_pdf = str(record.get("source_pdf") or render.source_pdf)
    return OCRPageContext(
        document_id=str(
            record.get("document_id") or f"document-{render.document_sha256[:20]}"
        ),
        document_name=Path(source_pdf).name,
        page_number=render.page_number,
        page_width_points=render.page_width_points,
        page_height_points=render.page_height_points,
        document_type=str(record.get("document_type") or "UNKNOWN"),
        sheet=record.get("sheet"),
    )


def run_render_manifest(
    render_manifest: Path,
    *,
    workspace: Path,
    backend: PaddleOCRBackend,
    selected_render_ids: set[str] | None = None,
) -> list[tuple[dict[str, Any], OCRPageResult]]:
    records = [
        json.loads(line)
        for line in render_manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError("Render manifest is empty")
    duplicate_ids = [
        render_id
        for render_id, count in Counter(record["render_id"] for record in records).items()
        if count > 1
    ]
    if duplicate_ids:
        raise ValueError(f"Render manifest contains duplicate IDs: {duplicate_ids}")
    if selected_render_ids is not None:
        known_ids = {record["render_id"] for record in records}
        unknown = selected_render_ids - known_ids
        if unknown:
            raise ValueError(f"Unknown requested render IDs: {sorted(unknown)}")
        records = [record for record in records if record["render_id"] in selected_render_ids]

    results = []
    for record in sorted(records, key=lambda item: item["render_id"]):
        try:
            image_path, render = load_render(record, workspace)
            context = context_from_render(record, render)
            result = backend.process_page(image_path, render, context)
        except Exception as error:
            context = OCRPageContext(
                document_id=str(record.get("document_id") or "unknown-document"),
                document_name=Path(str(record.get("source_pdf") or "unknown.pdf")).name,
                page_number=1,
                page_width_points=1.0,
                page_height_points=1.0,
                document_type=str(record.get("document_type") or "UNKNOWN"),
            )
            result = OCRPageResult(
                context=context,
                status=OCRPageStatus.FAILED,
                engine=backend.method,
                engine_version=backend.engine_version,
                model_name=backend.config.model_name,
                model_version=backend.config.ocr_version,
                processing_error=f"{type(error).__name__}: {error}",
            )
        results.append((record, result))
    return results


def write_outputs(
    results: list[tuple[dict[str, Any], OCRPageResult]],
    output_dir: Path,
    *,
    render_manifest: Path,
    config: PaddleOCRConfig,
    engine_version: str,
    runtime_versions: dict[str, str] | None = None,
    model_artifacts: dict[str, str] | None = None,
) -> dict[str, Path]:
    page_records = []
    token_records = []
    for render_record, result in results:
        page_record = result.to_dict()
        page_record["render_id"] = render_record["render_id"]
        page_record["image_sha256"] = render_record["image_sha256"]
        page_records.append(page_record)
        token_records.extend(token.to_dict() for token in result.tokens)

    statuses = Counter(record["status"] for record in page_records)
    summary = {
        "schema_version": 1,
        "result_schema": PADDLEOCR_RESULT_SCHEMA,
        "config_id": config.config_id,
        "config": config.to_dict(),
        "engine": "ocr_paddleocr",
        "engine_version": engine_version,
        "runtime_versions": runtime_versions or {"paddleocr": engine_version},
        "model_name": config.model_name,
        "model_version": config.ocr_version,
        "required_packages": [
            PADDLEOCR_PACKAGE_SPEC,
            PADDLEPADDLE_PACKAGE_SPEC,
            PADDLEX_PACKAGE_SPEC,
        ],
        "model_artifact_sha256": model_artifacts or {},
        "render_manifest_sha256": sha256_file(render_manifest),
        "page_count": len(page_records),
        "token_count": len(token_records),
        "status_counts": dict(sorted(statuses.items())),
        "render_ids": [record["render_id"] for record, _ in results],
    }
    paths = {
        "pages": output_dir / "paddleocr_page_results.jsonl",
        "tokens": output_dir / "paddleocr_tokens.jsonl",
        "summary": output_dir / "paddleocr_run.json",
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
        paths["summary"], json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    return paths


def _prepare_output(output_dir: Path, overwrite: bool) -> None:
    expected_files = {
        "paddleocr_page_results.jsonl",
        "paddleocr_tokens.jsonl",
        "paddleocr_run.json",
    }
    if output_dir.exists() and any(output_dir.iterdir()):
        if not overwrite:
            raise ValueError(
                f"Output directory is not empty: {output_dir}; use --overwrite intentionally"
            )
        unexpected = [path.name for path in output_dir.iterdir() if path.name not in expected_files]
        if unexpected:
            raise ValueError(
                "Refusing to overwrite a directory containing unrelated entries: "
                f"{sorted(unexpected)}"
            )
        for filename in expected_files:
            (output_dir / filename).unlink(missing_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--engine", default="paddle")
    parser.add_argument(
        "--enable-mkldnn",
        action="store_true",
        help="Enable oneDNN CPU acceleration (disabled for PaddlePaddle 3.3.1 compatibility)",
    )
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument("--lang", default="en")
    parser.add_argument("--ocr-version", default="PP-OCRv6")
    parser.add_argument(
        "--render-id", action="append", help="Process only this render ID; repeat as needed"
    )
    parser.add_argument(
        "--model-cache",
        type=Path,
        default=Path("outputs/paddlex_cache"),
        help="Writable PaddleX model/cache directory",
    )
    parser.add_argument("--disable-textline-orientation", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = PaddleOCRConfig(
        lang=args.lang,
        ocr_version=args.ocr_version,
        device=args.device,
        engine=args.engine,
        enable_mkldnn=args.enable_mkldnn,
        cpu_threads=args.cpu_threads,
        use_textline_orientation=not args.disable_textline_orientation,
    )
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(args.model_cache.resolve())
    _prepare_output(args.output, args.overwrite)
    backend = PaddleOCRBackend(config)
    artifacts = model_artifact_hashes(args.model_cache.resolve(), config)
    results = run_render_manifest(
        args.render_manifest,
        workspace=args.workspace,
        backend=backend,
        selected_render_ids=set(args.render_id) if args.render_id else None,
    )
    paths = write_outputs(
        results,
        args.output,
        render_manifest=args.render_manifest,
        config=config,
        engine_version=backend.engine_version,
        runtime_versions=backend.runtime_versions,
        model_artifacts=artifacts,
    )
    failures = sum(result.status.value == "FAILED" for _, result in results)
    tokens = sum(len(result.tokens) for _, result in results)
    print(
        f"PaddleOCR processed {len(results)} page(s); tokens={tokens}, "
        f"failed_pages={failures}; summary={paths['summary']}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
