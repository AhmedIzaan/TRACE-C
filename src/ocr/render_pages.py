#!/usr/bin/env python3
"""Render direct PDF pages or selected Module 2 benchmark pages."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import pymupdf as fitz

from .rendering import (
    RenderConfig,
    RenderedPage,
    SUPPORTED_DPI,
    render_pdf_page,
    sha256_file,
)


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


def _resolve_source(path_value: str, workspace: Path) -> Path:
    path = Path(path_value)
    return (path if path.is_absolute() else workspace / path).resolve()


def _result_record(
    result: RenderedPage, *, benchmark: dict[str, Any] | None = None
) -> dict[str, Any]:
    record = result.metadata.to_dict()
    record["cache_hit"] = result.cache_hit
    record["image_path"] = str(result.image_path)
    record["metadata_path"] = str(result.metadata_path)
    if benchmark is not None:
        record.update(
            {
                "benchmark_page_id": benchmark["benchmark_page_id"],
                "project_id": benchmark["project_id"],
                "document_id": benchmark["document_id"],
                "document_type": benchmark["document_type"],
                "benchmark_role": benchmark["benchmark_role"],
                "split": benchmark["split"],
            }
        )
    return record


def render_benchmark(
    manifest_path: Path,
    output_dir: Path,
    *,
    workspace: Path,
    split: str,
    config: RenderConfig,
    refresh: bool = False,
) -> list[dict[str, Any]]:
    if split not in {"DEVELOPMENT", "HOLDOUT", "ALL"}:
        raise ValueError(f"Unsupported benchmark split: {split}")
    entries = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    selected = [entry for entry in entries if split == "ALL" or entry["split"] == split]
    if not selected:
        raise ValueError(f"Benchmark manifest contains no {split} pages")
    records = []
    for entry in sorted(selected, key=lambda item: item["benchmark_page_id"]):
        source = _resolve_source(entry["source_pdf"], workspace)
        if sha256_file(source) != entry["document_sha256"]:
            raise ValueError(
                f"Benchmark source hash mismatch: {entry['benchmark_page_id']}"
            )
        result = render_pdf_page(
            source,
            int(entry["page_number"]),
            output_dir / "cache",
            config=config,
            source_label=entry["source_pdf"],
            refresh=refresh,
        )
        if result.metadata.page_rotation_degrees != int(entry["page_rotation_degrees"]):
            raise ValueError(
                f"Benchmark page rotation mismatch: {entry['benchmark_page_id']}"
            )
        expected_dimensions = (
            float(entry["page_width_points"]),
            float(entry["page_height_points"]),
        )
        actual_dimensions = (
            result.metadata.page_width_points,
            result.metadata.page_height_points,
        )
        if any(
            not abs(expected - actual) <= 1e-3
            for expected, actual in zip(expected_dimensions, actual_dimensions)
        ):
            raise ValueError(
                f"Benchmark page dimensions mismatch: {entry['benchmark_page_id']}"
            )
        records.append(_result_record(result, benchmark=entry))
    return records


def render_direct_pdf(
    source_pdf: Path,
    output_dir: Path,
    *,
    pages: list[int] | None,
    config: RenderConfig,
    refresh: bool = False,
) -> list[dict[str, Any]]:
    if pages is None:
        with fitz.open(source_pdf) as document:
            pages = list(range(1, document.page_count + 1))
    if len(set(pages)) != len(pages):
        raise ValueError("Duplicate --page values are not allowed")
    return [
        _result_record(
            render_pdf_page(
                source_pdf,
                page_number,
                output_dir / "cache",
                config=config,
                refresh=refresh,
            )
        )
        for page_number in sorted(pages)
    ]


def write_render_manifest(records: list[dict[str, Any]], output_dir: Path) -> Path:
    manifest = output_dir / "render_manifest.jsonl"
    content = "".join(
        json.dumps(record, sort_keys=True) + "\n" for record in records
    )
    _atomic_write(manifest, content)
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--pdf", type=Path, help="Render a PDF directly")
    source.add_argument(
        "--benchmark-manifest",
        type=Path,
        help="Render pages listed in a Module 2 benchmark manifest",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--dpi", type=int, choices=SUPPORTED_DPI, default=300)
    parser.add_argument(
        "--page",
        type=int,
        action="append",
        help="1-based direct-PDF page; repeat as needed (default: all pages)",
    )
    parser.add_argument(
        "--split",
        choices=("DEVELOPMENT", "HOLDOUT", "ALL"),
        default="DEVELOPMENT",
        help="Benchmark split to render (default protects holdout)",
    )
    parser.add_argument("--max-pixels", type=int, default=160_000_000)
    parser.add_argument("--refresh", action="store_true", help="Ignore valid cache entries")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.benchmark_manifest is not None and args.page:
        raise SystemExit("--page is only valid with --pdf")
    config = RenderConfig(dpi=args.dpi, max_pixel_count=args.max_pixels)
    if args.benchmark_manifest is not None:
        records = render_benchmark(
            args.benchmark_manifest,
            args.output,
            workspace=args.workspace,
            split=args.split,
            config=config,
            refresh=args.refresh,
        )
    else:
        records = render_direct_pdf(
            args.pdf,
            args.output,
            pages=args.page,
            config=config,
            refresh=args.refresh,
        )
    manifest = write_render_manifest(records, args.output)
    blank_count = sum(record["is_blank"] for record in records)
    cache_hits = sum(record["cache_hit"] for record in records)
    print(
        f"Rendered {len(records)} page(s) at {args.dpi} DPI; "
        f"blank={blank_count}, cache_hits={cache_hits}; manifest={manifest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
