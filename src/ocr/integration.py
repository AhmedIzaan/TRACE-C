"""Module 8: join native text and Modules 3–7 for a confirmed report pair."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import math
import shutil
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Callable, TYPE_CHECKING

import pymupdf as fitz

from ..extraction.baseline_candidate_extractor import classify_page, detect_sheet, normalize_text
from .artifacts import jsonl, native_tokens, token_record, validate_page_tokens, write_artifacts
from .disagreement import ComparisonConfig, is_critical_reading
from .doctr_backend import DocTRBackend, DocTRConfig
from .models import OCRPageContext, OCRPageResult, OCRPageStatus, OCRToken
from .paddle_backend import PaddleOCRBackend, PaddleOCRConfig
from .pp_structure_backend import PPStructureBackend, PPStructureConfig
from .regions import RegionConfig, RegionType
from .rendering import RenderConfig, render_pdf_page, sha256_file
from .run_paddleocr import model_artifact_hashes, run_render_manifest
from .run_region_processing import (
    _atomic_write, _model_hashes, analyze_page_records, enrich_table_regions, enrich_ruled_regions,
    write_outputs as write_regions,
)
from .run_secondary_ocr import run_secondary_regions, write_outputs as write_secondary
from .run_tiled_paddleocr import run_tiled_manifest
from .selection import NativeTextSignals, OCRSelectionPolicy, decide_ocr
from .tesseract_backend import TesseractConfig, TesseractRegionBackend
from .tiling import TileConfig
from .checkpoints import Checkpoints, CheckpointError

if TYPE_CHECKING:
    from ..structural.router import RoutingPolicy
    from ..ingestion.document_pair import DocumentPair, StructuralInput


@dataclass(frozen=True)
class IntegratedOCRConfig:
    doctr: DocTRConfig = field(default_factory=DocTRConfig)
    render: RenderConfig = field(default_factory=RenderConfig)
    selection: OCRSelectionPolicy = field(default_factory=OCRSelectionPolicy)
    paddle: PaddleOCRConfig = field(default_factory=PaddleOCRConfig)
    tiles: TileConfig = field(default_factory=TileConfig)
    regions: RegionConfig = field(default_factory=RegionConfig)
    comparison: ComparisonConfig = field(default_factory=ComparisonConfig)
    secondary: str = "doctr"
    enable_tables: bool = False
    table_backend: str = 'pp_structure'
    tesseract_fallback: bool = False
    language: str = "eng"
    tessdata: str | None = None
    max_crop_pixels: int = 16_000_000
    # Physical drawing-sheet threshold, independent of render DPI.
    large_sheet_points: float = 1440.0
    selected_pages: tuple[str, ...] = ()
    allow_holdout: bool = False
    paddle_cache: str | None = None
    doctr_cache: str | None = None
    geotechnical_guided: bool = False
    routing: RoutingPolicy | None = None

    def __post_init__(self) -> None:
        if self.table_backend not in {'pp_structure', 'ruled'}:
            raise ValueError('table_backend must be pp_structure or ruled')
        if self.secondary not in {"none", "doctr", "tesseract"}:
            raise ValueError("secondary must be none, doctr or tesseract")
        if self.tesseract_fallback and self.secondary != "doctr":
            raise ValueError("Tesseract fallback requires the docTR secondary reader")
        if self.max_crop_pixels <= 0 or not math.isfinite(self.large_sheet_points) or self.large_sheet_points <= 0:
            raise ValueError("Crop limit and large-sheet threshold must be positive")
        if len(set(self.selected_pages)) != len(self.selected_pages):
            raise ValueError("Duplicate explicit OCR page selectors")
        for selector in self.selected_pages:
            role, separator, number = selector.partition(":")
            if role not in {"geotechnical", "structural"} or not separator or not number.isdecimal() or int(number) <= 0:
                raise ValueError("OCR pages must use geotechnical:N or structural:N (1-based)")
        if self.routing is not None:
            from ..structural.router import RoutingPolicy
            if not isinstance(self.routing,RoutingPolicy):
                raise ValueError('routing must be a RoutingPolicy')
            if self.paddle.device!='cpu' or self.doctr.device!='cpu':
                raise ValueError('Bounded region routing currently supports CPU readers only')
        TesseractConfig(language=self.language, tessdata=self.tessdata)


def _resolve(value: str, workspace: Path) -> Path:
    path = Path(value)
    return (path if path.is_absolute() else workspace / path).resolve()


def _holdout_hashes(workspace: Path) -> set[str]:
    """Protect the whole source document, not merely benchmark-selected pages."""
    manifest = workspace / "benchmarks/ocr/benchmark_manifest.csv"
    if not manifest.exists():
        return set()
    with manifest.open(encoding="utf-8", newline="") as source:
        return {row["document_sha256"] for row in csv.DictReader(source) if row["split"] == "HOLDOUT"}


def _failure(context: OCRPageContext, error: Exception) -> dict:
    return OCRPageResult(context, OCRPageStatus.FAILED, "ocr_paddleocr", "unavailable",
                         processing_error=f"{type(error).__name__}: {error}").to_dict()


def _page_review(row: dict, reason: str, *, action: str = "REVIEW") -> dict:
    return {
        "review_id": f"page-{row['document_id']}-{row['page']}-{reason}", "scope": "PAGE",
        **{key: row[key] for key in ("project_id", "document_id", "document_name", "document_sha256", "source_path", "coordinate_frame")},
        "page_number": row["page"], "reason_code": reason, "review_action": action,
        "processing_error": row["processing_error"], "warnings": row["warnings"],
        "source_token_ids": [], "render_id": row["render_id"],
    }


def run_pair_ocr(
    pair: DocumentPair | StructuralInput, output: Path, *, workspace: Path, config: IntegratedOCRConfig,
    cache_root: Path, overwrite: bool = False, progress: bool = False,
    primary_factory: Callable[[], PaddleOCRBackend] | None = None,
    secondary_factory: Callable | None = None, structure_factory: Callable | None = None,
    fallback_factory: Callable | None = None, resume_from: Path | None = None,
) -> dict:
    """Process every pair page; isolate page/region failures and retain both hypotheses.

    Optional factories are test seams. Production callers use the existing pinned
    adapters. Explicit page selection forces those pages and bounds expensive OCR;
    other unreliable pages remain reviewable rather than silently disappearing.
    """
    workspace, output, cache_root = workspace.resolve(), output.resolve(), cache_root.resolve()
    if resume_from is not None:
        resume_from = resume_from.resolve()
        if resume_from == output or output in resume_from.parents or resume_from in output.parents:
            raise ValueError("Resume into a fresh, non-overlapping output directory")
        if not (resume_from / "ocr_stages/checkpoints/pages").is_dir():
            raise ValueError("Resume source has no compatible page checkpoints")
    paddle_cache = _resolve(config.paddle_cache, workspace) if config.paddle_cache else cache_root / "paddle"
    doctr_cache = _resolve(config.doctr_cache, workspace) if config.doctr_cache else cache_root / "doctr"
    stages = output / "ocr_stages"
    if stages.is_symlink():
        raise ValueError("OCR stages cannot be a symlink")
    if stages.exists() and not overwrite:
        raise FileExistsError("OCR stages already exist; use a new output or intentional --overwrite")
    from ..ingestion.document_pair import StructuralInput
    structural_only = isinstance(pair, StructuralInput)
    if structural_only and config.geotechnical_guided:
        raise ValueError('Structural-only extraction cannot use geotechnical guidance')
    if config.routing is not None and not structural_only:
        raise ValueError('Region routing is structural-only; paired mode is unchanged')
    if config.routing is not None and config.enable_tables and config.table_backend != 'ruled':
        raise ValueError('Region routing supports the existing ruled topology; use legacy mode for PP-Structure')
    settings = asdict(config)
    if config.routing is None:
        settings.pop('routing')
    documents = (pair.structural,) if structural_only else (pair.geotechnical, pair.structural)
    paths = {item.role: _resolve(item.source_path, workspace) for item in documents}
    counts = {}
    for item in documents:
        path = paths[item.role]
        if path == output or output in path.parents:
            raise ValueError("OCR output must not contain its original input PDFs")
        if sha256_file(path) != item.document_sha256 or item.document_id != item.document_sha256[:16]:
            raise ValueError("Confirmed-pair source hash or document ID changed")
        with fitz.open(path) as document:
            if document.needs_pass:
                raise ValueError("Encrypted reports require an unlocked verified source PDF")
            counts[item.role] = document.page_count
    for selector in config.selected_pages:
        role, number = selector.split(":")
        if role not in counts or int(number) > counts[role]:
            raise ValueError(f"OCR page selector exceeds source page count: {selector}")
    if stages.exists() and overwrite:
        expected = {"render_manifest.jsonl", "primary_page_results.jsonl", "page_runs", "regions", "secondary", "checkpoints", "targeting"}
        if any(entry.name not in expected or entry.is_symlink() for entry in stages.iterdir()):
            raise ValueError("Refusing to overwrite OCR stages containing unrelated or symlinked entries")
        # Only this orchestrator's validated generated-stage directory is replaced.
        # Otherwise changing page selection/backend could expose stale stage artifacts.
        for name in sorted(expected):
            target = stages / name
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink(missing_ok=True)
    selected = {(selector.split(":")[0], int(selector.split(":")[1])) for selector in config.selected_pages}
    holdout = _holdout_hashes(workspace)
    stages.mkdir(parents=True, exist_ok=True)
    weight_roots = (paddle_cache, doctr_cache, Path.home() / ".cache/doctr",
                    Path(config.tessdata) if config.tessdata else Path("/usr/share/tesseract-ocr/5/tessdata"))
    checkpoint_pair = pair.to_dict()
    for role in (item.role for item in documents):
        checkpoint_pair[role].pop("materialized_path", None)
    checkpoint_policy = {"pair": checkpoint_pair, "config": settings,
                         "benchmark": sha256_file(workspace / "benchmarks/ocr/benchmark_manifest.csv")
                         if (workspace / "benchmarks/ocr/benchmark_manifest.csv").exists() else None}
    if config.routing is not None:
        checkpoint_policy['structural_routing_code'] = {p.name: sha256_file(p)
            for p in sorted((Path(__file__).parent.parent / 'structural').glob('*.py'))}
    checkpoints = Checkpoints(stages / "checkpoints/pages", checkpoint_policy,
                              resume=resume_from / "ocr_stages/checkpoints/pages" if resume_from else None,
                              weight_roots=weight_roots)
    # Durable tiles are enabled only in the structural-only workflow in Phase 2A.
    tile_checkpoints = Checkpoints(stages / 'checkpoints/tiles', checkpoint_policy,
        resume=resume_from / 'ocr_stages/checkpoints/tiles' if resume_from else None,
        weight_roots=(paddle_cache,)) if structural_only else None
    resumed_pages = 0
    restored_provenance = {}
    supplied_primary, supplied_secondary, supplied_fallback = primary_factory is not None, secondary_factory is not None, fallback_factory is not None
    primary_factory = primary_factory or (lambda: PaddleOCRBackend(config.paddle))
    secondary_factory = secondary_factory or (
        (lambda: DocTRBackend(config.doctr, model_cache=doctr_cache)) if config.secondary == "doctr"
        else (lambda: TesseractRegionBackend(TesseractConfig(language=config.language, tessdata=config.tessdata)))
    )
    if config.tesseract_fallback and fallback_factory is None:
        fallback_factory = lambda: TesseractRegionBackend(TesseractConfig(language=config.language, tessdata=config.tessdata))
    structure_factory = structure_factory or (lambda: PPStructureBackend(PPStructureConfig()))
    # Set before optional PaddleX initialization, keeping weights out of source/data folders.
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(paddle_cache)
    rows, native_records, primary_records, render_records, reviews = [], [], [], [], []
    backend = None
    guidance = None
    route_checkpoints = routed_budget = None
    if config.routing is not None:
        from ..structural.router import RunBudget
        from ..structural.resources import BoundedBackend, Factory
        from ..structural.processing import process_page as process_routed_page, validate_resume_routing
        routed_budget = RunBudget(config.routing)
        route_checkpoints = Checkpoints(stages / 'checkpoints/routing', checkpoint_policy,
            resume=resume_from / 'ocr_stages/checkpoints/routing' if resume_from else None,
            weight_roots=())
        route_primary = primary_factory if primary_factory is not None else Factory('primary', config.paddle)
        # Default lambda above is replaced by a spawn-safe production factory.
        if not supplied_primary:
            route_primary = Factory('primary', config.paddle)
        def routed_primary():
            nonlocal backend
            if backend is None:
                backend = BoundedBackend(route_primary, routed_budget, kind='primary', config=config.paddle)
            return backend
        route_secondary = secondary_factory if supplied_secondary else Factory(config.secondary,
            config.doctr if config.secondary == 'doctr' else TesseractConfig(language=config.language,tessdata=config.tessdata), doctr_cache)
        secondary_factory = lambda: BoundedBackend(route_secondary,routed_budget,kind='secondary')
        if fallback_factory is not None:
            route_fallback = fallback_factory if supplied_fallback else Factory('tesseract',TesseractConfig(language=config.language,tessdata=config.tessdata))
            fallback_factory = lambda: BoundedBackend(route_fallback,routed_budget,kind='secondary')
    for item in documents:
        if item.role == 'structural' and config.geotechnical_guided:
            from .targeting import geotechnical_prepass
            try:
                guidance, prepass = geotechnical_prepass(rows, native_records, primary_records)
            except Exception as error:
                prepass = []
                guidance = {'schema_version': 1, 'status': 'FALLBACK_FULL_OCR', 'topics': [],
                            'error': f'{type(error).__name__}:{error}',
                            'missing_evidence': 'UNRESOLVED_GEOTECHNICAL_PREPASS_FAILED'}
                guidance['sha256'] = hashlib.sha256(json.dumps(guidance, sort_keys=True).encode()).hexdigest()
            _atomic_write(stages / 'targeting/geotechnical_evidence_prepass.jsonl', jsonl(prepass))
            _atomic_write(stages / 'targeting/retrieval_plan.json', json.dumps(guidance, sort_keys=True))
        with fitz.open(paths[item.role]) as document:
            for index in range(document.page_count):
                checkpoint_key = f"{item.document_id}:{index + 1}"
                if guidance is not None and item.role == 'structural':
                    checkpoint_key += ':guidance-' + guidance['sha256']
                restored = checkpoints.load(checkpoint_key)
                if restored is not None:
                    for record in restored["renders"]:
                        if sha256_file(Path(record["image_path"])) != record["image_sha256"]:
                            raise ValueError("Checkpoint render image changed")
                    if config.routing is not None:
                        validate_resume_routing(resume_from / 'ocr_stages', stages, index+1)
                        if restored.get('routing_sha256') != sha256_file(stages / 'routing' / f'page-{index+1}.json'):
                            raise CheckpointError('Routing artifact differs from page checkpoint')
                    rows.append(restored["row"])
                    native_records.extend(restored["native"])
                    primary_records.extend(restored["primary"])
                    render_records.extend(restored["renders"])
                    reviews.extend(restored["reviews"])
                    restored_provenance.update(restored.get("primary_provenance", {}))
                    checkpoints.save(checkpoint_key, restored, reusable=True)
                    resumed_pages += 1
                    continue
                n0, p0, r0, v0 = len(native_records), len(primary_records), len(render_records), len(reviews)
                page = document[index]
                context = OCRPageContext(item.document_id, item.document_name, index + 1,
                                         float(page.rect.width), float(page.rect.height), item.document_type)
                row = {
                    "project_id": pair.project_id, "role": item.role,
                    "document_id": item.document_id, "document_name": item.document_name,
                    "document_type": item.document_type, "document_sha256": item.document_sha256,
                    "source_path": item.source_path, "coordinate_frame": "ROTATED_PAGE_POINTS",
                    "page": index + 1, "sheet": "", "page_type": "ERROR",
                    "page_width": context.page_width_points, "page_height": context.page_height_points,
                    "native_text_chars": 0, "extracted_text_chars": 0, "needs_ocr": True,
                    "ocr_applied": False, "text_extraction_method": "", "processing_error": "",
                    "native_text_reliable": False, "ocr_required": True, "selection_reasons": [],
                    "ocr_status": "FAILED", "render_id": None, "primary_token_count": 0,
                    "secondary_token_count": 0, "warnings": [],
                }
                try:
                    if config.routing is not None:
                        values, primary, rendered_record = process_routed_page(page, paths[item.role],item,context,row,
                            config=config,policy=config.routing,budget=routed_budget,stages=stages,cache=cache_root,
                            backend_factory=routed_primary,checkpoints=tile_checkpoints,route_checkpoints=route_checkpoints,
                            resume_from=resume_from,force=(item.role,index+1) in selected,
                            permitted=(not selected or (item.role,index+1) in selected) and
                                (item.document_sha256 not in holdout or config.allow_holdout))
                        native_records.extend(values)
                        if primary is not None:
                            primary_records.append(primary)
                        if rendered_record is not None:
                            if item.document_sha256 in holdout:
                                rendered_record['split']='HOLDOUT'
                            render_records.append(rendered_record)
                    else:
                        text = normalize_text(page.get_text("text", sort=True))
                        try:
                            signals = NativeTextSignals.from_page(page, text)
                        except Exception as error:
                            signals = NativeTextSignals.from_text(text, extraction_error=True)
                            row['warnings'].append(f'IMAGE_COVERAGE_SCAN_FAILED:{error}')
                        row['uncovered_image_fraction'] = signals.uncovered_image_fraction
                        row['largest_uncovered_image_fraction'] = signals.largest_uncovered_image_fraction
                        row['unresolved_image_boxes'] = [list(box) for box in signals.uncovered_image_boxes]
                        decision = decide_ocr(signals, config.selection,
                                              force_ocr=(item.role, index + 1) in selected)
                        row.update(native_text_chars=len(text), native_text_reliable=decision.native_text_reliable,
                                   ocr_required=decision.should_ocr, selection_reasons=list(decision.reason_codes),
                                   page_type=classify_page(text, item.document_type))
                        if decision.should_ocr and text:
                            # Low-quality/native fragments remain inspectable even if
                            # OCR fails. Never feed them back as reliable value hints.
                            try:
                                fragments = native_tokens(page, context)
                                validate_page_tokens(fragments, context)
                                native_records.extend(token_record(token, row, hypothesis_role="NATIVE_FALLBACK",
                                                                    decision={"review_action": "REVIEW"}) for token in fragments)
                            except Exception as error:
                                row["warnings"].append(f"NATIVE_FALLBACK_UNAVAILABLE:{error}")
                        if item.role == "structural":
                            row["sheet"] = detect_sheet(page) or ""
                            context = replace(context, sheet=row["sheet"] or None)
                        if not decision.should_ocr:
                            tokens = native_tokens(page, context)
                            validate_page_tokens(tokens, context)
                            row.update(extracted_text_chars=len(text), needs_ocr=False, ocr_status="SUCCEEDED",
                                       text_extraction_method="native_pdf_text", primary_token_count=len(tokens))
                            if decision.image_review_required:
                                row.update(ocr_status="REVIEW_REQUIRED", needs_ocr=True)
                                row["warnings"].append("SMALL_RASTER_REGIONS_DEFERRED")
                                reviews.append({**_page_review(row, "SMALL_RASTER_REGIONS_DEFERRED"),
                                                "scope": "RASTER_COVERAGE", "coverage": "UNRESOLVED",
                                                "unresolved_image_boxes": row["unresolved_image_boxes"]})
                            for token in tokens:
                                clipped = token.native_unclipped_polygon_pdf is not None
                                native_records.append(token_record(token, row, decision={"review_action": "REVIEW"} if clipped else None))
                                if clipped:
                                    row["ocr_status"] = "REVIEW_REQUIRED"
                                    row["needs_ocr"] = True
                                    row["warnings"].append("NATIVE_TEXT_AT_PAGE_EDGE")
                                    reviews.append({**_page_review(row, "NATIVE_TEXT_AT_PAGE_EDGE"),
                                                    "scope": "TOKEN", "review_id": f"native-edge-{token.token_id}",
                                                    "source_token_ids": [token.token_id],
                                                    "polygon_pdf": [list(point) for point in token.polygon_pdf],
                                                    "native_unclipped_polygon_pdf": [list(point) for point in token.native_unclipped_polygon_pdf]})
                        elif item.document_sha256 in holdout and not config.allow_holdout:
                            row["ocr_status"] = "REVIEW_REQUIRED"
                            row["warnings"].append("HOLDOUT_PROTECTED")
                        elif selected and (item.role, index + 1) not in selected:
                            row["ocr_status"] = "REVIEW_REQUIRED"
                            row["warnings"].append("OCR_PAGE_NOT_SELECTED")
                        else:
                            if progress:
                                print(f"Integrated OCR: {item.role} page {index + 1}/{document.page_count}", flush=True)
                            rendered = render_pdf_page(paths[item.role], index + 1, cache_root / "renders",
                                                       config=config.render, source_label=item.source_path)
                            record = {
                                "render_id": rendered.metadata.render_id, "source_pdf": str(paths[item.role]),
                                "document_id": item.document_id, "document_type": item.document_type,
                                "document_sha256": item.document_sha256, "page_number": index + 1,
                                "sheet": row["sheet"] or None, "split": "HOLDOUT" if item.document_sha256 in holdout else "DEVELOPMENT",
                                "image_path": str(rendered.image_path.resolve()), "metadata_path": str(rendered.metadata_path.resolve()),
                                "image_sha256": rendered.metadata.image_sha256,
                            }
                            row["render_id"] = record["render_id"]
                            render_records.append(record)
                            manifest = stages / "page_runs" / f"{item.document_id}-{index + 1}.jsonl"
                            _atomic_write(manifest, jsonl([record]))
                            # Blank pages never initialize model dependencies.
                            if not rendered.metadata.is_usable:
                                result = OCRPageResult(context, OCRPageStatus.REVIEW_REQUIRED, "ocr_paddleocr", "not-loaded",
                                                       warnings=("RENDER_NOT_USABLE",))
                            else:
                                if backend is None:
                                    backend = primary_factory()
                                if max(context.page_width_points, context.page_height_points) >= config.large_sheet_points:
                                    selected_boxes = None
                                    if guidance is not None and not selected:
                                        from .targeting import structural_search
                                        try:
                                            selected_boxes, search_record = structural_search(
                                                page, context, guidance, backend, stages / 'targeting/locators',
                                                item.source_path, item.document_sha256)
                                        except Exception as error:
                                            search_record = {'coverage': 'FALLBACK_FULL_OCR',
                                                             'error': f'{type(error).__name__}:{error}'}
                                        _atomic_write(stages / f'targeting/search-{item.document_id}-{index + 1}.json',
                                                      json.dumps(search_record, sort_keys=True))
                                        row['structural_search_coverage'] = search_record['coverage']
                                    tiled = run_tiled_manifest(manifest, workspace=workspace, tile_cache=cache_root / "tiles",
                                                               backend=backend, tile_config=config.tiles,
                                                               selected_boxes_pdf=selected_boxes,
                                                               checkpoints=tile_checkpoints,
                                                               progress=(lambda n, total, tile: print(f"  tile {n}/{total}: {tile.tile_id}", flush=True)) if progress else None)[0]
                                    result = tiled.result
                                    _atomic_write(manifest.with_suffix(".tiles.jsonl"), jsonl([
                                        {"tile": asdict(tile), "result": tile_result.to_dict()} for tile, tile_result in tiled.tiles]))
                                    _atomic_write(manifest.with_suffix(".duplicates.json"), json.dumps(tiled.duplicate_groups))
                                else:
                                    result = run_render_manifest(manifest, workspace=workspace, backend=backend)[0][1]
                                if result.context != context:
                                    raise ValueError(f"Primary result context differs from source page: {result.processing_error}")
                            validate_page_tokens(result.tokens, context)
                            primary_record = {**result.to_dict(), "render_id": row["render_id"]}
                            if rendered.metadata.is_usable:
                                from .table_localization import ruled_table_detections
                                try:
                                    primary_record['layout_detections'] = [asdict(d) for d in
                                        ruled_table_detections(rendered.image_path, context)]
                                except Exception as error:
                                    row['warnings'].append(f'TABLE_LOCALIZATION_UNAVAILABLE:{error}')
                            primary_records.append(primary_record)
                            _atomic_write(manifest.with_suffix(".result.json"), json.dumps(primary_record, sort_keys=True))
                            row.update(ocr_applied=rendered.metadata.is_usable and result.status != OCRPageStatus.FAILED, ocr_status=result.status.value,
                                       text_extraction_method=result.engine, processing_error=result.processing_error or "",
                                       warnings=row["warnings"] + list(result.warnings))
                except (KeyboardInterrupt, SystemExit) as error:
                    row["processing_error"] = f"INTERRUPTED:{type(error).__name__}"
                    checkpoints.save(checkpoint_key, {"row": row, "native": native_records[n0:],
                        "primary": primary_records[p0:], "renders": render_records[r0:], "reviews": reviews[v0:]}, reusable=False)
                    raise
                except CheckpointError:
                    raise
                except Exception as error:
                    row["processing_error"] = f"{type(error).__name__}: {error}"
                    row["ocr_status"] = "FAILED"
                    # Maintain valid source context, even if an older stage's failure fallback uses page 1.
                    if not any(record["context"]["document_id"] == item.document_id and record["context"]["page_number"] == index + 1
                               for record in primary_records):
                        primary_records.append({**_failure(context, error), "render_id": row["render_id"]})
                rows.append(row)
                checkpoints.save(checkpoint_key, {"row": row, "native": native_records[n0:],
                    "primary": primary_records[p0:], "renders": render_records[r0:], "reviews": reviews[v0:],
                    **({'routing_sha256': sha256_file(stages / 'routing' / f'page-{index+1}.json')}
                        if config.routing is not None and (stages / 'routing' / f'page-{index+1}.json').is_file() else {}),
                    "primary_provenance": {"runtime_versions": getattr(backend, "runtime_versions", {}),
                        "engine_version": getattr(backend, "engine_version", None)} if primary_records[p0:] else {}},
                    reusable=row["ocr_status"] != "FAILED" and all(r["status"] == "SUCCEEDED" for r in primary_records[p0:]))

    render_manifest = stages / "render_manifest.jsonl"
    primary_path = stages / "primary_page_results.jsonl"
    _atomic_write(render_manifest, jsonl(render_records))
    _atomic_write(primary_path, jsonl(primary_records))
    primary_provenance = {"config": asdict(config.paddle), "runtime_versions": getattr(backend, "runtime_versions", {}),
                          "engine_version": getattr(backend, "engine_version", None), "model_artifact_sha256": {}}
    if backend is None and restored_provenance:
        primary_provenance.update(restored_provenance)
        if primary_provenance["engine_version"] not in {None, "test-double"}:
            primary_provenance["model_artifact_sha256"] = model_artifact_hashes(paddle_cache, config.paddle)
    if backend is not None and getattr(backend, "engine_version", "test-double") != "test-double":
        try:
            primary_provenance["model_artifact_sha256"] = model_artifact_hashes(paddle_cache, config.paddle)
        except Exception as error:
            primary_provenance["provenance_error"] = f"{type(error).__name__}: {error}"
    structure_provenance = {}
    secondary_result = {"pages": [], "tokens": [], "comparisons": [], "decisions": [], "regions": [], "backends": []}
    if primary_records:
        region_pages = analyze_page_records(primary_records, config.regions)
        has_tables = any(region.region_type == RegionType.TABLE_OR_SCHEDULE for page in region_pages for region in page.analysis.regions)
        structure_backend = None
        if has_tables and config.enable_tables and config.table_backend == 'ruled':
            topology_args=dict(render_records={r['render_id']: r for r in render_records},workspace=workspace,
                crop_cache=cache_root/'regions',progress=progress,max_crop_pixels=config.max_crop_pixels)
            if config.routing is None:
                region_pages=enrich_ruled_regions(region_pages,**topology_args)
            else:
                from ..structural.resources import bounded_call
                topology_args['max_crop_pixels']=min(config.max_crop_pixels,config.routing.max_crop_pixels)
                try:
                    for rp in region_pages:
                        for region in rp.analysis.regions:
                            if region.region_type==RegionType.TABLE_OR_SCHEDULE:
                                xs,ys=zip(*region.polygon_pdf)
                                pixels=math.ceil((max(xs)-min(xs))*config.render.dpi/72)*math.ceil((max(ys)-min(ys))*config.render.dpi/72)
                                routed_budget.reserve(pixels,kind='TABLE_TOPOLOGY')
                    region_pages,_=bounded_call(Factory('topology',None),'process',(region_pages,),topology_args,routed_budget)
                except Exception as error:
                    for row in rows:
                        row['warnings'].append(f'RULED_TABLE_REGION_FAILED:{type(error).__name__}:{error}')
            from importlib.metadata import version, PackageNotFoundError
            versions = {}
            for package in ('opencv-python', 'opencv-contrib-python', 'opencv-python-headless', 'opencv-contrib-python-headless'):
                try:
                    versions[package] = version(package)
                except PackageNotFoundError:
                    versions[package] = None
            structure_provenance = {'backend': 'DETECTED_CLOSED_RULED_GRID_V1', 'runtime_versions': versions,
                                    'new_ocr_inference': False, 'pp_structure_tested': False}
        elif has_tables and config.enable_tables:
            try:
                structure_backend = structure_factory()
                region_pages = enrich_table_regions(region_pages, backend=structure_backend,
                                                     render_records={r["render_id"]: r for r in render_records},
                                                     workspace=workspace, crop_cache=cache_root / "regions", progress=progress,
                                                     max_crop_pixels=config.max_crop_pixels)
                structure_provenance = {"config": asdict(structure_backend.config),
                                        "runtime_versions": structure_backend.runtime_versions}
                if structure_backend.engine_version != "test-double":
                    try:
                        structure_provenance["model_artifact_sha256"] = _model_hashes(paddle_cache, structure_backend.config)
                    except Exception as error:
                        structure_provenance["provenance_error"] = str(error)
            except Exception as error:
                region_pages = [replace(page, status="PARTIAL" if page.status == "SUCCEEDED" else page.status,
                                        analysis=replace(page.analysis, warnings=page.analysis.warnings + (f"TABLE_BACKEND_FAILED:{error}",)))
                                if any(region.region_type == RegionType.TABLE_OR_SCHEDULE for region in page.analysis.regions) else page
                                for page in region_pages]
        elif has_tables:
            region_pages = [replace(page, status="PARTIAL" if page.status == "SUCCEEDED" else page.status,
                                    analysis=replace(page.analysis, warnings=page.analysis.warnings + ("TABLE_STRUCTURE_NOT_ENABLED",)))
                            if any(region.region_type == RegionType.TABLE_OR_SCHEDULE for region in page.analysis.regions) else page
                            for page in region_pages]
        regions_dir = stages / "regions"
        write_regions(region_pages, regions_dir, input_pages=primary_path, region_config=config.regions,
                      structure_backend=structure_backend, render_manifest=render_manifest,
                      ruled_tables_enabled=config.enable_tables and config.table_backend == 'ruled',
                      model_artifacts=structure_provenance.get("model_artifact_sha256", {}))
        if config.secondary != "none":
            try:
                secondary_result = run_secondary_regions(regions_dir, render_manifest, workspace=workspace,
                                                          crop_cache=cache_root / "regions", backend_factory=secondary_factory,
                                                          config=config.comparison, fallback_factory=fallback_factory,
                                                          allow_holdout=config.allow_holdout, max_crop_pixels=min(config.max_crop_pixels,config.routing.max_crop_pixels) if config.routing else config.max_crop_pixels, progress=progress,
                                                          checkpoints=Checkpoints(stages / "checkpoints/secondary",
                                                            {**checkpoint_policy, "regions": {name: sha256_file(regions_dir / name)
                                                              for name in ("region_page_results.jsonl", "ocr_regions.jsonl", "region_tokens.jsonl")}},
                                                            resume=resume_from / "ocr_stages/checkpoints/secondary" if resume_from else None,
                                                            weight_roots=weight_roots))
            except Exception as error:
                # A stage-level validation/provenance failure must not erase primary work.
                secondary_result["decisions"] = [
                    {"token_id": token.token_id, "document_id": token.document_id,
                     "page_number": token.page_number, "region_id": token.region_id,
                     "review_action": "ABSTAIN", "comparison_id": None,
                     "agreement": "SECONDARY_FAILED", "chosen": False}
                    for page in region_pages for token in page.analysis.tokens
                ]
                for row in rows:
                    if row["render_id"]:
                        row["warnings"].append(f"SECONDARY_STAGE_FAILED:{type(error).__name__}:{error}")
                        row["ocr_status"] = "PARTIAL" if row["ocr_status"] == "SUCCEEDED" else row["ocr_status"]
            write_secondary(secondary_result, stages / "secondary", directory=regions_dir, render_manifest=render_manifest,
                            config=config.comparison, settings={"integrated": True, "secondary": config.secondary}, overwrite=overwrite)
        decisions = {record["token_id"]: record for record in secondary_result["decisions"]}
        row_map = {(row["document_id"], row["page"]): row for row in rows}
        secondary_pages = {(p["context"]["document_id"], p["context"]["page_number"]): p for p in secondary_result["pages"]}
        for page in region_pages:
            row = row_map[(page.context.document_id, page.context.page_number)]
            validate_page_tokens(page.analysis.tokens, page.context)
            status = secondary_pages.get((page.context.document_id, page.context.page_number), {}).get("status", page.status)
            if ('TARGETED_OCR_INCOMPLETE_PAGE_COVERAGE' in row['warnings']
                    and status == 'SUCCEEDED'):
                status = 'PARTIAL'
            if any(warning.startswith("SECONDARY_STAGE_FAILED:") for warning in row["warnings"]) and status == "SUCCEEDED":
                status = "PARTIAL"
            row["ocr_status"] = status
            row["warnings"] = sorted(set(row["warnings"] + list(page.analysis.warnings)))
            row["processing_error"] = row["processing_error"] or page.processing_error or ""
            row["primary_token_count"] = len(page.analysis.tokens)
            text = " ".join(token.text for token in page.analysis.tokens)
            row["extracted_text_chars"] = len(text)
            row["needs_ocr"] = not bool(text.strip()) or status in {"FAILED", "PARTIAL", "REVIEW_REQUIRED"}
            row["page_type"] = classify_page(text, row["document_type"])
            from .table_annotations import checked_annotation_candidates
            annotation_ids = checked_annotation_candidates([t.to_dict() for t in page.analysis.tokens])
            for token in page.analysis.tokens:
                decision = decisions.get(token.token_id)
                threshold = config.comparison.critical_confidence_threshold if is_critical_reading(token.text) else config.comparison.low_confidence_threshold
                seam_unresolved = bool(token.reading_warnings)
                table_unresolved = token.region_type == "TABLE_OR_SCHEDULE" and (
                    (token.table_id is None and token.token_id not in annotation_ids) or not config.enable_tables
                    or any("TABLE_BACKEND_FAILED" in warning or "PP_STRUCTURE" in warning for warning in row["warnings"]))
                reason = "UNRESOLVED_TILE_SEAM" if seam_unresolved else "TABLE_STRUCTURE_UNRESOLVED" if table_unresolved else "LOW_CONFIDENCE_UNCHECKED"
                if seam_unresolved or table_unresolved or (decision is None and token.confidence < threshold):
                    decision = {"review_action": "REVIEW"}
                    reviews.append({**_page_review(row, reason), "review_id": f"token-{token.token_id}-{reason}",
                                    "scope": "TOKEN", "source_token_ids": [token.token_id],
                                    "polygon_pdf": [list(point) for point in token.polygon_pdf]})
                    if row["ocr_status"] == "SUCCEEDED":
                        row["ocr_status"] = "REVIEW_REQUIRED"
                    row["needs_ocr"] = True
                native_records.append(token_record(token, row, decision=decision))
        for payload in secondary_result["tokens"]:
            token = OCRToken.from_dict(payload)
            row = row_map[(token.document_id, token.page_number)]
            context = OCRPageContext(token.document_id, token.document_name, token.page_number, row["page_width"], row["page_height"], row["document_type"])
            validate_page_tokens((token,), context)
            row["secondary_token_count"] += 1
            native_records.append(token_record(token, row, hypothesis_role="SECONDARY", decision={"review_action": "SECONDARY_HYPOTHESIS"}))
        for comparison in secondary_result["comparisons"]:
            if comparison["review_action"] in {"REVIEW", "ABSTAIN"}:
                row = row_map[(comparison["document_id"], comparison["page_number"])]
                reviews.append({**comparison, "review_id": comparison["comparison_id"], "scope": "READING",
                                **{key: row[key] for key in ("project_id", "document_name", "document_sha256", "source_path", "coordinate_frame")},
                                "render_id": row["render_id"], "source_token_ids": comparison["primary_token_ids"] + comparison["secondary_token_ids"]})
    for row in rows:
        if row["ocr_status"] != "SUCCEEDED":
            reason = row["warnings"][0] if row["warnings"] else "PAGE_PROCESSING_FAILED" if row["processing_error"] else "PAGE_INCOMPLETE"
            reviews.append(_page_review(row, reason, action="ABSTAIN" if row["ocr_status"] == "FAILED" else "REVIEW"))
    for item in documents:
        if sha256_file(paths[item.role]) != item.document_sha256:
            raise ValueError("Source changed during integrated OCR; outputs cannot be trusted")
    native_records.sort(key=lambda r: (r["document_id"], r["page_number"], r["hypothesis_role"], r["token_id"]))
    summary = {
        "schema_version": 1, "result_schema": ('TRACE_C_STRUCTURAL_OCR_V1' if structural_only else 'TRACE_C_INTEGRATED_OCR_V1'), "project_id": pair.project_id,
        "input_scope": 'STRUCTURAL_ONLY' if structural_only else 'REPORT_PAIR',
        "pair": pair.to_dict(), "settings": settings, "cache_root": str(cache_root),
        "coordinate_frame": "ROTATED_PAGE_POINTS", "page_count": len(rows), "token_count": len(native_records),
        "review_count": len(reviews), "native_page_count": sum(row["native_text_reliable"] for row in rows),
        "ocr_page_count": sum(row["ocr_applied"] for row in rows),
        "status_counts": dict(sorted(Counter(row["ocr_status"] for row in rows).items())),
        "primary": primary_provenance, "structure": structure_provenance, "secondary": secondary_result["backends"],
        "resume": {"source": str(resume_from) if resume_from else None, "reused_pages": resumed_pages},
        "render_manifest_sha256": sha256_file(render_manifest), "primary_page_results_sha256": sha256_file(primary_path),
        "benchmark_manifest_sha256": sha256_file(workspace / "benchmarks/ocr/benchmark_manifest.csv")
        if (workspace / "benchmarks/ocr/benchmark_manifest.csv").exists() else None,
        "requires_semantic_validation": True,
        "geotechnical_guidance": guidance,
    }
    if config.routing is not None:
        from ..structural.processing import read_artifact, save_artifact
        routing_files = {}
        for route_file in sorted((stages / 'routing').glob('page-*.json')):
            route = read_artifact(route_file)
            route['downstream_regions'] = [r for r in secondary_result['regions'] if r['page_number'] == route['plan']['profile']['source']['page_number']]
            route['resources'] = routed_budget.snapshot()
            route['resources_scope'] = 'RUN_TOTAL'
            route['secondary_policy'] = config.secondary
            outcome_file = route_file.with_name(route_file.stem+'-outcome.json')
            save_artifact(outcome_file, route)
            routing_files[str(route_file.relative_to(output))] = sha256_file(route_file)
            routing_files[str(outcome_file.relative_to(output))] = sha256_file(outcome_file)
        summary['routing_artifacts'] = routing_files
    write_artifacts(output, rows, native_records, reviews, summary)
    return summary
