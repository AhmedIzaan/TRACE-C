"""Module 8: common native/OCR artifacts and provenance-preserving rule retrieval.

These are observations and candidates, never normalized engineering evidence.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import pymupdf as fitz

from ..extraction.baseline_candidate_extractor import Candidate, extract_values, matching_concepts, normalize_text
from .models import OCRPageContext, OCRSource, OCRToken, make_ocr_token_id
from .run_region_processing import _atomic_write


PAGE_FIELDS = (
    "document_id", "document_name", "document_type", "page", "page_type", "sheet",
    "page_width", "page_height", "native_text_chars", "extracted_text_chars",
    "needs_ocr", "ocr_applied", "text_extraction_method", "processing_error",
)
OCR_PAGE_FIELDS = PAGE_FIELDS + (
    "project_id", "role", "document_sha256", "source_path", "coordinate_frame",
    "native_text_reliable", "ocr_required", "selection_reasons", "ocr_status",
    "render_id", "primary_token_count", "secondary_token_count", "warnings",
    "uncovered_image_fraction", "structural_search_coverage",
    "largest_uncovered_image_fraction", "unresolved_image_boxes",
)


def jsonl(records) -> str:
    return "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records)


def write_csv(path: Path, rows: list[dict], fields: tuple[str, ...]) -> None:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: json.dumps(value, sort_keys=True) if isinstance(value, (list, dict)) else value
                         for key, value in row.items()})
    _atomic_write(path, stream.getvalue())


def native_tokens(page: fitz.Page, context: OCRPageContext) -> tuple[OCRToken, ...]:
    """One embedded-text block per token; native text has no measured OCR confidence."""
    tokens = []
    for occurrence, block in enumerate(page.get_text("blocks", sort=True)):
        if block[6] != 0 or not str(block[4]).strip():
            continue
        x0, y0, x1, y1 = block[:4]
        polygon = tuple(tuple(fitz.Point(x, y) * page.rotation_matrix)
                        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
        original_polygon = polygon
        polygon = tuple((max(0.0, min(context.page_width_points, x)), max(0.0, min(context.page_height_points, y)))
                        for x, y in polygon)
        text = normalize_text(block[4])
        tokens.append(OCRToken(
            token_id=make_ocr_token_id(document_id=context.document_id, page_number=context.page_number,
                                       text=text, polygon_pdf=polygon, engine="native_pdf_text", occurrence=occurrence),
            document_id=context.document_id, document_name=context.document_name,
            page_number=context.page_number, text=text, polygon_pdf=polygon,
            confidence=None, engine="native_pdf_text", engine_version=fitz.VersionBind,
            source=OCRSource.NATIVE_PDF_TEXT,
            native_unclipped_polygon_pdf=original_polygon if original_polygon != polygon else None,
        ))
    return tuple(tokens)


def validate_page_tokens(tokens: tuple[OCRToken, ...], context: OCRPageContext) -> None:
    ids = set()
    for token in tokens:
        if (token.document_id, token.document_name, token.page_number) != (
            context.document_id, context.document_name, context.page_number
        ):
            raise ValueError("Token source identity disagrees with confirmed page")
        if token.token_id in ids:
            raise ValueError("Duplicate token ID on integrated page")
        ids.add(token.token_id)
        for x, y in token.polygon_pdf:
            if not -1e-6 <= x <= context.page_width_points + 1e-6 or not -1e-6 <= y <= context.page_height_points + 1e-6:
                raise ValueError("Token polygon lies outside original displayed PDF page")


def token_record(token: OCRToken, page: dict, *, decision: dict | None = None,
                 hypothesis_role: str = "PRIMARY") -> dict:
    action = (decision or {}).get("review_action", "NATIVE_NOT_SCORED" if token.source == OCRSource.NATIVE_PDF_TEXT else "UNCHECKED")
    if token.reading_warnings:
        action = 'REVIEW'
    return {
        **token.to_dict(),
        **{key: page[key] for key in ("project_id", "role", "document_type", "document_sha256", "source_path", "coordinate_frame")},
        "render_id": page.get("render_id"), "hypothesis_role": hypothesis_role,
        "review_action": action, "comparison_id": (decision or {}).get("comparison_id"),
        "value_hints_eligible": hypothesis_role == "PRIMARY" and action not in {"REVIEW", "ABSTAIN"},
        "requires_semantic_validation": True,
    }


def candidates_from_tokens(tokens: list[dict], page: dict) -> list[dict]:
    """Reuse baseline concept/value rules; group spatially, never choose a conflicting value."""
    groups = defaultdict(list)
    for token in tokens:
        if token["hypothesis_role"] != "PRIMARY":
            continue
        # A table cell is not interchangeable with neighboring cells or primary text.
        key = (token["engine"], token.get("region_id") or token["token_id"],
               token.get('line_id') or token['token_id'],
               token.get("table_id"), token.get("table_row_index"), token.get("table_column_index"))
        groups[key].append(token)
    candidates = []
    for _, group in sorted(groups.items(), key=lambda item: str(item[0])):
        group.sort(key=lambda token: (token["bbox_pdf"][1], token["bbox_pdf"][0], token["token_id"]))
        text = normalize_text(" ".join(token["text"] for token in group))
        bbox = [min(token["bbox_pdf"][0] for token in group), min(token["bbox_pdf"][1] for token in group),
                max(token["bbox_pdf"][2] for token in group), max(token["bbox_pdf"][3] for token in group)]
        ids = [token["token_id"] for token in group]
        actions = {token["review_action"] for token in group}
        action = "ABSTAIN" if "ABSTAIN" in actions else "REVIEW" if "REVIEW" in actions else (
            "UNCHECKED" if "UNCHECKED" in actions else "KEEP_PRIMARY" if "KEEP_PRIMARY" in actions else "NATIVE_NOT_SCORED")
        seen = set()
        # Confirmed structural notes often quote geotechnical criteria and can be
        # text-classified as GEOTECHNICAL. Their authoritative document role must
        # still search both structural and geotechnical coordination concepts.
        retrieval_type = "STRUCTURAL" if page["document_type"] == "STRUCTURAL_OR_DRAWING_SET" else page["page_type"]
        for concept, match in matching_concepts(text, retrieval_type, page["document_type"]):
            if concept in seen:
                continue
            seen.add(concept)
            values = extract_values(text, concept) if action not in {"REVIEW", "ABSTAIN"} else []
            identity = json.dumps([ids, concept], sort_keys=True)
            identifier = "candidate-" + hashlib.sha256(identity.encode()).hexdigest()[:20]
            candidate = Candidate(
                candidate_id=identifier, document_id=page["document_id"], document_name=page["document_name"],
                document_type=page["document_type"], page_type=page["page_type"], page_number=page["page"],
                sheet=page["sheet"] or None, evidence_type=concept, source_text=text, bbox=bbox,
                context_text=text, context_bbox=bbox, match_text=normalize_text(match.group(0)),
                extracted_values=values, candidate_quality="VALUE_BEARING" if values else "MENTION_ONLY",
                extraction_method=group[0]["engine"] + "+rules",
            )
            candidates.append({**asdict(candidate), "source_token_ids": ids,
                               "source_polygons_pdf": [token["polygon_pdf"] for token in group],
                               "document_sha256": page["document_sha256"], "source_path": page["source_path"],
                               "coordinate_frame": page["coordinate_frame"], "ocr_review_action": action,
                               "requires_semantic_validation": True})
    return candidates


def write_artifacts(output: Path, pages: list[dict], tokens: list[dict], reviews: list[dict], summary: dict) -> None:
    """Publish complete serialized files atomically; summary is written last."""
    output.mkdir(parents=True, exist_ok=True)
    token_ids = [token["token_id"] for token in tokens]
    if len(set(token_ids)) != len(token_ids):
        raise ValueError("Integrated token IDs are not globally unique")
    candidates = []
    by_page = defaultdict(list)
    for token in tokens:
        by_page[(token["document_id"], token["page_number"])].append(token)
    for page in pages:
        page_tokens = by_page[(page["document_id"], page["page"])]
        candidates.extend(candidates_from_tokens(page_tokens, page))
    # Additive OCR artifacts; ordinary pipeline filenames remain downstream-compatible.
    write_csv(output / "ocr_page_inventory.csv", pages, OCR_PAGE_FIELDS)
    _atomic_write(output / "ocr_tokens.jsonl", jsonl(tokens))
    _atomic_write(output / "ocr_review_queue.jsonl", jsonl(reviews))
    write_csv(output / "page_inventory.csv", pages, PAGE_FIELDS)
    _atomic_write(output / "evidence_candidates.jsonl", jsonl(candidates))
    summary["candidate_count"] = len(candidates)
    summary["output_sha256"] = {
        name: hashlib.sha256((output / name).read_bytes()).hexdigest()
        for name in ("ocr_page_inventory.csv", "ocr_tokens.jsonl", "ocr_review_queue.jsonl", "page_inventory.csv", "evidence_candidates.jsonl")
    }
    _atomic_write(output / "ocr_run_summary.json", json.dumps(summary, sort_keys=True, indent=2) + "\n")
