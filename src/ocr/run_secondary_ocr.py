"""Module 7: selectively reread Module 6 regions and record disagreements."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from .disagreement import ComparisonConfig, compare_region_tokens, selection_reasons
from .doctr_backend import DocTRBackend, DocTRConfig
from .models import OCRPageContext, OCRPageStatus, OCRToken
from .regions import DocumentRegion, RegionRoute, RegionSource, RegionType, crop_region
from .rendering import sha256_file
from .run_paddleocr import load_render
from .run_region_processing import _atomic_write, load_render_records
from .secondary_backend import SecondaryOCRBackend, SecondaryRegionInput
from .tesseract_backend import TesseractConfig, TesseractRegionBackend


INPUT_FILES = ("region_page_results.jsonl", "ocr_regions.jsonl", "region_tokens.jsonl")
OUTPUT_FILES = (
    "secondary_page_results.jsonl", "secondary_region_results.jsonl", "secondary_tokens.jsonl",
    "ocr_comparisons.jsonl", "primary_token_decisions.jsonl", "secondary_run.json",
)


def _jsonl(path: Path) -> list[dict]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if any(not isinstance(record, dict) for record in records):
        raise ValueError(f"Expected object records in {path}")
    return records


def load_region_input(directory: Path):
    pages = _jsonl(directory / INPUT_FILES[0])
    if not pages:
        raise ValueError("Module 6 page artifact is empty")
    contexts = {}
    for page in pages:
        context = OCRPageContext.from_dict(page["context"])
        OCRPageStatus(page["status"])
        key = (context.document_id, context.page_number)
        if key in contexts:
            raise ValueError("Duplicate Module 6 page context")
        contexts[key] = context
    regions = []
    for record in _jsonl(directory / INPUT_FILES[1]):
        values = dict(record)
        values["polygon_pdf"] = tuple(tuple(point) for point in values["polygon_pdf"])
        values["token_ids"] = tuple(values["token_ids"])
        values["region_type"] = RegionType(values["region_type"])
        values["route"] = RegionRoute(values["route"])
        values["source"] = RegionSource(values["source"])
        region = DocumentRegion(**values)
        if (region.document_id, region.page_number) not in contexts:
            raise ValueError("Orphan Module 6 region")
        regions.append(region)
    region_map = {region.region_id: region for region in regions}
    if len(region_map) != len(regions):
        raise ValueError("Duplicate Module 6 region ID")
    tokens = tuple(OCRToken.from_dict(record) for record in _jsonl(directory / INPUT_FILES[2]))
    if len({token.token_id for token in tokens}) != len(tokens):
        raise ValueError("Duplicate Module 6 token ID")
    for token in tokens:
        region = region_map.get(token.region_id)
        if region is None or (token.document_id, token.page_number, token.region_type) != (
            region.document_id, region.page_number, region.region_type.value
        ) or token.region_polygon_pdf != region.polygon_pdf:
            raise ValueError("Module 6 token region provenance disagrees")
    token_map = {token.token_id: token for token in tokens}
    for region in regions:
        if any(identifier not in token_map or token_map[identifier].region_id != region.region_id
               for identifier in region.token_ids):
            raise ValueError("Module 6 region refers to missing or misplaced tokens")
    return pages, contexts, tuple(regions), tokens


def run_secondary_regions(
    directory: Path, render_manifest: Path, *, workspace: Path, crop_cache: Path,
    backend_factory: Callable[[], SecondaryOCRBackend], config: ComparisonConfig,
    fallback_factory: Callable[[], SecondaryOCRBackend] | None = None,
    selected_region_ids: set[str] | None = None, allow_holdout: bool = False,
    max_crop_pixels: int = 16_000_000, progress: bool = False,
    checkpoints=None,
) -> dict:
    if max_crop_pixels <= 0:
        raise ValueError("max_crop_pixels must be positive")
    pages, contexts, regions, primary_tokens = load_region_input(directory)
    render_records = load_render_records(render_manifest)
    if selected_region_ids is not None and selected_region_ids - {region.region_id for region in regions}:
        raise ValueError("Requested region IDs are absent from the Module 6 input")
    page_map = {(page["context"]["document_id"], page["context"]["page_number"]): page for page in pages}
    tokens_by_region = {region.region_id: tuple(token for token in primary_tokens if token.region_id == region.region_id)
                        for region in regions}
    region_results, comparisons, secondary_tokens = [], [], []
    backend = fallback = None
    restored_backends = []
    for region in sorted(regions, key=lambda value: (value.document_id, value.page_number, value.region_id)):
        restored = checkpoints.load(region.region_id) if checkpoints is not None else None
        if restored is not None:
            region_results.append(restored["record"])
            comparisons.extend(restored["comparisons"])
            secondary_tokens.extend(OCRToken.from_dict(t) for t in restored["tokens"])
            restored_backends.extend(restored["backends"])
            checkpoints.save(region.region_id, restored, reusable=True)
            continue
        c0, t0 = len(comparisons), len(secondary_tokens)
        primary = tokens_by_region[region.region_id]
        page = page_map[(region.document_id, region.page_number)]
        reasons = selection_reasons(region, primary, config, forced=selected_region_ids is not None and region.region_id in selected_region_ids)
        selected = bool(reasons) and (selected_region_ids is None or region.region_id in selected_region_ids)
        record = {
            "region_id": region.region_id, "document_id": region.document_id,
            "page_number": region.page_number, "selection_reasons": list(reasons),
            "selected": selected, "status": "SKIPPED", "skip_reason": None,
            "attempts": [], "warnings": [], "secondary_token_ids": [],
            "crop_id": None, "crop_image_sha256": None, "render_id": page.get("render_id"),
            "crop_image_path": None, "crop_offset_pixels": None, "crop_size_pixels": None,
        }
        if page["status"] == "FAILED":
            record["skip_reason"] = "UPSTREAM_PAGE_FAILED"
        elif not selected:
            record["skip_reason"] = "NOT_SELECTED"
        else:
            try:
                render_record = render_records.get(page.get("render_id"))
                if render_record is None:
                    raise ValueError("Missing matching Module 3 render")
                if render_record.get("split") == "HOLDOUT" and not allow_holdout:
                    record["skip_reason"] = "HOLDOUT_PROTECTED"
                    region_results.append(record)
                    continue
                if render_record.get("document_id") != region.document_id:
                    raise ValueError("Render document identity disagrees with the region")
                image, render = load_render(render_record, workspace)
                context = contexts[(region.document_id, region.page_number)]
                if render.page_number != context.page_number or (
                    render.page_width_points, render.page_height_points
                ) != (context.page_width_points, context.page_height_points):
                    raise ValueError("Render page identity or dimensions disagree")
                # Guard before crop allocation, then verify the actual dimensions.
                xs, ys = zip(*render.transform.pdf_to_pixel_polygon(region.polygon_pdf))
                if (max(xs) - min(xs) + 2) * (max(ys) - min(ys) + 2) > max_crop_pixels:
                    raise ValueError("Region exceeds --max-crop-pixels; use smaller upstream regions")
                crop = crop_region(image, render, region, crop_cache / render.render_id)
                request = SecondaryRegionInput(context, region, crop, render)
                request.validate()
                record.update({"crop_id": crop.crop_id, "crop_image_sha256": crop.image_sha256,
                               "crop_image_path": str(crop.image_path.resolve()),
                               "crop_offset_pixels": [crop.x, crop.y],
                               "crop_size_pixels": [crop.width, crop.height]})
                if progress:
                    print(f"Secondary OCR page {region.page_number}, region {region.region_id}: {', '.join(reasons)}", flush=True)
                result = None
                if backend is None:
                    backend = backend_factory()
                try:
                    result = backend.process_region(request)
                    record["attempts"].append({"engine": backend.method, "status": "SUCCEEDED" if result.tokens else "NO_TEXT"})
                    record["warnings"].extend(result.warnings)
                except Exception as error:
                    record["attempts"].append({"engine": backend.method, "status": "FAILED", "error": f"{type(error).__name__}: {error}"})
                if (result is None or not result.tokens) and fallback_factory is not None:
                    if fallback is None:
                        fallback = fallback_factory()
                    try:
                        result = fallback.process_region(request)
                        record["attempts"].append({"engine": fallback.method, "status": "SUCCEEDED" if result.tokens else "NO_TEXT"})
                        record["warnings"].extend(result.warnings)
                    except Exception as error:
                        record["attempts"].append({"engine": fallback.method, "status": "FAILED", "error": f"{type(error).__name__}: {error}"})
                failed = result is None
                tokens = result.tokens if result is not None else ()
                record['retry_attempts'] = list(result.retry_attempts) if result is not None else []
                decisions = compare_region_tokens(region, primary, tokens, config, secondary_failed=failed)
                comparisons.extend(decisions)
                secondary_tokens.extend(tokens)
                record["secondary_token_ids"] = [token.token_id for token in tokens]
                record["status"] = "FAILED" if failed else (
                    "REVIEW_REQUIRED" if any(item["review_action"] != "KEEP_PRIMARY" for item in decisions) else "SUCCEEDED"
                )
                if record["warnings"] and record["status"] == "SUCCEEDED":
                    record["status"] = "PARTIAL"
            except (KeyboardInterrupt, SystemExit) as error:
                record["status"] = "FAILED"
                record["warnings"].append(f"INTERRUPTED:{type(error).__name__}")
                if checkpoints is not None:
                    checkpoints.save(region.region_id, {"record": record, "comparisons": [], "tokens": [], "backends": []}, reusable=False)
                raise
            except Exception as error:
                record["status"] = "FAILED"
                record["warnings"].append(f"SECONDARY_REGION_FAILED:{type(error).__name__}:{error}")
                comparisons.extend(compare_region_tokens(region, primary, (), config, secondary_failed=True))
        region_results.append(record)
        if checkpoints is not None:
            checkpoints.save(region.region_id, {"record": record, "comparisons": comparisons[c0:],
                "tokens": [t.to_dict() for t in secondary_tokens[t0:]],
                "backends": [item.provenance() for item in (backend, fallback) if item is not None]},
                reusable=record["status"] != "FAILED")
    decisions_by_token = {
        identifier: comparison for comparison in comparisons for identifier in comparison["primary_token_ids"]
    }
    primary_decisions = []
    for token in primary_tokens:
        comparison = decisions_by_token.get(token.token_id)
        primary_decisions.append({
            "token_id": token.token_id, "document_id": token.document_id, "page_number": token.page_number,
            "region_id": token.region_id, "comparison_id": comparison["comparison_id"] if comparison else None,
            "agreement": comparison["agreement"] if comparison else "UNCHECKED",
            "review_action": comparison["review_action"] if comparison else "UNCHECKED",
            "chosen": comparison is not None and token.token_id in comparison["chosen_token_ids"],
        })
    page_results = []
    for page in pages:
        context = page["context"]
        matches = [record for record in region_results if (record["document_id"], record["page_number"]) == (context["document_id"], context["page_number"])]
        status = page["status"]
        if status not in {"FAILED", "REVIEW_REQUIRED"}:
            if any(record["status"] == "FAILED" for record in matches):
                status = "PARTIAL"
            elif any(record["status"] == "REVIEW_REQUIRED" or record["skip_reason"] == "HOLDOUT_PROTECTED" for record in matches):
                status = "REVIEW_REQUIRED"
            elif any(record["status"] == "PARTIAL" for record in matches):
                status = "PARTIAL"
        page_results.append({"context": context, "render_id": page.get("render_id"),
                             "upstream_status": page["status"], "status": status,
                             "warnings": page.get("warnings", []),
                             "upstream_processing_error": page.get("processing_error"),
                             "checked_region_count": sum(record["status"] != "SKIPPED" for record in matches),
                             "unchecked_region_count": sum(record["status"] == "SKIPPED" for record in matches)})
    return {"pages": page_results, "regions": region_results, "tokens": [token.to_dict() for token in secondary_tokens],
            "comparisons": comparisons, "decisions": primary_decisions,
            "backends": list({json.dumps(item, sort_keys=True): item for item in
                restored_backends + [item.provenance() for item in (backend, fallback) if item is not None]}.values())}


def validate_output(output: Path, directory: Path, overwrite: bool) -> None:
    if output.resolve() == directory.resolve():
        raise ValueError("Module 7 outputs must use a separate directory")
    if output.exists() and any(output.iterdir()):
        if not overwrite:
            raise ValueError("Output directory is not empty; use --overwrite intentionally")
        unexpected = [path.name for path in output.iterdir() if path.name not in OUTPUT_FILES or not path.is_file()]
        if unexpected:
            raise ValueError(f"Refusing to overwrite unrelated entries: {unexpected}")


def write_outputs(result: dict, output: Path, *, directory: Path, render_manifest: Path,
                  config: ComparisonConfig, settings: dict, overwrite: bool = False) -> None:
    validate_output(output, directory, overwrite)
    output.mkdir(parents=True, exist_ok=True)
    for filename, key in zip(OUTPUT_FILES[:-1], ("pages", "regions", "tokens", "comparisons", "decisions")):
        _atomic_write(output / filename, "".join(json.dumps(item, sort_keys=True) + "\n" for item in result[key]))
    summary = {
        "schema_version": 1, "result_schema": "TRACE_C_SECONDARY_OCR_V1",
        "input_sha256": {name: sha256_file(directory / name) for name in INPUT_FILES},
        "render_manifest_sha256": sha256_file(render_manifest),
        "comparison_config": asdict(config), "comparison_config_id": config.config_id,
        "settings": settings, "backends": result["backends"], "page_count": len(result["pages"]),
        "secondary_token_count": len(result["tokens"]),
        "region_status_counts": dict(sorted(Counter(item["status"] for item in result["regions"]).items())),
        "agreement_counts": dict(sorted(Counter(item["agreement"] for item in result["comparisons"]).items())),
        "action_counts": dict(sorted(Counter(item["review_action"] for item in result["comparisons"]).items())),
        "unchecked_primary_token_count": sum(item["agreement"] == "UNCHECKED" for item in result["decisions"]),
    }
    _atomic_write(output / OUTPUT_FILES[-1], json.dumps(summary, sort_keys=True, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regions", type=Path, required=True, help="Module 6 output directory")
    parser.add_argument("--render-manifest", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--backend", choices=("doctr", "tesseract"), default="doctr")
    parser.add_argument("--tesseract-fallback", action="store_true")
    parser.add_argument("--tessdata", type=str)
    parser.add_argument("--language", default="eng")
    parser.add_argument("--model-cache", type=Path, default=Path("outputs/doctr_cache"))
    parser.add_argument("--region-cache", type=Path, default=Path("outputs/ocr_region_cache"))
    parser.add_argument("--region-id", action="append", default=None)
    parser.add_argument("--low-confidence-threshold", type=float, default=0.90)
    parser.add_argument("--critical-confidence-threshold", type=float, default=0.95)
    parser.add_argument("--low-confidence-only", action="store_true")
    parser.add_argument("--max-crop-pixels", type=int, default=16_000_000)
    parser.add_argument("--allow-holdout", action="store_true")
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument('--no-adaptive-retries', action='store_true')
    parser.add_argument('--adaptive-max-words', type=int, default=48)
    parser.add_argument('--adaptive-max-seconds', type=float, default=20.)
    parser.add_argument("--device", choices=("cpu", "cuda", "mps"), default="cpu")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    # Check output safety before starting costly inference.
    validate_output(args.output, args.regions, args.overwrite)
    config = ComparisonConfig(args.low_confidence_threshold, args.critical_confidence_threshold,
                              check_critical_regions=not args.low_confidence_only)
    from .adaptive import AdaptiveConfig
    doctr_config = DocTRConfig(device=args.device, cpu_threads=args.cpu_threads,
        adaptive=AdaptiveConfig(enabled=not args.no_adaptive_retries,
                                max_words=args.adaptive_max_words, max_seconds=args.adaptive_max_seconds))
    tess_config = TesseractConfig(language=args.language, tessdata=args.tessdata)
    make_doctr = lambda: DocTRBackend(doctr_config, model_cache=args.model_cache)
    make_tesseract = lambda: TesseractRegionBackend(tess_config)
    result = run_secondary_regions(
        args.regions, args.render_manifest, workspace=args.workspace, crop_cache=args.region_cache,
        backend_factory=make_doctr if args.backend == "doctr" else make_tesseract,
        fallback_factory=make_tesseract if args.tesseract_fallback and args.backend == "doctr" else None,
        config=config, selected_region_ids=set(args.region_id) if args.region_id else None,
        allow_holdout=args.allow_holdout, max_crop_pixels=args.max_crop_pixels, progress=True,
    )
    settings = {"backend": args.backend, "tesseract_fallback": args.tesseract_fallback,
                "allow_holdout": args.allow_holdout, "max_crop_pixels": args.max_crop_pixels,
                "selected_region_ids": sorted(args.region_id) if args.region_id else None}
    write_outputs(result, args.output, directory=args.regions, render_manifest=args.render_manifest,
                  config=config, settings=settings, overwrite=args.overwrite)
    actions = Counter(item["review_action"] for item in result["comparisons"])
    print(f"Secondary OCR completed: {len(result['tokens'])} tokens; actions={dict(actions)}; output={args.output}")
    return 1 if any(item["status"] == "FAILED" for item in result["regions"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
