#!/usr/bin/env python3
"""Classify and non-destructively separate project PDFs by engineering discipline."""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

import pymupdf as fitz

try:
    from .baseline_candidate_extractor import (
        _document_sample,
        classify_document_detailed,
        sha256,
    )
except ImportError:
    from baseline_candidate_extractor import _document_sample, classify_document_detailed, sha256


ALLOWED_OVERRIDES = {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET", "OTHER", "REVIEW_REQUIRED"}
CATEGORY_PATHS = {
    "GEOTECHNICAL": Path("selected/geotechnical"),
    "STRUCTURAL_OR_DRAWING_SET": Path("selected/structural"),
    "OTHER": Path("excluded/other"),
    "DUPLICATE": Path("excluded/duplicates"),
    "REVIEW_REQUIRED": Path("review_required"),
    "ERROR": Path("review_required/errors"),
}


@dataclass
class DocumentRecord:
    document_id: str
    relative_path: str
    document_name: str
    document_type: str
    separation_category: str
    confidence: str
    needs_review: bool
    review_reason: Optional[str]
    geotechnical_score: int
    structural_score: int
    matched_signals: list[str]
    page_count: Optional[int]
    file_size_bytes: int
    materialized_path: Optional[str]
    classification_method: str
    duplicate_of: Optional[str] = None
    processing_error: Optional[str] = None


def discover_pdfs(input_dir: Path, excluded_dir: Optional[Path] = None) -> list[Path]:
    if not input_dir.is_dir():
        raise ValueError(f"Input must be an existing directory: {input_dir}")
    excluded = excluded_dir.resolve() if excluded_dir else None
    paths = []
    seen = set()
    for path in input_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() != ".pdf":
            continue
        resolved = path.resolve()
        if excluded and (resolved == excluded or excluded in resolved.parents):
            continue
        if resolved not in seen:
            seen.add(resolved)
            paths.append(path)
    return sorted(paths, key=lambda path: path.relative_to(input_dir).as_posix().casefold())


def load_overrides(path: Optional[Path]) -> dict[str, str]:
    if path is None:
        return {}
    with path.open(encoding="utf-8") as source:
        payload = json.load(source)
    if not isinstance(payload, dict):
        raise ValueError("Override file must be a JSON object mapping relative PDF paths to document types")
    overrides = {}
    for relative_path, document_type in payload.items():
        normalized_path = Path(str(relative_path)).as_posix()
        normalized_type = str(document_type).upper()
        if normalized_type not in ALLOWED_OVERRIDES:
            raise ValueError(f"Unsupported override type for {relative_path}: {document_type}")
        overrides[normalized_path] = normalized_type
    return overrides


def _materialize(source: Path, target: Path, mode: str) -> None:
    if mode == "manifest":
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == "copy":
        shutil.copy2(source, target)
    elif mode == "hardlink":
        os.link(source, target)
    else:
        raise ValueError(f"Unsupported separation mode: {mode}")


def classify_project(
    input_dir: Path,
    output_dir: Path,
    *,
    mode: str = "copy",
    overrides: Optional[dict[str, str]] = None,
    overwrite: bool = False,
) -> list[DocumentRecord]:
    input_dir = input_dir.resolve()
    output_dir = output_dir.resolve()
    if input_dir == output_dir:
        raise ValueError("Output directory cannot be the same as the input directory")
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(f"Output directory is not empty; use --overwrite to replace generated separation output: {output_dir}")

    pdfs = discover_pdfs(input_dir, output_dir)
    if not pdfs:
        raise ValueError(f"No PDF files found under {input_dir}")
    overrides = overrides or {}
    unmatched_overrides = set(overrides) - {path.relative_to(input_dir).as_posix() for path in pdfs}
    if unmatched_overrides:
        raise ValueError(f"Override paths were not found: {sorted(unmatched_overrides)}")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}-", dir=output_dir.parent))
    records: list[DocumentRecord] = []
    canonical_by_hash: dict[str, str] = {}
    try:
        for path in pdfs:
            relative = path.relative_to(input_dir).as_posix()
            content_hash = sha256(path)
            document_id = content_hash[:16]
            page_count = None
            processing_error = None
            try:
                document = fitz.open(path)
                try:
                    page_count = document.page_count
                    classification = classify_document_detailed(path.name, _document_sample(document))
                finally:
                    document.close()

                override = overrides.get(relative)
                if override:
                    # REVIEW_REQUIRED controls routing, not discipline. Keep
                    # the classifier's best type suggestion in the manifest.
                    chosen_type = classification.document_type if override == "REVIEW_REQUIRED" else override
                    needs_review = override == "REVIEW_REQUIRED"
                    reason = "Manual override"
                    confidence = "MANUAL"
                    method = "manual_override"
                else:
                    chosen_type = classification.document_type
                    needs_review = classification.needs_review
                    reason = classification.review_reason
                    confidence = classification.confidence
                    method = "filename+sampled_native_text_rules"
                duplicate_of = canonical_by_hash.get(content_hash)
                if duplicate_of is not None:
                    category = "DUPLICATE"
                    needs_review = False
                    reason = f"Exact content duplicate of {duplicate_of}"
                    method += "+sha256_duplicate"
                else:
                    canonical_by_hash[content_hash] = relative
                    category = "REVIEW_REQUIRED" if needs_review else chosen_type
                category_root = CATEGORY_PATHS[category]
                materialized = category_root / Path(relative) if mode != "manifest" else None
                if materialized:
                    _materialize(path, temporary / materialized, mode)
                records.append(DocumentRecord(
                    document_id=document_id,
                    relative_path=relative,
                    document_name=path.name,
                    document_type=chosen_type,
                    separation_category=category,
                    confidence=confidence,
                    needs_review=needs_review,
                    review_reason=reason,
                    geotechnical_score=classification.geotechnical_score,
                    structural_score=classification.structural_score,
                    matched_signals=list(classification.matched_signals),
                    page_count=page_count,
                    file_size_bytes=path.stat().st_size,
                    materialized_path=materialized.as_posix() if materialized else None,
                    classification_method=method,
                    duplicate_of=duplicate_of,
                ))
            except Exception as error:
                processing_error = str(error)
                materialized = CATEGORY_PATHS["ERROR"] / Path(relative) if mode != "manifest" else None
                if materialized:
                    _materialize(path, temporary / materialized, mode)
                records.append(DocumentRecord(
                    document_id=document_id,
                    relative_path=relative,
                    document_name=path.name,
                    document_type="OTHER",
                    separation_category="ERROR",
                    confidence="LOW",
                    needs_review=True,
                    review_reason="Document could not be opened or sampled",
                    geotechnical_score=0,
                    structural_score=0,
                    matched_signals=[],
                    page_count=page_count,
                    file_size_bytes=path.stat().st_size,
                    materialized_path=materialized.as_posix() if materialized else None,
                    classification_method="error",
                    processing_error=processing_error,
                ))

        _write_manifests(records, temporary)
        if output_dir.exists():
            shutil.rmtree(output_dir)
        os.replace(temporary, output_dir)
        return records
    finally:
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)


