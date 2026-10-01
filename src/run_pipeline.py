#!/usr/bin/env python3
"""Run document separation, candidate retrieval, and comparison inventory building."""
from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

try:
    from .baseline_candidate_extractor import main as extractor_main
    from .build_comparison_inventory import build_inventory, load_inputs, write_outputs
    from .separate_project_documents import classify_project, load_overrides
except ImportError:
    from baseline_candidate_extractor import main as extractor_main
    from build_comparison_inventory import build_inventory, load_inputs, write_outputs
    from separate_project_documents import classify_project, load_overrides


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as target:
            json.dump(payload, target, indent=2, sort_keys=True)
            target.write("\n")
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _baseline_summary(page_inventory: Path, candidate_file: Path) -> dict[str, Any]:
    with page_inventory.open(encoding="utf-8-sig", newline="") as source:
        pages = list(csv.DictReader(source))
    with candidate_file.open(encoding="utf-8") as source:
        candidate_count = sum(bool(line.strip()) for line in source)
    return {
        "pages": len(pages),
        "candidates": candidate_count,
        "ocr_pages": sum(row.get("ocr_applied", "").casefold() == "true" for row in pages),
        "pages_needing_ocr": sum(row.get("needs_ocr", "").casefold() == "true" for row in pages),
        "page_errors": sum(bool(row.get("processing_error", "").strip()) for row in pages),
    }


def run_pipeline(
    project_dir: Path,
    output_dir: Path,
    *,
    separation_mode: str = "copy",
    overrides_path: Optional[Path] = None,
    overwrite: bool = False,
    ocr: bool = False,
    ocr_language: str = "eng",
    ocr_dpi: int = 300,
    tessdata: Optional[Path] = None,
    native_text_threshold: int = 80,
    strict: bool = False,
    max_candidates_per_side: int = 20,
) -> dict[str, Any]:
    """Execute all current deterministic stages and return their run summary."""
    project_dir = project_dir.resolve()
    output_dir = output_dir.resolve()
    if not project_dir.is_dir():
        raise ValueError(f"Project input must be an existing directory: {project_dir}")
    if output_dir == project_dir:
        raise ValueError("Pipeline output directory cannot be the project input directory")
    if separation_mode not in {"copy", "hardlink"}:
        raise ValueError("Pipeline separation mode must be copy or hardlink")
    if native_text_threshold < 0:
        raise ValueError("Native text threshold must be non-negative")
    if max_candidates_per_side <= 0:
        raise ValueError("Maximum candidates per side must be positive")
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(
            f"Output directory is not empty; use --overwrite to replace generated outputs: {output_dir}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    separation_dir = output_dir / "separated_documents"
    records = classify_project(
        project_dir,
        separation_dir,
        mode=separation_mode,
        overrides=load_overrides(overrides_path),
        overwrite=overwrite,
    )
    selected_records = [
        record
        for record in records
        if record.separation_category in {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET"}
    ]
    if not selected_records:
        raise RuntimeError(
            "No geotechnical or structural PDFs were selected. Review "
            f"{separation_dir / 'document_manifest.csv'} and supply --overrides if needed."
        )

    extractor_args = [
        str(separation_dir / "selected"),
        "--output",
        str(output_dir),
        "--native-text-threshold",
        str(native_text_threshold),
    ]
    if ocr:
        extractor_args.extend(
            ["--ocr", "--ocr-language", ocr_language, "--ocr-dpi", str(ocr_dpi)]
        )
        if tessdata is not None:
            extractor_args.extend(["--tessdata", str(tessdata)])
    if strict:
        extractor_args.append("--strict")
    extractor_status = extractor_main(extractor_args)
    if extractor_status != 0:
        raise RuntimeError(f"Baseline candidate extraction failed with status {extractor_status}")

    page_inventory = output_dir / "page_inventory.csv"
    candidate_file = output_dir / "evidence_candidates.jsonl"
    pages, candidates = load_inputs(page_inventory, candidate_file)
    comparisons = build_inventory(
        pages, candidates, max_candidates_per_side=max_candidates_per_side
    )
    write_outputs(comparisons, output_dir / "comparisons")

    category_counts: dict[str, int] = {}
    for record in records:
        category_counts[record.separation_category] = category_counts.get(record.separation_category, 0) + 1
    status_counts: dict[str, int] = {}
    for comparison in comparisons:
        status = comparison["status"]
        status_counts[status] = status_counts.get(status, 0) + 1
    summary = {
        "project_directory": str(project_dir),
        "output_directory": str(output_dir),
        "settings": {
            "separation_mode": separation_mode,
            "ocr_enabled": ocr,
            "ocr_language": ocr_language if ocr else None,
            "ocr_dpi": ocr_dpi if ocr else None,
            "native_text_threshold": native_text_threshold,
            "strict": strict,
            "max_candidates_per_side": max_candidates_per_side,
            "overrides_file": str(overrides_path.resolve()) if overrides_path else None,
        },
        "separation": {
            "documents": len(records),
            "selected_documents": len(selected_records),
            "duplicate_documents": sum(record.separation_category == "DUPLICATE" for record in records),
            "category_counts": dict(sorted(category_counts.items())),
            "review_required": sum(record.needs_review for record in records),
            "errors": sum(bool(record.processing_error) for record in records),
        },
        "baseline": _baseline_summary(page_inventory, candidate_file),
        "comparisons": {
            "topics": len(comparisons),
            "status_counts": dict(sorted(status_counts.items())),
        },
    }
    _atomic_json(output_dir / "pipeline_summary.json", summary)
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Project directory containing PDFs in any nested layout")
    parser.add_argument("--output", type=Path, required=True, help="Directory for all pipeline artifacts")
    parser.add_argument("--separation-mode", choices=("copy", "hardlink"), default="copy")
    parser.add_argument("--overrides", type=Path, help="JSON mapping relative PDF paths to document types")
    parser.add_argument("--overwrite", action="store_true", help="Replace this pipeline's generated outputs")
    parser.add_argument("--ocr", action="store_true", help="OCR only pages with insufficient native text")
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--ocr-dpi", type=int, default=300)
    parser.add_argument("--tessdata", type=Path)
    parser.add_argument("--native-text-threshold", type=int, default=80)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--max-candidates-per-side", type=int, default=20)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = run_pipeline(
            args.input,
            args.output,
            separation_mode=args.separation_mode,
            overrides_path=args.overrides,
            overwrite=args.overwrite,
            ocr=args.ocr,
            ocr_language=args.ocr_language,
            ocr_dpi=args.ocr_dpi,
            tessdata=args.tessdata,
            native_text_threshold=args.native_text_threshold,
            strict=args.strict,
            max_candidates_per_side=args.max_candidates_per_side,
        )
    except (ValueError, FileExistsError, RuntimeError) as error:
        raise SystemExit(str(error)) from error
    print(
        "Pipeline complete: "
        + json.dumps(
            {
                "documents": summary["separation"]["documents"],
                "selected_documents": summary["separation"]["selected_documents"],
                "pages": summary["baseline"]["pages"],
                "candidates": summary["baseline"]["candidates"],
                "comparison_statuses": summary["comparisons"]["status_counts"],
            },
            sort_keys=True,
        )
    )
    print(Path(summary["output_directory"]) / "pipeline_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
