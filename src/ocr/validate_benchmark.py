#!/usr/bin/env python3
"""Validate OCR benchmark sources, splits, and independently reviewed ground truth."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz


ALLOWED_REVIEW_STATUSES = {"UNLABELED", "IN_PROGRESS", "VERIFIED", "VERIFIED_EMPTY"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {error}") from error
            if not isinstance(payload, dict):
                raise ValueError(f"Expected JSON object at {path}:{line_number}")
            records.append(payload)
    return records


def _valid_polygon(polygon: Any, width: float, height: float) -> bool:
    if not isinstance(polygon, list) or len(polygon) < 4:
        return False
    for point in polygon:
        if not isinstance(point, list) or len(point) != 2:
            return False
        x, y = point
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in point):
            return False
        if not 0 <= x <= width or not 0 <= y <= height:
            return False
    return True


def validate_benchmark(
    benchmark_dir: Path,
    *,
    workspace: Path,
    verify_hashes: bool = True,
) -> dict[str, Any]:
    manifest_path = benchmark_dir / "benchmark_manifest.jsonl"
    ground_truth_path = benchmark_dir / "ground_truth_template.jsonl"
    manifest = _load_jsonl(manifest_path)
    ground_truth = _load_jsonl(ground_truth_path)
    errors: list[str] = []
    warnings: list[str] = []

    manifest_by_id: dict[str, dict[str, Any]] = {}
    source_cache: dict[Path, tuple[str, list[tuple[float, float]]]] = {}
    document_splits: dict[tuple[str, str], set[str]] = {}
    page_keys: set[tuple[str, str, int]] = set()
    role_counts: dict[str, int] = {}
    project_counts: dict[str, int] = {}

    required_manifest_fields = {
        "benchmark_page_id", "project_id", "source_pdf", "project_relative_path",
        "document_id", "document_sha256", "document_type", "page_number",
        "page_width_points", "page_height_points", "native_text_chars",
        "selection_reasons", "benchmark_role", "split",
    }
    for index, record in enumerate(manifest, start=1):
        missing = sorted(required_manifest_fields - set(record))
        if missing:
            errors.append(f"Manifest record {index} missing fields: {missing}")
            continue
        page_id = str(record["benchmark_page_id"])
        if page_id in manifest_by_id:
            errors.append(f"Duplicate benchmark_page_id: {page_id}")
        manifest_by_id[page_id] = record
        split = str(record["split"])
        if split not in {"DEVELOPMENT", "HOLDOUT"}:
            errors.append(f"{page_id}: unsupported split {split}")
        document_key = (str(record["project_id"]), str(record["document_id"]))
        document_splits.setdefault(document_key, set()).add(split)
        page_key = (*document_key, record["page_number"])
        if page_key in page_keys:
            errors.append(f"Source page appears more than once in benchmark: {page_key}")
        page_keys.add(page_key)
        reasons = record["selection_reasons"]
        if not isinstance(reasons, list) or not reasons:
            errors.append(f"{page_id}: selection_reasons must be a nonempty list")
        role = str(record["benchmark_role"])
        role_counts[role] = role_counts.get(role, 0) + 1
        project = str(record["project_id"])
        project_counts[project] = project_counts.get(project, 0) + 1

        source_pdf = Path(str(record["source_pdf"]))
        if not source_pdf.is_absolute():
            source_pdf = workspace / source_pdf
        source_pdf = source_pdf.resolve()
        if not source_pdf.is_file():
            errors.append(f"{page_id}: source PDF is missing: {source_pdf}")
            continue
        if source_pdf not in source_cache:
            document = fitz.open(source_pdf)
            try:
                source_cache[source_pdf] = (
                    _sha256(source_pdf) if verify_hashes else "",
                    [
                        (
                            float(document.load_page(index).rect.width),
                            float(document.load_page(index).rect.height),
                        )
                        for index in range(document.page_count)
                    ],
                )
            finally:
                document.close()
        content_hash, page_dimensions = source_cache[source_pdf]
        if verify_hashes and content_hash != record["document_sha256"]:
            errors.append(f"{page_id}: source PDF hash changed")
        page_number = record["page_number"]
        if not isinstance(page_number, int) or not 1 <= page_number <= len(page_dimensions):
            errors.append(f"{page_id}: page {page_number!r} outside 1..{len(page_dimensions)}")
        elif (
            abs(float(record["page_width_points"]) - page_dimensions[page_number - 1][0]) > 0.01
            or abs(float(record["page_height_points"]) - page_dimensions[page_number - 1][1]) > 0.01
        ):
            errors.append(f"{page_id}: manifest dimensions do not match source PDF")
        if record["page_width_points"] <= 0 or record["page_height_points"] <= 0:
            errors.append(f"{page_id}: page dimensions must be positive")

    for document_key, splits in document_splits.items():
        if len(splits) > 1:
            errors.append(f"Document leaks across development/holdout splits: {document_key}")

    if not project_counts:
        errors.append("Benchmark manifest is empty")
    if not role_counts.get("OCR_REQUIRED"):
        errors.append("Benchmark has no OCR_REQUIRED pages")
    if not role_counts.get("NATIVE_TEXT_CONTROL"):
        errors.append("Benchmark has no NATIVE_TEXT_CONTROL pages")
    if not any(record.get("split") == "HOLDOUT" for record in manifest):
        errors.append("Benchmark has no HOLDOUT pages")

    truth_by_id: dict[str, dict[str, Any]] = {}
    annotation_ids: set[str] = set()
    status_counts: dict[str, int] = {}
    annotation_count = 0
    for index, record in enumerate(ground_truth, start=1):
        page_id = record.get("benchmark_page_id")
        if not isinstance(page_id, str):
            errors.append(f"Ground-truth record {index} has no benchmark_page_id")
            continue
        if page_id in truth_by_id:
            errors.append(f"Duplicate ground-truth benchmark_page_id: {page_id}")
        truth_by_id[page_id] = record
        status = record.get("review_status")
        if status not in ALLOWED_REVIEW_STATUSES:
            errors.append(f"{page_id}: unsupported review_status {status!r}")
            continue
        status_counts[status] = status_counts.get(status, 0) + 1
        annotations = record.get("annotations")
        if not isinstance(annotations, list):
            errors.append(f"{page_id}: annotations must be a list")
            continue
        if status == "VERIFIED" and not annotations:
            errors.append(f"{page_id}: VERIFIED page requires at least one annotation")
        if status == "VERIFIED_EMPTY" and annotations:
            errors.append(f"{page_id}: VERIFIED_EMPTY page cannot contain annotations")
        manifest_record = manifest_by_id.get(page_id)
        if manifest_record is None:
            if not record.get("orphaned_from_manifest"):
                warnings.append(f"{page_id}: ground truth is not in the current manifest")
            continue
        width = float(manifest_record["page_width_points"])
        height = float(manifest_record["page_height_points"])
        for annotation_index, annotation in enumerate(annotations, start=1):
            if not isinstance(annotation, dict):
                errors.append(f"{page_id}: annotation {annotation_index} is not an object")
                continue
            annotation_id = annotation.get("annotation_id")
            if not isinstance(annotation_id, str) or not annotation_id.strip():
                errors.append(f"{page_id}: annotation {annotation_index} has no annotation_id")
            elif annotation_id in annotation_ids:
                errors.append(f"Duplicate annotation_id: {annotation_id}")
            else:
                annotation_ids.add(annotation_id)
            if not isinstance(annotation.get("text"), str) or not annotation["text"].strip():
                errors.append(f"{page_id}: annotation {annotation_index} has empty text")
            if not _valid_polygon(annotation.get("polygon_pdf"), width, height):
                errors.append(f"{page_id}: annotation {annotation_index} has invalid polygon_pdf")
            if not isinstance(annotation.get("reviewer"), str) or not annotation["reviewer"].strip():
                errors.append(f"{page_id}: annotation {annotation_index} has no reviewer")
            annotation_count += 1

    missing_truth = sorted(set(manifest_by_id) - set(truth_by_id))
    for page_id in missing_truth:
        errors.append(f"{page_id}: missing ground-truth record")
    reviewed = status_counts.get("VERIFIED", 0) + status_counts.get("VERIFIED_EMPTY", 0)
    total_pages = len(manifest_by_id)
    report = {
        "structurally_valid": not errors,
        "ground_truth_complete": not errors and reviewed == total_pages,
        "pages": total_pages,
        "projects": dict(sorted(project_counts.items())),
        "roles": dict(sorted(role_counts.items())),
        "splits": {
            split: sum(record.get("split") == split for record in manifest)
            for split in ("DEVELOPMENT", "HOLDOUT")
        },
        "review_statuses": dict(sorted(status_counts.items())),
        "reviewed_pages": reviewed,
        "unreviewed_pages": total_pages - reviewed,
        "annotations": annotation_count,
        "source_documents": len(source_cache),
        "errors": errors,
        "warnings": warnings,
    }
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path, default=Path("benchmarks/ocr"))
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--report", type=Path)
    parser.add_argument("--skip-hashes", action="store_true")
    parser.add_argument("--require-complete", action="store_true")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    report = validate_benchmark(
        args.benchmark,
        workspace=args.workspace,
        verify_hashes=not args.skip_hashes,
    )
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    if not report["structurally_valid"]:
        return 1
    if args.require_complete and not report["ground_truth_complete"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