def _write_manifests(records: list[DocumentRecord], output_dir: Path) -> None:
    jsonl_path = output_dir / "document_manifest.jsonl"
    csv_path = output_dir / "document_manifest.csv"
    summary_path = output_dir / "separation_summary.json"
    serialized = [asdict(record) for record in records]
    with jsonl_path.open("w", encoding="utf-8", newline="\n") as target:
        for record in serialized:
            target.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    fields = [
        "document_id", "relative_path", "document_name", "document_type", "separation_category",
        "confidence", "needs_review", "review_reason", "geotechnical_score", "structural_score",
        "matched_signals", "page_count", "file_size_bytes", "materialized_path",
        "classification_method", "duplicate_of", "processing_error",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        for record in serialized:
            writer.writerow({**record, "matched_signals": json.dumps(record["matched_signals"])})
    counts: dict[str, int] = {}
    for record in records:
        counts[record.separation_category] = counts.get(record.separation_category, 0) + 1
    summary = {
        "total_documents": len(records),
        "category_counts": dict(sorted(counts.items())),
        "selected_documents": sum(record.separation_category in {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET"} for record in records),
        "duplicate_documents": sum(record.separation_category == "DUPLICATE" for record in records),
        "review_required": sum(record.needs_review for record in records),
        "errors": sum(bool(record.processing_error) for record in records),
    }
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Project directory containing PDFs in any nested structure")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("copy", "hardlink", "manifest"), default="copy")
    parser.add_argument("--overrides", type=Path, help="JSON mapping of relative PDF paths to document types")
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        records = classify_project(
            args.input,
            args.output,
            mode=args.mode,
            overrides=load_overrides(args.overrides),
            overwrite=args.overwrite,
        )
    except (ValueError, FileExistsError) as error:
        raise SystemExit(str(error)) from error
    counts: dict[str, int] = {}
    for record in records:
        counts[record.separation_category] = counts.get(record.separation_category, 0) + 1
    print(f"Classified {len(records)} PDFs: {json.dumps(dict(sorted(counts.items())), sort_keys=True)}")
    print(args.output / "document_manifest.csv")
    print(args.output / "document_manifest.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
