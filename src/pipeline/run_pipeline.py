#!/usr/bin/env python3
"""Run the confirmed two-report TRACE-C extraction and comparison pipeline."""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from ..comparison.build_comparison_inventory import build_inventory, load_inputs, write_outputs
from ..extraction.baseline_candidate_extractor import main as extractor_main
from ..ocr.integration import IntegratedOCRConfig, run_pair_ocr
from ..ocr.rendering import RenderConfig
from ..ocr.selection import OCRSelectionPolicy
from ..evidence.extract_evidence import extract_run
from ..ingestion.document_pair import (
    DocumentPair,
    DocumentPairResolutionError,
    create_explicit_pair,
    direct_pair_records,
    materialize_pair,
    resolve_classified_pair,
)
from ..ingestion.separate_project_documents import (
    _write_manifests,
    classify_project,
    load_overrides,
)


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
        "pages_needing_ocr": sum(
            row.get("needs_ocr", "").casefold() == "true" for row in pages
        ),
        "page_errors": sum(
            bool(row.get("processing_error", "").strip()) for row in pages
        ),
    }


def _prepare_pair(
    project_dir: Optional[Path],
    separation_dir: Path,
    *,
    geotechnical_pdf: Optional[Path],
    structural_pdf: Optional[Path],
    project_id: Optional[str],
    separation_mode: str,
    overrides_path: Optional[Path],
    overwrite: bool,
) -> tuple[DocumentPair, list, str]:
    explicit = geotechnical_pdf is not None or structural_pdf is not None
    if explicit:
        if geotechnical_pdf is None or structural_pdf is None:
            raise DocumentPairResolutionError(
                "--geotechnical and --structural must be supplied together"
            )
        if project_dir is not None:
            raise DocumentPairResolutionError(
                "Use either the project-folder input or the explicit report pair, not both"
            )
        if separation_dir.exists():
            if not overwrite:
                raise FileExistsError(
                    f"Separation output already exists: {separation_dir}"
                )
            shutil.rmtree(separation_dir)
        separation_dir.mkdir(parents=True)
        pair = create_explicit_pair(
            geotechnical_pdf,
            structural_pdf,
            project_id=project_id,
            workspace=Path.cwd(),
        )
        pair = materialize_pair(
            pair,
            separation_dir,
            mode=separation_mode,
            workspace=Path.cwd(),
        )
        records = direct_pair_records(pair)
        _write_manifests(records, separation_dir)
        return pair, records, "DIRECT_PAIR"

    if project_dir is None:
        raise DocumentPairResolutionError(
            "Provide either a project folder or both --geotechnical and --structural"
        )
    project_dir = project_dir.resolve()
    if not project_dir.is_dir():
        raise ValueError(f"Project input must be an existing directory: {project_dir}")
    records = classify_project(
        project_dir,
        separation_dir,
        mode=separation_mode,
        overrides=load_overrides(overrides_path),
        overwrite=overwrite,
    )
    pair = resolve_classified_pair(records, project_dir, workspace=Path.cwd())
    pair = materialize_pair(
        pair,
        separation_dir,
        mode=separation_mode,
        workspace=Path.cwd(),
    )
    return pair, records, "FOLDER_FALLBACK"


