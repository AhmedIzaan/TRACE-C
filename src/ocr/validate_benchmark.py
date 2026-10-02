#!/usr/bin/env python3
"""Validate TRACE-C OCR benchmark sources, references, splits, and controlled cases."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz


ALLOWED_DOCUMENT_TYPES = {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET"}
ROLE_CONTRACTS = {
    "NATIVE_TEXT_CONTROL": {
        "reason": "HIGH_NATIVE_TEXT_CONTROL",
        "reference_kind": "AUTO_NATIVE_TEXT",
        "reference_status": "AUTO_VERIFIED_NATIVE",
    },
    "OCR_REQUIRED": {
        "reason": "PIPELINE_NEEDS_OCR",
        "reference_kind": "UNSCORED_CHALLENGE",
        "reference_status": "UNSCORED_CHALLENGE",
    },
}
REQUIRED_SYNTHETIC_CATEGORIES = {
    "bearing_pressure",
    "compaction",
    "concrete_strength",
    "elevation",
    "footing_width",
    "groundwater",
    "lateral_earth_pressure",
    "reinforcement",
    "seismic_parameter",
    "site_class",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ValueError(f"Required benchmark file is missing: {path}")
    records = []
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON at {path}:{line_number}: {error}"
                ) from error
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
        if not all(
            isinstance(value, (int, float)) and math.isfinite(value)
            for value in point
        ):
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
    try:
        manifest = _load_jsonl(benchmark_dir / "benchmark_manifest.jsonl")
        references = _load_jsonl(benchmark_dir / "ocr_reference.jsonl")
        synthetic_cases = _load_jsonl(benchmark_dir / "synthetic_cases.jsonl")
    except ValueError as error:
        return {
            "structurally_valid": False,
            "benchmark_ready": False,
            "errors": [str(error)],
            "warnings": [],
        }

    errors: list[str] = []
    warnings: list[str] = []
    manifest_by_id: dict[str, dict[str, Any]] = {}
    source_cache: dict[Path, tuple[str, list[tuple[float, float]], list[int]]] = {}
    page_keys: set[tuple[str, str, int]] = set()
    role_counts: dict[str, int] = {}
    project_counts: dict[str, int] = {}
    project_splits: dict[str, set[str]] = {}
    project_document_types: dict[str, dict[str, str]] = {}

    required_manifest_fields = {
        "benchmark_page_id",
        "project_id",
        "source_pdf",
        "project_relative_path",
        "document_id",
        "document_sha256",
        "document_type",
        "page_number",
        "page_width_points",
        "page_height_points",
        "page_rotation_degrees",
        "native_text_chars",
        "selection_reasons",
        "benchmark_role",
        "reference_kind",
        "content_tags",
        "split",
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

        project = str(record["project_id"])
        document_id = str(record["document_id"])
        document_type = str(record["document_type"])
        split = str(record["split"])
        role = str(record["benchmark_role"])
        contract = ROLE_CONTRACTS.get(role)
        if contract is None:
            errors.append(f"{page_id}: unsupported benchmark role {role}")
        else:
            reasons = record["selection_reasons"]
            if not isinstance(reasons, list) or contract["reason"] not in reasons:
                errors.append(
                    f"{page_id}: role {role} requires reason {contract['reason']}"
                )
            if record["reference_kind"] != contract["reference_kind"]:
                errors.append(
                    f"{page_id}: role {role} requires reference_kind "
                    f"{contract['reference_kind']}"
                )
        tags = record["content_tags"]
        if (
            not isinstance(tags, list)
            or not tags
            or not all(isinstance(tag, str) and tag for tag in tags)
        ):
            errors.append(f"{page_id}: content_tags must be a nonempty string list")

        if document_type not in ALLOWED_DOCUMENT_TYPES:
            errors.append(f"{page_id}: unsupported document type {document_type}")
        known_type = project_document_types.setdefault(project, {}).setdefault(
            document_id, document_type
        )
        if known_type != document_type:
            errors.append(
                f"{page_id}: document type changed within project for {document_id}"
            )
        if split not in {"DEVELOPMENT", "HOLDOUT"}:
            errors.append(f"{page_id}: unsupported split {split}")
        project_splits.setdefault(project, set()).add(split)
        project_counts[project] = project_counts.get(project, 0) + 1
        role_counts[role] = role_counts.get(role, 0) + 1

        page_number = record["page_number"]
        page_key = (project, document_id, page_number)
        if page_key in page_keys:
            errors.append(
                f"Source page appears more than once in benchmark: {page_key}"
            )
        page_keys.add(page_key)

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
                            float(document.load_page(page_index).rect.width),
                            float(document.load_page(page_index).rect.height),
                        )
                        for page_index in range(document.page_count)
                    ],
                    [
                        int(document.load_page(page_index).rotation)
                        for page_index in range(document.page_count)
                    ],
                )
            finally:
                document.close()
        content_hash, dimensions, rotations = source_cache[source_pdf]
        if verify_hashes and content_hash != record["document_sha256"]:
            errors.append(f"{page_id}: source PDF hash changed")
        if (
            not isinstance(page_number, int)
            or not 1 <= page_number <= len(dimensions)
        ):
            errors.append(
                f"{page_id}: page {page_number!r} outside 1..{len(dimensions)}"
            )
        elif (
            int(record["page_rotation_degrees"]) != rotations[page_number - 1]
        ):
            errors.append(f"{page_id}: manifest rotation does not match source PDF")
        elif (
            abs(
                float(record["page_width_points"])
                - dimensions[page_number - 1][0]
            )
            > 0.01
            or abs(
                float(record["page_height_points"])
                - dimensions[page_number - 1][1]
            )
            > 0.01
        ):
            errors.append(f"{page_id}: manifest dimensions do not match source PDF")

    for project, splits in project_splits.items():
        if len(splits) != 1:
            errors.append(
                f"Project leaks across development/holdout splits: {project}"
            )
    present_splits = set().union(*project_splits.values()) if project_splits else set()
    if present_splits != {"DEVELOPMENT", "HOLDOUT"}:
        errors.append(
            "Benchmark must contain separate development and holdout projects"
        )
    for project, documents in project_document_types.items():
        types = sorted(documents.values())
        if len(documents) != 2 or set(types) != ALLOWED_DOCUMENT_TYPES:
            errors.append(
                f"{project}: benchmark must contain exactly one confirmed "
                "geotechnical and one confirmed structural document"
            )
    for required_role in ROLE_CONTRACTS:
        if not role_counts.get(required_role):
            errors.append(f"Benchmark has no {required_role} pages")

    references_by_id: dict[str, dict[str, Any]] = {}
    annotation_ids: set[str] = set()
    annotation_count = 0
    auto_reference_pages = 0
    challenge_pages = 0
    for index, record in enumerate(references, start=1):
        page_id = record.get("benchmark_page_id")
        if not isinstance(page_id, str):
            errors.append(f"Reference record {index} has no benchmark_page_id")
            continue
        if page_id in references_by_id:
            errors.append(f"Duplicate OCR reference for {page_id}")
        references_by_id[page_id] = record
        manifest_record = manifest_by_id.get(page_id)
        if manifest_record is None:
            errors.append(f"OCR reference is not in manifest: {page_id}")
            continue
        role = manifest_record["benchmark_role"]
        expected_status = ROLE_CONTRACTS[role]["reference_status"]
        if record.get("reference_status") != expected_status:
            errors.append(
                f"{page_id}: expected reference_status {expected_status}"
            )
        annotations = record.get("annotations")
        if not isinstance(annotations, list):
            errors.append(f"{page_id}: annotations must be a list")
            continue
        if role == "OCR_REQUIRED":
            challenge_pages += 1
            if record.get("reference_source") is not None or annotations:
                errors.append(
                    f"{page_id}: unscored challenge cannot contain automatic truth"
                )
            continue

        auto_reference_pages += 1
        if record.get("reference_source") != "PYMUPDF_NATIVE_TEXT":
            errors.append(
                f"{page_id}: native control has unsupported reference source"
            )
        if not annotations:
            errors.append(
                f"{page_id}: native control requires at least one annotation"
            )
        width = float(manifest_record["page_width_points"])
        height = float(manifest_record["page_height_points"])
        for annotation_index, annotation in enumerate(annotations, start=1):
            if not isinstance(annotation, dict):
                errors.append(
                    f"{page_id}: annotation {annotation_index} is not an object"
                )
                continue
            annotation_id = annotation.get("annotation_id")
            if not isinstance(annotation_id, str) or not annotation_id.strip():
                errors.append(
                    f"{page_id}: annotation {annotation_index} has no annotation_id"
                )
            elif annotation_id in annotation_ids:
                errors.append(f"Duplicate annotation_id: {annotation_id}")
            else:
                annotation_ids.add(annotation_id)
            if (
                not isinstance(annotation.get("text"), str)
                or not annotation["text"].strip()
            ):
                errors.append(
                    f"{page_id}: annotation {annotation_index} has empty text"
                )
            if annotation.get("source") != "NATIVE_PDF_TEXT":
                errors.append(
                    f"{page_id}: annotation {annotation_index} has invalid source"
                )
            if not _valid_polygon(
                annotation.get("polygon_pdf"),
                width,
                height,
            ):
                errors.append(
                    f"{page_id}: annotation {annotation_index} has invalid polygon_pdf"
                )
            annotation_count += 1

    missing_references = sorted(set(manifest_by_id) - set(references_by_id))
    for page_id in missing_references:
        errors.append(f"{page_id}: missing OCR reference record")

    synthetic_ids: set[str] = set()
    synthetic_categories: set[str] = set()
    synthetic_splits: set[str] = set()
    for index, case in enumerate(synthetic_cases, start=1):
        required = {
            "case_id",
            "text",
            "category",
            "expected_numbers",
            "expected_units",
            "split",
        }
        missing = sorted(required - set(case))
        if missing:
            errors.append(f"Synthetic case {index} missing fields: {missing}")
            continue
        case_id = case["case_id"]
        if not isinstance(case_id, str) or not case_id:
            errors.append(f"Synthetic case {index} has invalid case_id")
        elif case_id in synthetic_ids:
            errors.append(f"Duplicate synthetic case_id: {case_id}")
        synthetic_ids.add(case_id)
        if not isinstance(case["text"], str) or not case["text"].strip():
            errors.append(f"{case_id}: synthetic text cannot be empty")
        category = case["category"]
        if not isinstance(category, str) or not category:
            errors.append(f"{case_id}: synthetic category cannot be empty")
        synthetic_categories.add(category)
        for field in ("expected_numbers", "expected_units"):
            if not isinstance(case[field], list) or not all(
                isinstance(item, str) for item in case[field]
            ):
                errors.append(f"{case_id}: {field} must be a string list")
        split = case["split"]
        if split not in {"DEVELOPMENT", "HOLDOUT"}:
            errors.append(f"{case_id}: unsupported synthetic split {split}")
        synthetic_splits.add(split)

    missing_categories = sorted(
        REQUIRED_SYNTHETIC_CATEGORIES - synthetic_categories
    )
    if missing_categories:
        errors.append(
            f"Synthetic benchmark is missing categories: {missing_categories}"
        )
    if synthetic_splits != {"DEVELOPMENT", "HOLDOUT"}:
        errors.append(
            "Synthetic benchmark must contain development and holdout cases"
        )

    structurally_valid = not errors
    report = {
        "schema_version": 2,
        "structurally_valid": structurally_valid,
        "benchmark_ready": structurally_valid,
        "automatic_references_complete": structurally_valid,
        "pages": len(manifest_by_id),
        "projects": dict(sorted(project_counts.items())),
        "project_splits": {
            project: next(iter(splits)) if len(splits) == 1 else "INVALID"
            for project, splits in sorted(project_splits.items())
        },
        "roles": dict(sorted(role_counts.items())),
        "auto_reference_pages": auto_reference_pages,
        "challenge_pages": challenge_pages,
        "reference_annotations": annotation_count,
        "synthetic_cases": len(synthetic_cases),
        "synthetic_categories": sorted(synthetic_categories),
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
    parser.add_argument(
        "--require-ready",
        action="store_true",
        help="Return status 2 unless the Module 2 benchmark is ready",
    )
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="Deprecated alias for --require-ready",
    )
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
    if (
        args.require_ready or args.require_complete
    ) and not report["benchmark_ready"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
