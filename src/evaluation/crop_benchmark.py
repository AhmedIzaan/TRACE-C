"""Source-localized diagnostic benchmark; never a full-project or blind evaluation.

prepare -> source-check reference_template.json -> freeze -> run. Reference answers
are never generated from extractor predictions. Timed workers share no references.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

import pymupdf as fitz

from src.ocr.rendering import sha256_file
from src.ocr.run_region_processing import _atomic_write


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, payload):
    _atomic_write(Path(path), json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n")


def normalized(text):
    return " ".join(text.casefold().split())


def rectangle(values):
    if len(values) != 4 or not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        raise ValueError("Crop bbox must contain four finite coordinates")
    box = fitz.Rect(values)
    if box.is_empty or box.is_infinite:
        raise ValueError("Crop bbox must be a nonempty rectangle")
    return box


def polygon(box):
    return ((box.x0, box.y0), (box.x1, box.y0), (box.x1, box.y1), (box.x0, box.y1))


def contained(inner, outer):
    return outer.x0 <= inner.x0 and outer.y0 <= inner.y0 and inner.x1 <= outer.x1 and inner.y1 <= outer.y1


def source_path(workspace, name):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Source paths must be workspace-relative without '..'")
    path = (workspace / relative).resolve()
    if not path.is_relative_to(workspace) or not path.is_file():
        raise ValueError("Source PDF must exist within the workspace")
    if "test_data" in relative.parts:
        raise ValueError("Reserved test_data cannot be used by this diagnostic")
    return path


def prepare(selection, output, workspace, *, dpi=300, max_pixels=4_000_000):
    workspace, output = Path(workspace).resolve(), Path(output).resolve()
    spec = read(selection)
    if spec.get("schema_version") != 1 or not spec.get("cases") or dpi not in (300, 400) or max_pixels <= 0:
        raise ValueError("Nonempty v1 selection, 300/400 DPI and positive crop budget required")
    if output.exists():
        raise FileExistsError("Use a fresh benchmark directory")
    documents = {}
    for role in ("geotechnical", "structural"):
        doc = spec["documents"][role]
        path = source_path(workspace, doc["source_pdf"])
        if sha256_file(path) != doc["sha256"]:
            raise ValueError("Source PDF hash changed")
        if output == path or output in path.parents:
            raise ValueError("Benchmark output cannot contain source PDFs")
        documents[role] = path
    if output == Path(selection).resolve() or output in Path(selection).resolve().parents:
        raise ValueError("Output cannot contain the selection")
    ids = set()
    # Validate every source/crop before creating output or allocating a raster.
    for case in spec["cases"]:
        identifier = case["case_id"]
        if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", identifier) or identifier in ids:
            raise ValueError("Unique safe case IDs required")
        ids.add(identifier)
        if case["role"] not in documents or case["mode"] not in {"native", "ocr"} or not case.get("included_kinds"):
            raise ValueError("Valid role, native/ocr mode and included evidence kinds required")
        box = rectangle(case["bbox_pdf"])
        with fitz.open(documents[case["role"]]) as document:
            number = case["page_number"]
            if type(number) is not int or not 1 <= number <= len(document):
                raise ValueError("Source page is outside document")
            if not contained(box, document[number - 1].rect):
                raise ValueError("Crop extends outside displayed source page")
        scale = dpi / 72
        pixels = (math.ceil(box.x1 * scale) - math.floor(box.x0 * scale)) * (math.ceil(box.y1 * scale) - math.floor(box.y0 * scale))
        if pixels > max_pixels:
            raise ValueError(f"Case {identifier} exceeds crop budget before allocation")
    output.mkdir(parents=True)
    cases, templates = [], []
    for case in spec["cases"]:
        role, number = case["role"], case["page_number"]
        with fitz.open(documents[role]) as document:
            page = document[number - 1]
            box = rectangle(case["bbox_pdf"])
            pixmap = page.get_pixmap(dpi=dpi, clip=box, colorspace=fitz.csRGB, alpha=False)
            if pixmap.width * pixmap.height > max_pixels:
                raise ValueError("Actual crop exceeds preflight pixel budget")
            image = output / f"{case['case_id']}.png"
            pixmap.save(image)
            # Actual integer raster origin matters for fractional/rotated crops.
            record = {**case, "document_sha256": spec["documents"][role]["sha256"],
                      "source_pdf": spec["documents"][role]["source_pdf"],
                      "page_width_points": page.rect.width, "page_height_points": page.rect.height,
                      "page_rotation": page.rotation, "dpi": dpi, "pixel_origin": [pixmap.x, pixmap.y],
                      "pixel_width": pixmap.width, "pixel_height": pixmap.height,
                      "image_file": image.name, "image_sha256": sha256_file(image)}
            cases.append(record)
            templates.append({"case_id": case["case_id"], "crop_sha256": record["image_sha256"],
                              "review_status": "UNREVIEWED", "reviewer": None,
                              "source_transcript": None, "full_crop_transcript": False,
                              "exhaustive_included_kinds": False, "expected_outcome": None,
                              "expected_claims": [], "notes": "Check ORIGINAL source image; never copy extractor answers."})
    for role, path in documents.items():
        if sha256_file(path) != spec["documents"][role]["sha256"]:
            raise ValueError("Source changed during preparation")
    manifest = {"schema_version": 1, "scope": "REFERENCE_LOCALIZED_EXPOSED_DIAGNOSTIC_NOT_BLIND",
                "project_id": spec["project_id"], "coordinate_frame": "ROTATED_PAGE_POINTS",
                "selection_sha256": sha256_file(Path(selection)), "max_crop_pixels": max_pixels,
                "renderer_version": fitz.VersionBind, "cases": cases}
    write(output / "manifest.json", manifest)
    write(output / "reference_template.json", {"schema_version": 1, "manifest_sha256": sha256_file(output / "manifest.json"),
                                               "reference_status": "UNREVIEWED", "cases": templates})
    review = ["# Source-only crop review", "", "No predictions or reference answers are shown. Check the original source before filling the template.", ""]
    for case in cases:
        review.extend([f"## {case['case_id']}", "",
                       f"{case['role']} · page {case['page_number']} · {case['category']} · mode {case['mode']}", "",
                       case.get('rationale', ''), "",
                       f"![Original source crop]({case['image_file']})", ""])
    _atomic_write(output / "source_review.md", "\n".join(review))
    return {"cases_prepared": len(cases), "accuracy_measured": False, "next": "source-check references, then freeze"}


def validate_references(manifest, references):
    if references.get("schema_version") != 1 or references.get("reference_status") != "SOURCE_CHECKED_DIAGNOSTIC":
        raise ValueError("Source-checked diagnostic references required; predictions are not truth")
    lookup = {r["case_id"]: r for r in references["cases"]}
    if len(lookup) != len(references["cases"]) or set(lookup) != {c["case_id"] for c in manifest["cases"]}:
        raise ValueError("References must uniquely cover every selected crop")
    for case in manifest["cases"]:
        ref = lookup[case["case_id"]]
        if (ref.get("review_status") != "SOURCE_CHECKED" or not isinstance(ref.get("reviewer"), str)
                or not ref["reviewer"].strip() or not isinstance(ref.get("source_transcript"), str)
                or not ref["source_transcript"].strip() or ref.get("exhaustive_included_kinds") is not True
                or ref.get("crop_sha256") != case["image_sha256"]):
            raise ValueError("Every crop needs exhaustive scoped source checking, reviewer, transcript and matching hash")
        if ref.get("expected_outcome") not in {"FOUND", "UNRESOLVED"}:
            raise ValueError("Expected outcome must be FOUND or UNRESOLVED")
        claims = ref["expected_claims"]
        if not isinstance(claims, list) or any(not isinstance(c, dict) for c in claims):
            raise ValueError("Expected claims must be an explicit list of objects")
        if bool(claims) != (ref["expected_outcome"] == "FOUND"):
            raise ValueError("FOUND needs explicit references; UNRESOLVED must not invent a value")
        for claim in claims:
            if (claim.get("kind") not in case["included_kinds"] or not isinstance(claim.get("value"), str)
                    or not claim['value'].strip()
                    or not isinstance(claim.get("source_quote"), str) or not claim["source_quote"].strip()
                    or normalized(claim["source_quote"]) not in normalized(ref["source_transcript"])
                    or "unit" not in claim or not isinstance(claim['unit'], (str, type(None)))
                    or not isinstance(claim.get("conditions", []), list)):
                raise ValueError("Reference claims need scoped kind, string value, explicit unit and literal source quote")
            for condition in claim.get("conditions", []):
                if not isinstance(condition, str) or not condition or normalized(condition) not in normalized(ref["source_transcript"]):
                    raise ValueError("Reference conditions must be source-literal, not engineering inference")
    return lookup


def freeze(benchmark, references):
    benchmark = Path(benchmark).resolve()
    manifest, refs = read(benchmark / "manifest.json"), read(references)
    validate_references(manifest, refs)
    manifest_hash = sha256_file(benchmark / "manifest.json")
    if refs["manifest_sha256"] != manifest_hash:
        raise ValueError("Reference manifest binding changed")
    if (benchmark / "freeze.json").exists() or (benchmark / "references.json").exists():
        raise FileExistsError("Frozen references cannot be overwritten; use a new benchmark")
    for case in manifest["cases"]:
        if sha256_file(benchmark / case["image_file"]) != case["image_sha256"]:
            raise ValueError("Source crop changed before reference freeze")
    write(benchmark / "references.json", refs)
    write(benchmark / "freeze.json", {"manifest_sha256": manifest_hash,
                                     "references_sha256": sha256_file(benchmark / "references.json"),
                                     "status": "FROZEN_SOURCE_CHECKED_DIAGNOSTIC_NOT_INDEPENDENT_BLIND_VALIDATION"})


@dataclass(frozen=True)
class CropTransform:
    """Crop pixels -> original displayed PDF coordinates, with integer raster origin."""
    dpi: int
    origin: tuple[int, int]

    def pixel_to_pdf_polygon(self, points):
        return tuple(((x + self.origin[0]) * 72 / self.dpi,
                      (y + self.origin[1]) * 72 / self.dpi) for x, y in points)


@dataclass(frozen=True)
class BenchmarkCropRaster:
    """Crop-only adapter contract; NOT fabricated Module 3 full-page metadata."""
    render_id: str
    page_number: int
    page_width_points: float
    page_height_points: float
    pixel_width: int
    pixel_height: int
    dpi: int
    image_sha256: str
    pixel_origin: tuple[int, int]

    @property
    def transform(self):
        return CropTransform(self.dpi, self.pixel_origin)


def worker(case_file, result_file, workspace):
    """Only source/crop metadata is supplied; reference answers never enter inference."""
    from src.ocr.artifacts import native_tokens, token_record, candidates_from_tokens, validate_page_tokens
    from src.ocr.models import OCRPageContext, OCRPageStatus
    from src.evidence.extract_evidence import collect_evidence
    from src.evidence.grounding import verify_claim
    case = read(case_file)
    workspace = Path(workspace).resolve()
    source = source_path(workspace, case["source_pdf"])
    if sha256_file(source) != case["document_sha256"]:
        raise ValueError("Worker source hash changed")
    image = Path(case["image_path"])
    if Path(result_file).resolve() in {source.resolve(), image.resolve(), Path(case_file).resolve()}:
        raise ValueError("Worker result cannot overwrite source/crop/job inputs")
    if sha256_file(image) != case["image_sha256"]:
        raise ValueError("Worker crop hash changed")
    context = OCRPageContext(case["document_sha256"][:16], source.name, case["page_number"],
                             case["page_width_points"], case["page_height_points"],
                             "GEOTECHNICAL" if case["role"] == "geotechnical" else "STRUCTURAL_OR_DRAWING_SET")
    row = {"project_id": case["project_id"], "role": case["role"], "document_id": context.document_id,
           "document_name": context.document_name, "document_type": context.document_type,
           "document_sha256": case["document_sha256"], "source_path": case["source_pdf"],
           "coordinate_frame": "ROTATED_PAGE_POINTS", "page": context.page_number,
           "sheet": "", "page_type": context.document_type, "render_id": None}
    decisions, secondary_tokens, warnings, table_cells = {}, (), [], ()
    if case["mode"] == "native":
        with fitz.open(source) as document:
            tokens = tuple(t for t in native_tokens(document[context.page_number - 1], context)
                           if contained(rectangle(t.bbox_pdf), rectangle(case["bbox_pdf"])))
        status = "SUCCEEDED" if tokens else "NO_NATIVE_TEXT"
    else:
        from src.ocr.paddle_backend import PaddleOCRBackend
        from src.ocr.doctr_backend import DocTRBackend
        from src.ocr.regions import DocumentRegion, RegionCrop, RegionRoute, RegionSource, RegionType
        from src.ocr.secondary_backend import SecondaryRegionInput
        from src.ocr.disagreement import compare_region_tokens, ComparisonConfig
        raster = BenchmarkCropRaster("render-benchmark-" + case["case_id"], context.page_number,
                                     context.page_width_points, context.page_height_points,
                                     case["pixel_width"], case["pixel_height"], case["dpi"],
                                     case["image_sha256"], tuple(case["pixel_origin"]))
        region = DocumentRegion("region-benchmark-" + case["case_id"], context.document_id, context.page_number,
                                RegionType.TABLE_OR_SCHEDULE if case['category'] == 'table' else RegionType.OTHER_TEXT,
                                RegionRoute.PP_STRUCTURE_TABLE if case['category'] == 'table' else RegionRoute.PADDLEOCR_TEXT,
                                polygon(rectangle(case["bbox_pdf"])), RegionSource.TRACE_C_HEURISTIC,
                                None, "REFERENCE_LOCALIZED_BENCHMARK_NOT_AUTOMATIC_LOCALIZATION", ())
        primary = PaddleOCRBackend().process_tile(image, raster, context, tile_id="tile-benchmark-" + case["case_id"],
                  tile_sha256=case["image_sha256"], x=0, y=0, width=raster.pixel_width, height=raster.pixel_height, is_blank=False)
        if primary.status == OCRPageStatus.FAILED:
            raise RuntimeError(primary.processing_error)
        tokens = tuple(replace(t, region_id=region.region_id, region_type=region.region_type.value,
                               region_polygon_pdf=region.polygon_pdf) for t in primary.tokens)
        if case['category'] == 'table':
            from src.ocr.ruled_tables import assign_ruled_cells
            tokens, table_cells, table_warnings = assign_ruled_cells(image, tokens, raster.transform, region)
            warnings.extend(table_warnings)
        crop = RegionCrop("crop-benchmark-" + case["case_id"], region.region_id, raster.render_id,
                          image, case["image_sha256"], 0, 0, raster.pixel_width, raster.pixel_height, False)
        secondary_failed = False
        try:
            secondary = DocTRBackend(model_cache=workspace / "outputs/doctr_cache").process_region(
                SecondaryRegionInput(context, region, crop, raster))
            secondary_tokens = secondary.tokens
            warnings.extend(secondary.warnings)
            warnings.extend('ADAPTIVE_RETRY:' + json.dumps(a, sort_keys=True) for a in secondary.retry_attempts)
        except Exception as error:
            secondary_failed = True
            warnings.append(f"SECONDARY_FAILED:{type(error).__name__}:{error}")
        comparisons = compare_region_tokens(region, tokens, secondary_tokens, ComparisonConfig(), secondary_failed=secondary_failed)
        decisions = {identifier: {"review_action": c["review_action"]}
                     for c in comparisons for identifier in c["primary_token_ids"]}
        warnings.extend(primary.warnings)
        status = "SECONDARY_FAILED" if secondary_failed else primary.status.value
    validate_page_tokens(tokens, context)
    records = [token_record(t, row, decision=decisions.get(t.token_id)) for t in tokens]
    from src.ocr.table_annotations import checked_annotation_candidates
    annotation_ids = checked_annotation_candidates(records)
    for record in records:
        record["semantic_page_status"] = "FAILED" if status == "SECONDARY_FAILED" else "SUCCEEDED"
        record["semantic_sheet"] = None
        # No table-cell reconstruction is implied by reading a table-shaped crop.
        if (case["category"] == "table" and not record.get('table_id') and record['token_id'] not in annotation_ids) or record.get("native_unclipped_polygon_pdf") is not None:
            record["review_action"] = "REVIEW"
    token_map = {t["token_id"]: t for t in records}
    candidates = candidates_from_tokens(records, row)
    evidence = collect_evidence(candidates, token_map)
    for claim in evidence:
        if claim["status"] == "FOUND" and not verify_claim(
                claim, claim["source_context"], token_map):
            raise ValueError("Worker emitted a claim that failed independent literal grounding")
    if sha256_file(source) != case["document_sha256"]:
        raise ValueError("Worker source changed during extraction")
    from src.evaluation.run_evaluation import peak_rss
    write(result_file, {"case_id": case["case_id"], "status": status,
                        "scope": "REGION_ADAPTER_DIAGNOSTIC_NOT_FULL_MODULE_8_OR_9_RUN",
                        "text": " ".join(t.text for t in sorted(tokens, key=lambda t: (t.bbox_pdf[1], t.bbox_pdf[0]))),
                        "tokens": records, "secondary_tokens": [t.to_dict() for t in secondary_tokens],
                        "evidence": evidence, "warnings": warnings,
                        "process_peak_rss_bytes": peak_rss(),
                        "table_cells": [c.to_dict() for c in table_cells],
                        "table_structure_backend": 'DETECTED_CLOSED_RULED_GRID_V1' if case['category'] == 'table' else None,
                        "pp_structure_tested": False,
                        "table_structure_tested": case['category'] == 'table' and case['mode'] == 'ocr'})


def score_case(case, reference, result):
    """One-to-one scoped matches; errors/timeouts never count as safe abstentions."""
    claims = reference["expected_claims"]
    tested = result.get("status") == "SUCCEEDED" and bool(result.get("tokens"))
    predictions = [p for p in result.get("evidence", []) if p["status"] == "FOUND" and p["kind"] in case["included_kinds"]]
    from src.evidence.grounding import verify_claim
    token_map = {t['token_id']: t for t in result.get('tokens', [])}
    grounded = [verify_claim(p, p.get('source_context', ''), token_map) for p in predictions]
    transcript = normalized(reference["source_transcript"])
    edges = {}
    for i, ref in enumerate(claims):
        edges[i] = []
        for j, prediction in enumerate(predictions):
            if not grounded[j]:
                continue
            if any(ref[k] != prediction.get(k) for k in ("kind", "value", "unit")):
                continue
            if any(ref[k] != prediction.get(k) for k in ("parameter", "qualifier") if k in ref):
                continue
            quote = normalized(prediction.get("quote", ""))
            citations = prediction.get('citations', [])
            quote_ok = bool(quote) and quote in transcript and quote in normalized(ref['source_quote'])
            if prediction.get('extraction_method') == 'structured_table_cells_v1':
                # Manual table transcripts use row separators. A reconstructed
                # cell quote isn't a contiguous prose substring: require every
                # individually cited cell text in both source transcripts.
                quote_ok = bool(citations) and all(normalized(c['text']) and
                    normalized(c['text']) in transcript and normalized(c['text']) in normalized(ref['source_quote'])
                    for c in citations)
            if not quote_ok or not citations:
                continue
            context = normalized(prediction.get("source_context", ""))
            if any(normalized(condition) not in context for condition in ref.get("conditions", [])):
                continue
            if prediction.get("document_sha256") != case["document_sha256"] or prediction.get("page_number") != case["page_number"]:
                continue
            if prediction.get("comparison_ready") is not False:
                continue
            edges[i].append(j)
    owners = {}
    def assign(i, seen):
        for j in edges[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in owners or assign(owners[j], seen):
                owners[j] = i
                return True
        return False
    for i in edges:
        assign(i, set())
    tp, fp, fn = len(owners), len(predictions) - len(owners), len(claims) - len(owners)
    from src.evaluation.metrics import text_scores
    transcription = (text_scores(reference["source_transcript"], result.get("text", ""))
                     if reference.get("full_crop_transcript") is True else None)
    return {"case_id": case["case_id"], "role": case["role"], "category": case["category"], "mode": case["mode"],
            "status": result.get("status", "NOT_RUN"), "tested": tested,
            "abstention_reasons": dict(Counter(reason for e in result.get('evidence', [])
                if e.get('status') != 'FOUND' for reason in e.get('reason_codes', []))),
            "true_positives": tp, "false_positives": fp, "false_negatives": fn,
            "safe_unresolved": tested and not claims and not predictions,
            "correct": tested and fp == 0 and fn == 0,
            "elapsed_seconds": result.get("elapsed_seconds", 0),
            "process_peak_rss_bytes": result.get("process_peak_rss_bytes"),
            "table_structure_tested": result.get('table_structure_tested', False),
            "table_cell_count": len(result.get('table_cells', [])),
            "full_transcript_scores": transcription}


def frozen_inputs(benchmark, workspace):
    manifest, refs, binding = read(benchmark / "manifest.json"), read(benchmark / "references.json"), read(benchmark / "freeze.json")
    if sha256_file(benchmark / "manifest.json") != binding["manifest_sha256"] or sha256_file(benchmark / "references.json") != binding["references_sha256"]:
        raise ValueError("Frozen benchmark inputs changed")
    validate_references(manifest, refs)
    for case in manifest["cases"]:
        if sha256_file(benchmark / case["image_file"]) != case["image_sha256"] or sha256_file(source_path(workspace, case["source_pdf"])) != case["document_sha256"]:
            raise ValueError("Source or crop changed after freeze")
    return manifest, refs


def run(benchmark, output, workspace, *, per_case_seconds=120, total_seconds=900, resume=False, allow_exposed=False, native_only=False, case_ids=None):
    benchmark, output, workspace = Path(benchmark).resolve(), Path(output).resolve(), Path(workspace).resolve()
    if not allow_exposed:
        raise ValueError("Explicit --allow-exposed-regression required; this is not blind validation")
    if not all(math.isfinite(v) and v > 0 for v in (per_case_seconds, total_seconds)):
        raise ValueError("Positive wall-clock budgets required")
    manifest, refs = frozen_inputs(benchmark, workspace)
    if os.name != "posix":
        raise RuntimeError("Bounded process-group cleanup currently requires Linux/macOS (POSIX)")
    if output == benchmark or output in benchmark.parents or output == workspace or output in workspace.parents:
        raise ValueError("Run output cannot contain benchmark/workspace inputs")
    for case in manifest["cases"]:
        if output in source_path(workspace, case["source_pdf"]).parents:
            raise ValueError("Output cannot contain source reports")
    from src.ocr.paddle_backend import PaddleOCRConfig
    from src.ocr.doctr_backend import DocTRConfig
    repository = Path(__file__).resolve().parents[2]
    code = {str(p.resolve()): sha256_file(p) for folder in ("evaluation", "ocr", "evidence", "extraction")
            for p in sorted((repository / "src" / folder).glob("*.py"))}
    models = {str(p.resolve()): sha256_file(p) for root in (workspace / "outputs/paddlex_cache/official_models", workspace / "outputs/doctr_cache/models")
              for p in sorted(root.rglob('*')) if p.is_file() and p.suffix in {'.pt', '.pdiparams', '.json', '.yml'}}
    versions = {}
    for name in ("PyMuPDF", "paddleocr", "paddlepaddle", "paddlex", "python-doctr", "torch", "torchvision", "numpy",
                 "opencv-python", "opencv-python-headless", "opencv-contrib-python", "opencv-contrib-python-headless"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    policy = {"manifest": sha256_file(benchmark / "manifest.json"), "references": sha256_file(benchmark / "references.json"),
              "code": code, "models": models, "versions": versions, "paddle": PaddleOCRConfig().to_dict(),
              "doctr": asdict(DocTRConfig()), "per_case_seconds": per_case_seconds,
              "scope": manifest["scope"], "worker_policy": "ONE_PROCESS_PER_CROP_MODEL_LOAD_INCLUDED",
              "mode_filter": "NATIVE_ONLY" if native_only else "ALL",
              "tables": "DETECTED_CLOSED_RULED_GRID_V1_CHECKED_CELL_CITATIONS_NOT_PP_STRUCTURE"}
    selected = sorted(set(case_ids or []))
    if set(selected) - {c['case_id'] for c in manifest['cases']}:
        raise ValueError('Unknown benchmark case ID')
    policy['case_filter'] = selected
    if resume:
        if read(output / "policy.json") != policy:
            raise ValueError("Resume code/runtime/model/reference/settings binding changed")
    elif output.exists():
        raise FileExistsError("Fresh run output required; --resume reuses only bound completed results")
    output.mkdir(parents=True, exist_ok=True)
    write(output / "policy.json", policy)
    references = {r["case_id"]: r for r in refs["cases"]}
    started = time.monotonic()
    rows = []
    for case in manifest["cases"]:
        identifier = case["case_id"]
        result_file = output / f"{identifier}.result.json"
        checkpoint = output / f"{identifier}.checkpoint.json"
        if selected and identifier not in selected:
            result = {'status': 'NOT_RUN_CASE_FILTER'}
        elif native_only and case['mode'] != 'native':
            result = {'status': 'NOT_RUN_MODE_FILTER'}
        elif resume and checkpoint.exists():
            saved = read(checkpoint)
            if saved["policy_sha256"] != sha256_file(output / "policy.json") or saved["result_sha256"] != sha256_file(result_file):
                raise ValueError("Completed result checkpoint integrity changed")
            result = read(result_file)
        else:
            remaining = total_seconds - (time.monotonic() - started)
            if remaining <= 0:
                result = {"status": "NOT_RUN_TIME_BUDGET"}
            else:
                job = {**case, "project_id": manifest["project_id"], "image_path": str(benchmark / case["image_file"])}
                job_path = output / f"{identifier}.job.json"
                write(job_path, job)  # No reference answers in this file.
                environment = dict(os.environ, PADDLE_PDX_CACHE_HOME=str(workspace / "outputs/paddlex_cache"),
                                   PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True", HF_HUB_OFFLINE="1",
                                   PYTHONPATH=str(repository) + os.pathsep + os.environ.get("PYTHONPATH", ""))
                begin = time.monotonic()
                try:
                    if case["mode"] == "ocr":
                        required = [workspace / "outputs/paddlex_cache/official_models" / name / "inference.pdiparams"
                                    for name in ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec", "PP-LCNet_x1_0_textline_ori")]
                        required.extend(workspace / "outputs/doctr_cache/models" / name for name in (
                            "db_resnet50-79bd7d70.pt", "crnn_vgg16_bn-0417f351.pt",
                            "mobilenet_v3_small_crop_orientation-f0847a18.pt", "mobilenet_v3_small_page_orientation-8e60325c.pt"))
                        if not all(p.is_file() for p in required):
                            raise RuntimeError("Required cached model weights missing; downloads are not authorized")
                    print(f"Benchmark {identifier}: {case['role']} page {case['page_number']} ({case['mode']})", flush=True)
                    with (output / f"{identifier}.log").open("w") as log:
                        process = subprocess.Popen([sys.executable, "-m", "src.evaluation.crop_benchmark", "_worker",
                                                    "--case", str(job_path), "--result", str(result_file), "--workspace", str(workspace)],
                                                   cwd=workspace, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                        try:
                            process.wait(timeout=min(per_case_seconds, remaining))
                        except (subprocess.TimeoutExpired, KeyboardInterrupt):
                            # Owned process group only; no detached inference remains after a cap.
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                            process.wait()
                            raise
                    result = read(result_file) if process.returncode == 0 else {"status": "FAILED", "exit_code": process.returncode}
                except subprocess.TimeoutExpired:
                    result = {"status": "TIMEOUT"}
                except KeyboardInterrupt:
                    result = {"status": "INTERRUPTED"}
                    result["elapsed_seconds"] = time.monotonic() - begin
                    write(result_file, result)
                    raise
                except (OSError, RuntimeError, ValueError) as error:
                    result = {"status": "FAILED", "error": f"{type(error).__name__}:{error}"}
                result["elapsed_seconds"] = time.monotonic() - begin
                write(result_file, result)
                if result.get("status") == "SUCCEEDED":
                    write(checkpoint, {"policy_sha256": sha256_file(output / "policy.json"), "result_sha256": sha256_file(result_file)})
        rows.append(score_case(case, references[identifier], result))
        write(output / "progress.json", {"scope": manifest["scope"], "cases_recorded": len(rows), "cases_total": len(manifest["cases"]), "rows": rows})
    frozen_inputs(benchmark, workspace)
    for name, value in {**code, **models}.items():
        if sha256_file(workspace / name) != value:
            raise ValueError("Code/model changed during benchmark; do not treat results as frozen")
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("true_positives", "false_positives", "false_negatives"))
    breakdown = {}
    for field in ("role", "mode", "category"):
        for value in sorted({r[field] for r in rows}):
            group = [r for r in rows if r[field] == value]
            breakdown[f"{field}:{value}"] = {"cases": len(group), "tested_cases": sum(r["tested"] for r in group),
                **{key: sum(r[key] for r in group) for key in ("true_positives", "false_positives", "false_negatives")}}
    from .coverage import coverage_metrics
    report = {"scope": manifest["scope"], "case_count": len(rows),
              "coverage_and_accuracy": coverage_metrics(rows),
              "run_status": "COMPLETE_CROP_INFERENCE" if all(r['tested'] for r in rows) else "PARTIAL_CROP_COVERAGE",
              "whole_project_accuracy": False, "independent_blind_accuracy": False,
              "automatic_localization_tested": False,
              "table_structure_tested": any(r['table_structure_tested'] for r in rows), "pp_structure_tested": False,
              "table_structure_backend": 'DETECTED_CLOSED_RULED_GRID_V1',
              "true_positives": tp, "false_positives": fp, "false_negatives": fn,
              "scoped_precision": tp / (tp + fp) if tp + fp and all(r['tested'] for r in rows) else None,
              "scoped_recall": tp / (tp + fn) if tp + fn and all(r['tested'] for r in rows) else None,
              "tested_cases": sum(r["tested"] for r in rows), "correct_cases": sum(r["correct"] for r in rows),
              "statuses": dict(Counter(r["status"] for r in rows)), "elapsed_seconds_this_invocation": time.monotonic() - started,
              "max_completed_worker_peak_rss_bytes": max((r["process_peak_rss_bytes"] or 0 for r in rows), default=0),
              "breakdown": breakdown,
              "rows": rows, "limitations": ["Supplied crops bypass document localization and full-page routing",
                  "Fresh worker per crop: model initialization included; not steady-state full-pipeline speed",
                  "Only exhaustively source-checked included kinds within each crop are scored",
                  "Only closed ruled grids tested; PP-Structure and unruled/ambiguous tables not validated",
                  "Structured-cell scoring checks every cited literal cell text; source truth remains development-agent reviewed",
                  "Conditions checked as literal source context, not governing engineering applicability"]}
    write(output / "report.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--selection", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workspace", type=Path, default=Path.cwd())
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--max-crop-pixels", type=int, default=4_000_000)
    p = sub.add_parser("freeze")
    p.add_argument("--benchmark", type=Path, required=True)
    p.add_argument("--references", type=Path, required=True)
    p = sub.add_parser("run")
    p.add_argument("--benchmark", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workspace", type=Path, default=Path.cwd())
    p.add_argument("--per-case-seconds", type=float, default=120)
    p.add_argument("--total-seconds", type=float, default=900)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--native-only", action="store_true", help="Bounded semantic check; OCR cases remain explicitly untested")
    p.add_argument('--case-id', action='append', help='Run selected frozen cases; other cases remain explicitly untested')
    p.add_argument("--allow-exposed-regression", action="store_true")
    p = sub.add_parser("_worker", help="Internal isolated worker; use run instead")
    p.add_argument("--case", type=Path, required=True)
    p.add_argument("--result", type=Path, required=True)
    p.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare(args.selection, args.output, args.workspace, dpi=args.dpi, max_pixels=args.max_crop_pixels)
        elif args.command == "freeze":
            freeze(args.benchmark, args.references)
            result = {"status": "FROZEN_DIAGNOSTIC"}
        elif args.command == "run":
            result = run(args.benchmark, args.output, args.workspace, per_case_seconds=args.per_case_seconds,
                         total_seconds=args.total_seconds, resume=args.resume, allow_exposed=args.allow_exposed_regression,
                         native_only=args.native_only, case_ids=args.case_id)
        else:
            worker(args.case, args.result, args.workspace)
            return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(1, f"Crop benchmark failed: {error}\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