def run_pipeline(
    project_dir: Optional[Path],
    output_dir: Path,
    *,
    geotechnical_pdf: Optional[Path] = None,
    structural_pdf: Optional[Path] = None,
    project_id: Optional[str] = None,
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
    integrated_ocr: Optional[IntegratedOCRConfig] = None,
    ocr_cache: Optional[Path] = None,
    ocr_resume_from: Optional[Path] = None,
    extract_evidence: bool = False,
) -> dict[str, Any]:
    """Execute the pipeline for exactly one confirmed report pair."""
    output_dir = output_dir.resolve()
    if project_dir is not None and (output_dir == project_dir.resolve() or output_dir in project_dir.resolve().parents):
        raise ValueError("Pipeline output directory cannot be or contain the project input directory")
    for source in (geotechnical_pdf, structural_pdf):
        if source is not None and output_dir in source.resolve().parents:
            raise ValueError("Pipeline output must not contain original input PDFs; choose a separate output")
    if separation_mode not in {"copy", "hardlink"}:
        raise ValueError("Pipeline separation mode must be copy or hardlink")
    if native_text_threshold < 0:
        raise ValueError("Native text threshold must be non-negative")
    if max_candidates_per_side <= 0:
        raise ValueError("Maximum candidates per side must be positive")
    if ocr and integrated_ocr is not None:
        raise ValueError("Choose legacy --ocr or --ocr-engine paddle, not both")
    if ocr_resume_from is not None and integrated_ocr is None:
        raise ValueError("OCR resume requires integrated OCR")
    if ocr_resume_from is not None:
        previous = ocr_resume_from.resolve()
        destination = output_dir.resolve()
        if previous == destination or previous in destination.parents or destination in previous.parents:
            raise ValueError("Resume requires a fresh non-overlapping output")
    if extract_evidence and integrated_ocr is None:
        raise ValueError("--extract-evidence requires --ocr-engine paddle and its token citations")
    if not extract_evidence and (output_dir / "normalized_evidence").exists():
        raise ValueError("Use a fresh output directory when disabling evidence extraction")
    if integrated_ocr is None and (output_dir / "ocr_stages").exists():
        raise ValueError("Use a fresh output directory when switching away from integrated OCR")
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(
            "Output directory is not empty; use --overwrite to replace generated "
            f"outputs: {output_dir}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    separation_dir = output_dir / "separated_documents"
    pair, records, input_mode = _prepare_pair(
        project_dir,
        separation_dir,
        geotechnical_pdf=geotechnical_pdf,
        structural_pdf=structural_pdf,
        project_id=project_id,
        separation_mode=separation_mode,
        overrides_path=overrides_path,
        overwrite=overwrite,
    )

    extractor_args = [
        str(separation_dir / "confirmed_pair"),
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
    ocr_summary = None
    if integrated_ocr is None:
        extractor_status = extractor_main(extractor_args)
        if extractor_status != 0:
            raise RuntimeError(
                f"Baseline candidate extraction failed with status {extractor_status}"
            )
    else:
        ocr_summary = run_pair_ocr(
            pair, output_dir, workspace=Path.cwd(), config=integrated_ocr,
            cache_root=ocr_cache or Path("outputs/ocr_engine_cache"),
            overwrite=overwrite, progress=True, resume_from=ocr_resume_from,
        )

    page_inventory = output_dir / "page_inventory.csv"
    candidate_file = output_dir / "evidence_candidates.jsonl"
    pages, candidates = load_inputs(page_inventory, candidate_file)
    comparisons = build_inventory(
        pages,
        candidates,
        max_candidates_per_side=max_candidates_per_side,
    )
    write_outputs(comparisons, output_dir / "comparisons")
    evidence_summary = extract_run(
        output_dir, output_dir / "normalized_evidence", workspace=Path.cwd(), overwrite=overwrite,
        allow_holdout=bool(integrated_ocr and integrated_ocr.allow_holdout),
    ) if extract_evidence else None

    category_counts: dict[str, int] = {}
    for record in records:
        category_counts[record.separation_category] = (
            category_counts.get(record.separation_category, 0) + 1
        )
    status_counts: dict[str, int] = {}
    for comparison in comparisons:
        status = comparison["status"]
        status_counts[status] = status_counts.get(status, 0) + 1

    summary = {
        "project_id": pair.project_id,
        "project_directory": str(project_dir.resolve()) if project_dir else None,
        "output_directory": str(output_dir),
        "input_mode": input_mode,
        "document_pair_manifest": str(
            separation_dir / "document_pair_manifest.json"
        ),
        "settings": {
            "separation_mode": separation_mode,
            "ocr_enabled": ocr or integrated_ocr is not None,
            "ocr_engine": "paddle" if integrated_ocr is not None else "legacy_tesseract" if ocr else None,
            "ocr_language": integrated_ocr.language if integrated_ocr else ocr_language if ocr else None,
            "ocr_dpi": integrated_ocr.render.dpi if integrated_ocr else ocr_dpi if ocr else None,
            "native_text_threshold": integrated_ocr.selection.min_native_text_chars if integrated_ocr else native_text_threshold,
            "strict": strict,
            "max_candidates_per_side": max_candidates_per_side,
            "extract_evidence": extract_evidence,
            "overrides_file": (
                str(overrides_path.resolve()) if overrides_path else None
            ),
        },
        "pair": {
            "selection_method": pair.selection_method,
            "geotechnical_document_id": pair.geotechnical.document_id,
            "structural_document_id": pair.structural.document_id,
        },
        "separation": {
            "documents": len(records),
            "selected_documents": 2,
            "classified_selected_documents": sum(
                record.separation_category
                in {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET"}
                for record in records
            ),
            "duplicate_documents": sum(
                record.separation_category == "DUPLICATE" for record in records
            ),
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
    if ocr_summary is not None:
        summary["ocr"] = {
            "run_summary": str(output_dir / "ocr_run_summary.json"),
            "page_count": ocr_summary["page_count"], "token_count": ocr_summary["token_count"],
            "review_count": ocr_summary["review_count"], "status_counts": ocr_summary["status_counts"],
        }
    if evidence_summary is not None:
        summary["evidence"] = {
            "run_summary": str(output_dir / "normalized_evidence/evidence_extraction_summary.json"),
            "record_count": evidence_summary["record_count"],
            "status_counts": evidence_summary["status_counts"],
        }
    _atomic_json(output_dir / "pipeline_summary.json", summary)
    if strict and ocr_summary is not None and ocr_summary["status_counts"].get("FAILED", 0):
        raise RuntimeError("Integrated OCR has failed pages; completed artifacts and summary were preserved")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        help="Fallback project directory; classification must resolve exactly one pair",
    )
    parser.add_argument(
        "--geotechnical",
        type=Path,
        help="Explicit geotechnical report PDF (primary input mode)",
    )
    parser.add_argument(
        "--structural",
        type=Path,
        help="Explicit structural report/drawing PDF (primary input mode)",
    )
    parser.add_argument(
        "--project-id",
        help="Stable project identifier for explicit-pair mode",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Directory for all pipeline artifacts",
    )
    parser.add_argument(
        "--separation-mode",
        choices=("copy", "hardlink"),
        default="copy",
    )
    parser.add_argument(
        "--overrides",
        type=Path,
        help="Fallback classifier JSON mapping relative PDF paths to document types",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace this pipeline's generated outputs",
    )
    parser.add_argument(
        "--ocr",
        action="store_true",
        help="OCR only pages with insufficient native text",
    )
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--ocr-dpi", type=int, default=300)
    parser.add_argument("--tessdata", type=Path)
    parser.add_argument("--ocr-engine", choices=("paddle",), help="Opt-in integrated Modules 3–8; separate from legacy --ocr")
    parser.add_argument("--extract-evidence", action="store_true", help="Module 9: grounded explicit-text evidence; requires integrated OCR")
    parser.add_argument("--ocr-secondary", choices=("doctr", "tesseract", "none"), default="doctr")
    parser.add_argument("--ocr-tables", action="store_true", help="Enable the selected optional table backend")
    parser.add_argument('--ocr-table-backend', choices=('pp_structure', 'ruled'), default='pp_structure',
                        help='ruled uses visible closed cells and existing OCR, not PP-Structure')
    parser.add_argument("--ocr-tesseract-fallback", action="store_true")
    parser.add_argument("--ocr-page", action="append", default=[], help="Bound/force OCR to role:N, e.g. geotechnical:14; repeatable")
    parser.add_argument('--ocr-full-structural', action='store_true',
                        help='Explicitly select the default unguided structural OCR behavior')
    parser.add_argument('--ocr-geotechnical-guided', action='store_true',
                        help='Opt in to geotechnical-guided structural retrieval for paired reports')
    parser.add_argument("--ocr-cache", type=Path, default=Path("outputs/ocr_engine_cache"))
    parser.add_argument("--ocr-resume-from", type=Path, help="Reuse policy-matching checkpoints from a previous run into a fresh output")
    parser.add_argument("--ocr-paddle-cache", type=Path, default=Path("outputs/paddlex_cache"))
    parser.add_argument("--ocr-doctr-cache", type=Path, default=Path("outputs/doctr_cache"))
    parser.add_argument("--ocr-max-pixels", type=int, default=160_000_000)
    parser.add_argument("--ocr-max-crop-pixels", type=int, default=16_000_000)
    parser.add_argument("--ocr-allow-holdout", action="store_true", help="Final evaluation only; do not use for development")
    parser.add_argument("--native-text-threshold", type=int, default=80)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--max-candidates-per-side", type=int, default=20)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.ocr_full_structural and args.ocr_geotechnical_guided:
            raise ValueError('Choose full structural OCR or geotechnical guidance, not both')
        if not args.ocr_engine and (args.ocr_page or args.ocr_tables or args.ocr_tesseract_fallback or args.ocr_allow_holdout or args.ocr_resume_from or args.ocr_full_structural or args.ocr_geotechnical_guided):
            raise ValueError("Integrated OCR options require --ocr-engine paddle")
        integrated_config = IntegratedOCRConfig(
            render=RenderConfig(dpi=args.ocr_dpi, max_pixel_count=args.ocr_max_pixels),
            selection=OCRSelectionPolicy(min_native_text_chars=args.native_text_threshold),
            secondary=args.ocr_secondary, enable_tables=args.ocr_tables, table_backend=args.ocr_table_backend,
            tesseract_fallback=args.ocr_tesseract_fallback, language=args.ocr_language,
            tessdata=str(args.tessdata.resolve()) if args.tessdata else None,
            selected_pages=tuple(args.ocr_page), allow_holdout=args.ocr_allow_holdout,
            geotechnical_guided=args.ocr_geotechnical_guided,
            max_crop_pixels=args.ocr_max_crop_pixels,
            paddle_cache=str(args.ocr_paddle_cache), doctr_cache=str(args.ocr_doctr_cache),
        ) if args.ocr_engine else None
        summary = run_pipeline(
            args.input,
            args.output,
            geotechnical_pdf=args.geotechnical,
            structural_pdf=args.structural,
            project_id=args.project_id,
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
            integrated_ocr=integrated_config, ocr_cache=args.ocr_cache, ocr_resume_from=args.ocr_resume_from,
            extract_evidence=args.extract_evidence,
        )
    except (
        DocumentPairResolutionError,
        ValueError,
        FileExistsError,
        RuntimeError,
    ) as error:
        raise SystemExit(str(error)) from error
    print(
        "Pipeline complete: "
        + json.dumps(
            {
                "input_mode": summary["input_mode"],
                "documents": summary["separation"]["documents"],
                "pair_documents": summary["separation"]["selected_documents"],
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
