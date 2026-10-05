"""Frozen, bounded local-backend evaluation on real native-reference crops."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import sys
import time

from src.evidence.extract_evidence import digest, read_jsonl
from src.ocr.artifacts import jsonl
from src.ocr.disagreement import ComparisonConfig, _reading
from src.ocr.doctr_backend import DocTRBackend, DocTRConfig
from src.ocr.models import OCRPageContext
from src.ocr.paddle_backend import PaddleOCRBackend, PaddleOCRConfig
from src.ocr.regions import DocumentRegion, RegionRoute, RegionSource, RegionType, crop_region
from src.ocr.rendering import RenderConfig, render_pdf_page
from src.ocr.run_paddleocr import _atomic_write, model_artifact_hashes
from src.ocr.secondary_backend import SecondaryRegionInput
from src.ocr.tesseract_backend import TesseractConfig, TesseractRegionBackend
from src.ocr.validate_benchmark import validate_benchmark
from .metrics import polygon_iou, summarize, text_scores, threshold_grid


def peak_rss() -> int:
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)
    except ImportError:
        return 0


def policy(benchmark: Path, controls_per_page: int = 8) -> dict:
    if controls_per_page <= 0:
        raise ValueError("controls_per_page must be positive")
    return {"schema_version": 1, "scope": "REFERENCE_LOCALIZED_NATIVE_CONTROL_CROPS",
            "manifest_sha256": digest(benchmark / "benchmark_manifest.jsonl"),
            "reference_sha256": digest(benchmark / "ocr_reference.jsonl"),
            "code_sha256": {str(p.relative_to(Path(__file__).parents[2])): digest(p)
                            for folder in ("evaluation", "ocr") for p in sorted((Path(__file__).parents[1] / folder).glob("*.py"))},
            "controls_per_page": controls_per_page, "selection": "annotation_id ascending, independent of text/confidence",
            "padding_points": 4., "render": asdict(RenderConfig()),
            "max_crop_pixels": 4_000_000,
            "paddle": asdict(PaddleOCRConfig()), "doctr": asdict(DocTRConfig()),
            "tesseract": asdict(TesseractConfig()), "comparison": asdict(ComparisonConfig()),
            "backends": ["paddle", "doctr", "tesseract"], "cloud_enabled": False,
            "localization_iou_threshold": .5, "threshold_grid": [.90, .95, .98, 1.0],
            "minimum_calibration_support": 299, "production_policy_changed": False}


def run(benchmark: Path, output: Path, *, phase: str, workspace: Path | None = None,
        frozen_policy: Path | None = None, controls_per_page: int = 8, factories: dict | None = None) -> dict:
    workspace = (workspace or Path.cwd()).resolve()
    benchmark, output = benchmark.resolve(), output.resolve()
    if phase not in {"DEVELOPMENT", "HOLDOUT"}:
        raise ValueError("Phase must be DEVELOPMENT or HOLDOUT")
    if output == benchmark or output in benchmark.parents:
        raise ValueError("Output cannot replace or contain the benchmark")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError("Use a fresh evaluation output directory; frozen runs are not overwritten")
    expected = policy(benchmark, controls_per_page)
    if phase == "HOLDOUT":
        if frozen_policy is None:
            raise ValueError("Holdout requires a policy frozen by completed development evaluation")
        frozen = json.loads(frozen_policy.read_text())
        if frozen["policy"] != expected:
            raise ValueError("Code, references or settings changed since policy freeze")
        development_report = frozen_policy.parent / "evaluation_report.json"
        if digest(development_report) != frozen["development_report_sha256"]:
            raise ValueError("Development evaluation does not match the frozen policy")
        if json.loads(development_report.read_text())["phase"] != "DEVELOPMENT":
            raise ValueError("Only a development run can freeze settings")
    validation = validate_benchmark(benchmark, workspace=workspace)
    if not validation["benchmark_ready"]:
        raise ValueError("Benchmark readiness gate failed")
    manifest = read_jsonl(benchmark / "benchmark_manifest.jsonl")
    references = {r["benchmark_page_id"]: r for r in read_jsonl(benchmark / "ocr_reference.jsonl")}
    selected = [r for r in manifest if r["split"] == phase]
    if not selected:
        raise ValueError("No pages for this evaluation phase")
    for page in selected:
        if output in (workspace / page["source_pdf"]).resolve().parents:
            raise ValueError("Output cannot contain a source PDF")
    output.mkdir(parents=True, exist_ok=True)
    _atomic_write(output / "evaluation_policy.json", json.dumps(expected, sort_keys=True, indent=2) + "\n")
    if phase == "HOLDOUT":
        _atomic_write(output / "development_freeze.json", frozen_policy.read_text())
    factories = factories or {
        "paddle": lambda: PaddleOCRBackend(PaddleOCRConfig(**expected["paddle"])),
        "doctr": lambda: DocTRBackend(DocTRConfig(**expected["doctr"]), model_cache=workspace / "outputs/doctr_cache"),
        "tesseract": lambda: TesseractRegionBackend(TesseractConfig(**expected["tesseract"])),
    }
    if set(factories) != set(expected["backends"]):
        raise ValueError("All frozen backends must have a factory")
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(workspace / "outputs/paddlex_cache")
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    engines, unavailable, rows, raw, coverage = {}, {}, [], [], []
    started = time.perf_counter()
    for page in sorted(selected, key=lambda p: p["benchmark_page_id"]):
        ref = references[page["benchmark_page_id"]]
        annotations = sorted(ref["annotations"], key=lambda a: a["annotation_id"])[:controls_per_page]
        coverage.append({"benchmark_page_id": page["benchmark_page_id"], "project_id": page["project_id"],
                         "reference_status": ref["reference_status"], "available_annotations": len(ref["annotations"]),
                         "selected_annotations": len(annotations), "status": "UNSCORED_CHALLENGE" if not annotations else "BOUNDED_NATIVE_CONTROL"})
        if not annotations:
            continue
        print(f"Evaluation {phase}: {page['project_id']} page {page['page_number']} ({len(annotations)} controls)", flush=True)
        try:
            rendered = render_pdf_page(workspace / page["source_pdf"], int(page["page_number"]), output / "renders", config=RenderConfig(**expected["render"]))
        except Exception as error:
            coverage[-1].update(status="RENDER_FAILED", error=f"{type(error).__name__}: {error}")
            for annotation in annotations:
                for name in expected["backends"]:
                    rows.append({"benchmark_page_id": page["benchmark_page_id"], "annotation_id": annotation["annotation_id"],
                                 "backend": name, "page_type": page["document_type"], "status": "RENDER_FAILED",
                                 "error": coverage[-1]["error"], "inference_seconds": 0., "process_peak_rss_bytes": peak_rss()})
            continue
        context = OCRPageContext(page["document_id"], Path(page["source_pdf"]).name, int(page["page_number"]),
                                 float(page["page_width_points"]), float(page["page_height_points"]), page["document_type"], page.get("sheet"))
        for annotation in annotations:
            xs, ys = zip(*annotation["polygon_pdf"])
            left, right = max(0, min(xs) - 4), min(context.page_width_points, max(xs) + 4)
            top, bottom = max(0, min(ys) - 4), min(context.page_height_points, max(ys) + 4)
            region = DocumentRegion("region-" + annotation["annotation_id"], context.document_id, context.page_number,
                                    RegionType.OTHER_TEXT, RegionRoute.PADDLEOCR_TEXT,
                                    ((left, top), (right, top), (right, bottom), (left, bottom)),
                                    RegionSource.TRACE_C_HEURISTIC, None, "REFERENCE_LOCALIZED_EVALUATION_ONLY", ())
            pixel_left, pixel_top = rendered.metadata.transform.pdf_to_pixel_point((left, top))
            pixel_right, pixel_bottom = rendered.metadata.transform.pdf_to_pixel_point((right, bottom))
            pixels = (math.ceil(pixel_right) - math.floor(pixel_left)) * (math.ceil(pixel_bottom) - math.floor(pixel_top))
            if pixels > expected["max_crop_pixels"]:
                for name in expected["backends"]:
                    rows.append({"benchmark_page_id": page["benchmark_page_id"], "annotation_id": annotation["annotation_id"],
                                 "backend": name, "page_type": page["document_type"], "status": "CROP_BUDGET_EXCEEDED",
                                 "error": f"{pixels} crop pixels exceeds frozen budget {expected['max_crop_pixels']}",
                                 "inference_seconds": 0., "process_peak_rss_bytes": peak_rss()})
                continue
            print(f"  Control {annotation['annotation_id']} ({pixels} pixels)", flush=True)
            crop = crop_region(rendered.image_path, rendered.metadata, region, output / "crops")
            request = SecondaryRegionInput(context, region, crop, rendered.metadata)
            for name in expected["backends"]:
                print(f"    Backend {name}", flush=True)
                begin = time.perf_counter()
                row = {"benchmark_page_id": page["benchmark_page_id"], "annotation_id": annotation["annotation_id"],
                       "project_id": page["project_id"], "split": phase, "document_sha256": page["document_sha256"],
                       "source_pdf": page["source_pdf"], "page_number": context.page_number,
                       "page_type": context.document_type, "backend": name, "crop_sha256": crop.image_sha256,
                       "reference_text": annotation["text"], "reference_polygon_pdf": annotation["polygon_pdf"]}
                try:
                    if name in unavailable:
                        raise RuntimeError(unavailable[name])
                    if name not in engines:
                        try:
                            engines[name] = factories[name]()
                        except Exception as error:
                            unavailable[name] = f"{type(error).__name__}: {error}"
                            raise
                    engine = engines[name]
                    if name == "paddle":
                        result = engine.process_tile(crop.image_path, rendered.metadata, context, tile_id="tile-" + crop.crop_id,
                                    tile_sha256=crop.image_sha256, x=crop.x, y=crop.y, width=crop.width, height=crop.height, is_blank=False)
                        if result.processing_error:
                            raise RuntimeError(result.processing_error)
                    else:
                        result = engine.process_region(request)
                    tokens = result.tokens
                    text = _reading(tuple(tokens))
                    confidence = min((t.confidence for t in tokens), default=None)
                    if tokens:
                        x, y = zip(*(point for t in tokens for point in t.polygon_pdf))
                        envelope = ((min(x), min(y)), (max(x), min(y)), (max(x), max(y)), (min(x), max(y)))
                        iou = polygon_iou(annotation["polygon_pdf"], envelope)
                    else:
                        iou = 0.
                    row.update(status="SCORED", prediction_text=text, confidence=confidence,
                               polygon_iou=iou, detected=iou >= expected["localization_iou_threshold"],
                               warnings=list(result.warnings), **text_scores(annotation["text"], text))
                    raw.append({**{k: row[k] for k in ("benchmark_page_id", "annotation_id", "backend", "document_sha256", "crop_sha256")},
                                "tokens": [t.to_dict() for t in tokens]})
                except Exception as error:
                    row.update(status="BACKEND_UNAVAILABLE" if name in unavailable or "Install" in str(error) else "FAILED",
                               error=f"{type(error).__name__}: {error}")
                    if row["status"] == "BACKEND_UNAVAILABLE":
                        unavailable[name] = row["error"]
                row.update(inference_seconds=time.perf_counter() - begin, process_peak_rss_bytes=peak_rss())
                rows.append(row)
            # Publish completed attempts as we go; an interruption cannot be
            # mistaken for a completed run (the final report is written last).
            _atomic_write(output / "evaluation_cases.jsonl", jsonl(rows))
            _atomic_write(output / "evaluation_tokens.jsonl", jsonl(raw))
    groups = defaultdict(list)
    for row in rows:
        groups[(row["backend"], row["page_type"])].append(row)
    reports = {name: summarize([r for r in rows if r["backend"] == name]) for name in expected["backends"]}
    calibration = {name: threshold_grid([r for r in rows if r["backend"] == name], expected["threshold_grid"], expected["minimum_calibration_support"])
                   for name in expected["backends"]} if phase == "DEVELOPMENT" else None
    if policy(benchmark, controls_per_page) != expected:
        raise ValueError("References or code changed during evaluation; results are not frozen")
    for page in selected:
        if digest(workspace / page["source_pdf"]) != page["document_sha256"]:
            raise ValueError("Source changed during evaluation")
    provenance = {}
    for name, engine in engines.items():
        if name in unavailable:
            continue
        if name == "paddle":
            provenance[name] = {"engine_version": engine.engine_version, "runtime_versions": engine.runtime_versions,
                                "model_sha256": model_artifact_hashes(workspace / "outputs/paddlex_cache", engine.config)} if factories["paddle"] is not None and hasattr(engine, "config") else {"engine_version": engine.engine_version}
        else:
            provenance[name] = engine.provenance() if hasattr(engine, "provenance") else {"engine_version": engine.engine_version}
    if phase == "HOLDOUT" and provenance != frozen["backend_provenance"]:
        raise ValueError("Backend versions/model weights changed since development freeze")
    report = {"schema_version": 1, "phase": phase, "policy_sha256": digest(output / "evaluation_policy.json"),
              "backend_provenance": provenance,
              "coverage": coverage, "backends": reports, "by_backend_page_type": {"/".join(k): summarize(v) for k, v in groups.items()},
              "development_calibration": calibration, "runtime_seconds": time.perf_counter() - started,
              "unavailable_backends": unavailable, "evidence_precision": None, "evidence_recall": None,
              "release_ready": False, "completion_gate": "NOT_MET",
              "blockers": ["No independent evidence reference corpus: precision/recall cannot be measured",
                           "OCR-only challenge pages are unscored; critical holdout evidence accuracy is not proven",
                           "Bounded native-control crops cannot establish full-page detection recall or generalization",
                           "Calibration requires sufficient development support; no production thresholds changed"],
              "scope_notes": ["Reference-localized crops, not production region detection",
                              "IoU uses the enclosing polygon of predicted tokens, not a token-union mask",
                              "Critical metrics cover literal number/unit/symbol/qualifier sequences, including non-engineering numbers",
                              "Native references are real source text, not synthetic evidence",
                              "Timing includes cold initialization; memory is cumulative process high-water RSS",
                              "Metric rates are conditional on scored crops; failed/budget-limited attempts are counted separately",
                              "No cloud OCR; unavailable backends are never scored as successes"]}
    _atomic_write(output / "evaluation_cases.jsonl", jsonl(rows))
    _atomic_write(output / "evaluation_tokens.jsonl", jsonl(raw))
    report["output_sha256"] = {name: digest(output / name) for name in ("evaluation_cases.jsonl", "evaluation_tokens.jsonl")}
    _atomic_write(output / "evaluation_report.json", json.dumps(report, sort_keys=True, indent=2) + "\n")
    if phase == "DEVELOPMENT":
        frozen = {"policy": expected, "development_report_sha256": digest(output / "evaluation_report.json"),
                  "backend_provenance": provenance,
                  "threshold_decision": calibration, "production_policy_changed": False}
        _atomic_write(output / "frozen_policy.json", json.dumps(frozen, sort_keys=True, indent=2) + "\n")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path, default=Path("benchmarks/ocr"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=("DEVELOPMENT", "HOLDOUT"), required=True)
    parser.add_argument("--frozen-policy", type=Path)
    parser.add_argument("--controls-per-page", type=int, default=8)
    args = parser.parse_args(argv)
    try:
        report = run(args.benchmark, args.output, phase=args.phase, frozen_policy=args.frozen_policy, controls_per_page=args.controls_per_page)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Evaluation failed: {error}\n")
    print(json.dumps({"phase": report["phase"], "release_ready": report["release_ready"], "backends": {k: v["scored"] for k, v in report["backends"].items()}}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
