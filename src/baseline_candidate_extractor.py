#!/usr/bin/env python3
"""Deterministic first-pass evidence candidate retrieval for TRACE-C.

The output is deliberately *candidate* data, not verified engineering evidence.
Native PDF text is preferred; optional OCR is only attempted for low-text pages.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional, TextIO

import pymupdf as fitz

try:  # Supports both ``python src/...py`` and importing ``src`` in tests.
    from .ocr_backend import OCRBackend, TesseractOCRBackend
except ImportError:
    from ocr_backend import OCRBackend, TesseractOCRBackend


GEO_CONCEPTS = {
    "allowable_bearing_pressure": [r"allowable.{0,35}bearing", r"bearing.{0,25}(?:pressure|capacity)"],
    "groundwater": [r"ground\s*water", r"free water", r"water seepage"],
    "site_class": [r"site\s+class"],
    "settlement": [r"settlement", r"subsidence"],
    "footing_embedment": [r"(?:minimum\s+)?(?:footing|foundation).{0,45}(?:embed|depth|below)"],
    "footing_width": [r"(?:minimum\s+)?(?:footing|foundation).{0,45}width"],
    "liquefaction": [r"liquefaction", r"liquefiable"],
    "expansion_index": [r"expansion\s+index", r"expansive\s+soil"],
    "compaction": [r"compaction", r"relative\s+compaction"],
    "earthwork_fill": [r"engineered\s+fill", r"structural\s+fill", r"earthwork"],
    "lateral_earth_pressure": [r"lateral.{0,25}(?:earth|soil).{0,25}pressure", r"equivalent\s+fluid\s+pressure"],
    "soil_classification": [r"\bUSCS\b", r"unified\s+soil\s+classification", r"\b(?:CL|CH|ML|MH|SM|SC|SW|SP|GW|GP|GM|GC)\b"],
    "seismic_parameter": [r"\bSDS\b", r"\bSD1\b", r"\bSs\b", r"\bS1\b", r"seismic\s+design"],
}

STRUCT_CONCEPTS = {
    "foundation_plan": [r"foundation\s+plan"],
    "foundation_note": [r"foundation", r"geotechnical"],
    "footing": [r"\bfooting", r"spread\s+footing", r"strip\s+footing"],
    "slab": [r"slab[- ]on[- ]grade", r"\bslab\b"],
    "beam": [r"\bbeam\b", r"\b(?:W|HSS)\d+[xX]\d+"],
    "column": [r"\bcolumn\b"],
    "design_load": [r"design\s+load", r"live\s+load", r"dead\s+load", r"wind\s+load", r"seismic\s+load"],
    "concrete_strength": [r"concrete.{0,80}(?:psi|ksi)", r"\bf\s*['’′]\s*c\b"],
    "reinforcement": [r"reinforc", r"#(?:[3-9]|1[0148])\b", r"rebar"],
    "detail_reference": [r"\b(?:detail|section)\b.{0,25}\bS\d[.\d]*\b"],
    "elevation": [r"top\s+of\s+(?:foundation|footing|slab|concrete|steel)", r"\bT\.O\.[A-Z.]"],
}

PRESSURE_UNIT_RE = r"pounds?\s+per\s+square\s+foot|psf|psi|ksi|pcf|ksf"
LENGTH_UNIT_RE = r"inches?|in\.|feet|foot|ft\."
NUMBER_RE = r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
NUMBER_UNIT_RE = re.compile(
    rf"(?<![#\w])(?P<value>{NUMBER_RE})(?:\s*-\s*|\s*)(?P<unit>{PRESSURE_UNIT_RE}|{LENGTH_UNIT_RE}|%|percent|g)(?=$|[\s,;:.)\]])",
    re.IGNORECASE,
)
ARCH_DIM_RE = re.compile(r"(?<![\w#])(?P<value>-?\d+\s*'\s*(?:-\s*\d+(?:\.\d+)?\s*\")?)")
SHEET_TOKEN_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{1,2}\d{1,2}(?:\.\d{1,2})?)(?![A-Z0-9])", re.I)
SOIL_CODE_RE = re.compile(r"\b(CL|CH|ML|MH|SM|SC|SW|SP|GW|GP|GM|GC)\b", re.I)

CANONICAL_UNITS = {
    "pound per square foot": "psf",
    "pounds per square foot": "psf",
    "in": "inches",
    "in.": "inches",
    "inch": "inches",
    "inches": "inches",
    "ft": "feet",
    "ft.": "feet",
    "foot": "feet",
    "feet": "feet",
    "psf": "psf",
    "psi": "psi",
    "ksi": "ksi",
    "pcf": "pcf",
    "ksf": "ksf",
    "%": "%",
    "percent": "%",
    "g": "g",
}


@dataclass
class Candidate:
    candidate_id: str
    document_id: str
    document_name: str
    document_type: str
    page_type: str
    page_number: int
    sheet: Optional[str]
    evidence_type: str
    source_text: str
    bbox: list[float]
    context_text: str
    context_bbox: list[float]
    match_text: str
    extracted_values: list[dict]
    candidate_quality: str
    extraction_method: str
    status: str = "CANDIDATE"


@dataclass
class ProcessResult:
    pages: int = 0
    candidates: int = 0
    page_errors: int = 0


@dataclass(frozen=True)
class DocumentClassification:
    document_type: str
    confidence: str
    geotechnical_score: int
    structural_score: int
    matched_signals: tuple[str, ...]
    needs_review: bool = False
    review_reason: Optional[str] = None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def classify_document_detailed(name: str, sample: str) -> DocumentClassification:
    """Classify a document and expose the signals used for auditable separation."""
    filename = Path(name).name.lower()
    text = sample[:30000].lower()
    signals: list[str] = []
    geotechnical_score = 0
    structural_score = 0

    filename_signals = (
        ("geotechnical", r"(?:geotech|geotechnical|soil[-_ ]?(?:report|investigation)|subsurface|boring[-_ ]?log|density[-_ ]?test)", 7),
        ("structural", r"(?:structural|drawing|dwg|plans?|as[-_ ]?built|framing|foundation[-_ ]?plan|structural[-_ ]?calc)", 7),
    )
    for family, pattern, weight in filename_signals:
        if re.search(pattern, filename, re.I):
            if family == "geotechnical":
                geotechnical_score += weight
            else:
                structural_score += weight
            signals.append(f"filename:{family}:{pattern}")

    content_signals = (
        # A lone reference to a "geotechnical report" occurs frequently in
        # contracts and drawing notes. It needs a second geotechnical signal
        # unless the filename is already decisive.
        ("geotechnical", r"geotechnical\s+(?:engineering\s+)?(?:report|investigation)", 2, "geotechnical report"),
        ("geotechnical", r"subsurface\s+(?:conditions|investigation|exploration)", 3, "subsurface"),
        ("geotechnical", r"\b(?:soil|test)\s+borings?\b|\bboring\s+logs?\b", 3, "borings"),
        ("geotechnical", r"foundation\s+recommendations?", 3, "foundation recommendations"),
        ("geotechnical", r"liquefaction\s+(?:analysis|potential)", 2, "liquefaction"),
        ("geotechnical", r"unified\s+soil\s+classification", 2, "soil classification"),
        ("geotechnical", r"relative\s+compaction|maximum\s+dry\s+density", 1, "soil compaction"),
        ("structural", r"general\s+structural\s+notes|structural\s+drawings?", 4, "structural notes/drawings"),
        ("structural", r"foundation\s+plan", 3, "foundation plan"),
        ("structural", r"(?:roof|floor)\s+framing\s+plan|framing\s+plan", 3, "framing plan"),
        ("structural", r"structural\s+(?:engineer|design|calculations?)", 2, "structural design"),
        ("structural", r"reinforcing\s+steel|reinforcement\s+notes?|rebar", 2, "reinforcement"),
        ("structural", r"\bdesign\s+loads?\b", 1, "design loads"),
    )
    for family, pattern, weight, label in content_signals:
        if re.search(pattern, text, re.I):
            if family == "geotechnical":
                geotechnical_score += weight
            else:
                structural_score += weight
            signals.append(f"content:{family}:{label}")

    margin = abs(geotechnical_score - structural_score)
    maximum = max(geotechnical_score, structural_score)
    if geotechnical_score >= 3 and geotechnical_score >= structural_score + 2:
        document_type = "GEOTECHNICAL"
    elif structural_score >= 3 and structural_score >= geotechnical_score + 2:
        document_type = "STRUCTURAL_OR_DRAWING_SET"
    else:
        document_type = "OTHER"

    needs_review = maximum >= 3 and margin < 2
    review_reason = "Conflicting geotechnical and structural classification signals" if needs_review else None
    if document_type == "OTHER" and len(text.strip()) < 80:
        needs_review = True
        review_reason = "Insufficient native text and no decisive filename signal"
    confidence = "HIGH" if maximum >= 7 and margin >= 4 else "MEDIUM" if maximum >= 3 and margin >= 2 else "LOW"
    return DocumentClassification(
        document_type=document_type,
        confidence=confidence,
        geotechnical_score=geotechnical_score,
        structural_score=structural_score,
        matched_signals=tuple(signals),
        needs_review=needs_review,
        review_reason=review_reason,
    )


def classify_document(name: str, sample: str) -> str:
    """Backward-compatible document-type wrapper."""
    return classify_document_detailed(name, sample).document_type


def classify_page(text: str, document_type: str) -> str:
    lowered = text.lower()
    geo_score = sum(bool(re.search(pattern, lowered, re.I)) for patterns in GEO_CONCEPTS.values() for pattern in patterns)
    structural_score = sum(bool(re.search(pattern, lowered, re.I)) for patterns in STRUCT_CONCEPTS.values() for pattern in patterns)
    if geo_score >= max(2, structural_score + 1):
        return "GEOTECHNICAL"
    if structural_score >= max(2, geo_score + 1):
        return "STRUCTURAL"
    if document_type == "GEOTECHNICAL" and geo_score:
        return "GEOTECHNICAL"
    return "OTHER_OR_MIXED"


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def blocks_with_text(page: fitz.Page, textpage: Optional[fitz.TextPage] = None) -> Iterator[tuple[list[float], str]]:
    for block in page.get_text("blocks", textpage=textpage, sort=True):
        x0, y0, x1, y1, text, *_ = block
        cleaned = normalize_text(text)
        if cleaned:
            yield [float(x0), float(y0), float(x1), float(y1)], cleaned


def _number_unit_values(text: str, allowed_units: set[str]) -> list[dict]:
    values = []
    for match in NUMBER_UNIT_RE.finditer(text):
        raw_unit = normalize_text(match.group("unit")).lower()
        unit = CANONICAL_UNITS.get(raw_unit, raw_unit)
        if unit in allowed_units:
            values.append({"value": match.group("value"), "unit": unit})
    return values


def _architectural_dimensions(text: str) -> list[dict]:
    return [{"value": normalize_text(match.group("value")), "unit": "ft-in"} for match in ARCH_DIM_RE.finditer(text)]


def _deduplicate_values(values: list[dict]) -> list[dict]:
    result = []
    seen = set()
    for value in values:
        key = tuple(sorted(value.items()))
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result[:12]


def extract_values(text: str, concept: str) -> list[dict]:
    """Extract only units meaningful to the matched concept."""
    lengths = {"feet", "inches"}
    values: list[dict] = []
    if concept == "site_class":
        for match in re.finditer(
            r"site\s+class(?:ification)?(?:\s*\([^)]*\))?\s*(?:is|:|-)?\s*([A-F])\b",
            text,
            re.I,
        ):
            values.append({"value": match.group(1).upper(), "unit": None})
    elif concept == "soil_classification":
        values.extend({"value": match.group(1).upper(), "unit": None} for match in SOIL_CODE_RE.finditer(text))
    elif concept == "expansion_index":
        pattern = rf"expansion\s+index(?:\s*\([^)]*\))?\s*(?P<qualifier>less\s+than|greater\s+than|<=|>=|<|>|of|=|:)?\s*(?P<value>{NUMBER_RE})"
        for match in re.finditer(pattern, text, re.I):
            value = {"value": match.group("value"), "unit": None}
            qualifier = (match.group("qualifier") or "").lower()
            if qualifier:
                value["qualifier"] = {"less than": "<", "greater than": ">"}.get(qualifier, qualifier)
            values.append(value)
    elif concept == "reinforcement":
        for match in re.finditer(r"#(?:[3-9]|1[0148])\b(?![A-Z])", text, re.I):
            values.append({"value": match.group(0).upper(), "unit": "bar_size"})
    elif concept == "allowable_bearing_pressure":
        values.extend(_number_unit_values(text, {"psf", "ksf"}))
    elif concept == "lateral_earth_pressure":
        values.extend(_number_unit_values(text, {"psf", "pcf"}))
    elif concept == "concrete_strength":
        # Keep concrete values in their own sentence / numbered note. This
        # prevents a following rebar-yield value from being assigned to concrete.
        segments = re.split(r"(?=\b\d+\.\))|(?<=[.;])\s+", text)
        concrete_segments = [
            segment for segment in segments
            if re.search(r"\bconcrete\b|\bf\s*['’′]\s*c\b", segment, re.I)
        ]
        for segment in concrete_segments:
            values.extend(_number_unit_values(segment, {"psi", "ksi"}))
    elif concept == "design_load":
        values.extend(_number_unit_values(text, {"psf", "psi", "ksi"}))
    elif concept == "compaction":
        values.extend(_number_unit_values(text, {"%"}))
    elif concept == "seismic_parameter":
        values.extend(_number_unit_values(text, {"g"}))
    elif concept == "liquefaction":
        values.extend(_number_unit_values(text, lengths | {"g"}))
    elif concept in {"footing_width", "footing_embedment", "groundwater", "settlement", "earthwork_fill"}:
        values.extend(_number_unit_values(text, lengths | ({"%"} if concept == "earthwork_fill" else set())))
        values.extend(_architectural_dimensions(text))
    elif concept in {"footing", "slab", "beam", "column", "elevation"}:
        values.extend(_number_unit_values(text, lengths))
        values.extend(_architectural_dimensions(text))
    return _deduplicate_values(values)


def detect_sheet(page: fitz.Page, textpage: Optional[fitz.TextPage] = None) -> Optional[str]:
    """Prefer compact identifiers in the bottom-right title-block region."""
    width, height = page.rect.width, page.rect.height
    scored: list[tuple[float, str]] = []
    for bbox, text in blocks_with_text(page, textpage):
        if len(text) > 250:
            continue
        x0, y0, _, _ = bbox
        for match in SHEET_TOKEN_RE.finditer(text):
            token = match.group(1).upper()
            score = 0.0
            if x0 >= width * 0.75:
                score += 2
            if y0 >= height * 0.75:
                score += 3
            if x0 >= width * 0.9 and y0 >= height * 0.9:
                score += 4
            if normalize_text(text).upper() == token:
                score += 3
            if token.startswith("S"):
                score += 0.5
            scored.append((score, token))
    if not scored:
        return None
    score, token = max(scored, key=lambda item: (item[0], item[1]))
    return token if score >= 6 else None


def _context_allows_match(
    concept: str,
    match: re.Match[str],
    text: str,
    page_type: str,
    document_type: str,
) -> bool:
    """Reject ambiguous abbreviations unless the page supplies domain context."""
    matched = match.group(0)
    if concept == "reinforcement" and matched.startswith("#"):
        if re.search(r"\b(?:addendum|revision|rev\.?|keynote|note)\s*#?\s*\d+", text, re.I):
            return False
        has_rebar_context = bool(re.search(r"reinforc|rebar|bar\s+(?:size|mark|schedule)|dowel|\bO\.?C\.?\b", text, re.I))
        if page_type != "STRUCTURAL" and not has_rebar_context:
            return False
    if concept == "soil_classification" and SOIL_CODE_RE.fullmatch(matched):
        # Document type is intentionally authoritative here: page type itself
        # can be pushed toward GEOTECHNICAL by several OCR-generated code tokens.
        geotechnical_context = document_type == "GEOTECHNICAL"
        explicit_soil_context = bool(re.search(
            r"\b(?:USCS|unified\s+soil\s+classification|soil\s+(?:type|classification)|boring|test\s+pit)\b",
            text,
            re.I,
        ))
        if not geotechnical_context and not explicit_soil_context:
            return False
    if concept == "seismic_parameter" and re.fullmatch(r"SDS|SD1|Ss|S1", matched, re.I):
        has_explicit_seismic_context = bool(re.search(
            r"\b(?:seismic|spectral|acceleration|site\s+coefficient)\b",
            text,
            re.I,
        ))
        has_geotechnical_value = document_type == "GEOTECHNICAL" and bool(re.search(rf"{NUMBER_RE}\s*g\b", text, re.I))
        if not (has_explicit_seismic_context or has_geotechnical_value):
            return False
    return True


def matching_concepts(text: str, page_type: str, document_type: str = "OTHER") -> Iterator[tuple[str, re.Match[str]]]:
    if page_type == "GEOTECHNICAL":
        dictionaries = [GEO_CONCEPTS]
    elif page_type == "STRUCTURAL":
        # Structural notes commonly repeat geotechnical coordination fields
        # such as compaction, bearing pressure, groundwater, and Site Class.
        # Searching both dictionaries is required for cross-document inventory.
        dictionaries = [STRUCT_CONCEPTS, GEO_CONCEPTS]
    else:
        dictionaries = [GEO_CONCEPTS, STRUCT_CONCEPTS]
    seen = set()
    for dictionary in dictionaries:
        for concept, patterns in dictionary.items():
            if concept in seen:
                continue
            matches = [re.search(pattern, text, re.I) for pattern in patterns]
            matches = [match for match in matches if match is not None]
            matches = [
                match for match in matches
                if _context_allows_match(concept, match, text, page_type, document_type)
            ]
            if matches:
                seen.add(concept)
                yield concept, min(matches, key=lambda match: match.start())


def source_context(text: str, match: re.Match[str], max_chars: int = 700) -> str:
    """Return a bounded, relevant substring instead of an entire dense PDF block."""
    cleaned = normalize_text(text)
    if len(cleaned) <= max_chars:
        return cleaned
    needle = normalize_text(match.group(0))
    center = cleaned.lower().find(needle.lower())
    center = center + len(needle) // 2 if center >= 0 else len(cleaned) // 2
    start = max(0, center - max_chars // 2)
    end = min(len(cleaned), start + max_chars)
    start = max(0, end - max_chars)
    if start:
        boundary = cleaned.find(" ", start)
        start = boundary + 1 if boundary >= 0 else start
    if end < len(cleaned):
        boundary = cleaned.rfind(" ", start, end)
        end = boundary if boundary >= 0 else end
    return cleaned[start:end].strip()


def expanded_block_context(
    blocks: list[tuple[list[float], str]],
    anchor_index: int,
    page_width: float,
    page_height: float,
    anchor_text: str,
    *,
    max_neighbors: int = 4,
    max_chars: int = 1400,
) -> tuple[str, list[float]]:
    """Add nearby blocks when a matched block contains no typed value.

    The original source text and bbox remain unchanged. The returned context has
    its own union bbox so later semantic extraction can inspect table cells or
    notes adjacent to the trigger without weakening citation provenance.
    """
    anchor_bbox = blocks[anchor_index][0]
    ax0, ay0, ax1, ay1 = anchor_bbox
    candidates: list[tuple[float, int]] = []
    for index, (bbox, _) in enumerate(blocks):
        if index == anchor_index:
            continue
        x0, y0, x1, y1 = bbox
        dx = max(0.0, x0 - ax1, ax0 - x1)
        dy = max(0.0, y0 - ay1, ay0 - y1)
        normalized_dx = dx / max(page_width, 1.0)
        normalized_dy = dy / max(page_height, 1.0)
        overlaps_x = not (x1 < ax0 or x0 > ax1)
        overlaps_y = not (y1 < ay0 or y0 > ay1)
        is_near = (
            (overlaps_x and normalized_dy <= 0.08)
            or (overlaps_y and normalized_dx <= 0.12)
            or (normalized_dx <= 0.06 and normalized_dy <= 0.05)
        )
        if is_near:
            candidates.append((normalized_dx + normalized_dy, index))

    selected = [anchor_index] + [index for _, index in sorted(candidates)[:max_neighbors]]
    texts = [anchor_text]
    for index in selected[1:]:
        neighbor = blocks[index][1]
        if neighbor and neighbor not in texts:
            texts.append(neighbor)
    context_text = " | ".join(texts)[:max_chars].rstrip()
    boxes = [blocks[index][0] for index in selected]
    context_bbox = [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]
    return context_text, context_bbox


def _pdfs_under(directory: Path) -> list[Path]:
    return sorted((path for path in directory.rglob("*") if path.is_file() and path.suffix.lower() == ".pdf"), key=lambda path: path.as_posix().casefold())


def _safe_extract_zip(archive: Path, destination: Path) -> None:
    destination_resolved = destination.resolve()
    with zipfile.ZipFile(archive) as zipped:
        for member in zipped.infolist():
            target = (destination / member.filename).resolve()
            if target != destination_resolved and destination_resolved not in target.parents:
                raise ValueError(f"Unsafe ZIP member path: {member.filename}")
        zipped.extractall(destination)


def iter_pdfs(input_path: Path, work: Path) -> Iterable[Path]:
    if input_path.is_dir():
        yield from _pdfs_under(input_path)
    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        yield input_path
    elif input_path.is_file() and input_path.suffix.lower() == ".zip":
        destination = work / "unzipped"
        destination.mkdir(parents=True, exist_ok=True)
        _safe_extract_zip(input_path, destination)
        yield from _pdfs_under(destination)
    else:
        raise ValueError(f"Input must be an existing PDF, ZIP, or directory: {input_path}")


def _document_sample(document: fitz.Document) -> str:
    """Sample first, middle, and final pages without flattening the full PDF."""
    if document.page_count == 0:
        return ""
    indices = sorted({0, 1, 2, document.page_count // 2, document.page_count - 1})
    samples = []
    for index in indices:
        if index < 0 or index >= document.page_count:
            continue
        try:
            samples.append(document.load_page(index).get_text()[:8000])
        except Exception:
            continue
    return "\n".join(samples)[:40000]


def process_pdf(
    path: Path,
    out_jsonl: TextIO,
    page_writer: csv.DictWriter,
    project_root: Path,
    *,
    ocr_backend: Optional[OCRBackend] = None,
    native_text_threshold: int = 80,
) -> ProcessResult:
    result = ProcessResult()
    document_id = sha256(path)[:16]
    document = fitz.open(path)
    try:
        document_type = classify_document(path.name, _document_sample(document))
        try:
            relative_name = path.relative_to(project_root).as_posix()
        except ValueError:
            relative_name = path.name
        candidate_number = 0
        for index in range(document.page_count):
            result.pages += 1
            try:
                page = document.load_page(index)
                native_text = normalize_text(page.get_text("text", sort=True))
                native_chars = len(native_text)
                active_text = native_text
                textpage = None
                method = "native_pdf_text"
                ocr_applied = False
                processing_error = ""
                if native_chars < native_text_threshold and ocr_backend is not None:
                    try:
                        textpage = ocr_backend.extract_textpage(page)
                        active_text = normalize_text(page.get_text("text", textpage=textpage, sort=True))
                        method = ocr_backend.method
                        ocr_applied = True
                    except Exception as error:
                        processing_error = f"OCR failed: {error}"
                extracted_chars = len(active_text)
                needs_ocr = extracted_chars < native_text_threshold
                page_type = classify_page(active_text, document_type)
                should_detect_sheet = document_type == "STRUCTURAL_OR_DRAWING_SET" or page_type == "STRUCTURAL"
                sheet = detect_sheet(page, textpage) if should_detect_sheet else None
                page_writer.writerow({
                    "document_id": document_id, "document_name": relative_name, "document_type": document_type,
                    "page": index + 1, "page_type": page_type, "sheet": sheet or "",
                    "page_width": round(float(page.rect.width), 3), "page_height": round(float(page.rect.height), 3),
                    "native_text_chars": native_chars, "extracted_text_chars": extracted_chars,
                    "needs_ocr": needs_ocr, "ocr_applied": ocr_applied, "text_extraction_method": method,
                    "processing_error": processing_error,
                })
                if needs_ocr:
                    continue
                emitted = set()
                page_blocks = list(blocks_with_text(page, textpage))
                for block_index, (bbox, block_text) in enumerate(page_blocks):
                    for concept, match in matching_concepts(block_text, page_type, document_type):
                        source_text = source_context(block_text, match)
                        duplicate_key = (tuple(round(value, 3) for value in bbox), concept, source_text)
                        if duplicate_key in emitted:
                            continue
                        emitted.add(duplicate_key)
                        values = extract_values(source_text, concept)
                        context_text = source_text
                        context_bbox = bbox
                        if not values:
                            context_text, context_bbox = expanded_block_context(
                                page_blocks,
                                block_index,
                                float(page.rect.width),
                                float(page.rect.height),
                                source_text,
                            )
                            values = extract_values(context_text, concept)
                        candidate_number += 1
                        candidate = Candidate(
                            candidate_id=f"{document_id}-p{index + 1:03d}-{candidate_number:05d}",
                            document_id=document_id, document_name=relative_name, document_type=document_type,
                            page_type=page_type, page_number=index + 1, sheet=sheet, evidence_type=concept,
                            source_text=source_text, bbox=bbox,
                            context_text=context_text, context_bbox=context_bbox,
                            match_text=normalize_text(match.group(0)),
                            extracted_values=values,
                            candidate_quality="VALUE_BEARING" if values else "MENTION_ONLY",
                            extraction_method=f"{method}+rules",
                        )
                        out_jsonl.write(json.dumps(asdict(candidate), ensure_ascii=False, sort_keys=True) + "\n")
                        result.candidates += 1
            except Exception as error:
                result.page_errors += 1
                page_writer.writerow({
                    "document_id": document_id, "document_name": relative_name, "document_type": document_type,
                    "page": index + 1, "page_type": "ERROR", "sheet": "", "page_width": "", "page_height": "",
                    "native_text_chars": 0, "extracted_text_chars": 0, "needs_ocr": True, "ocr_applied": False,
                    "text_extraction_method": "", "processing_error": str(error),
                })
                print(f"Warning: {relative_name} page {index + 1}: {error}", file=sys.stderr)
    finally:
        document.close()
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="PDF, ZIP, or directory containing PDFs")
    parser.add_argument("--output", type=Path, default=Path("tracec_output"))
    parser.add_argument("--ocr", action="store_true", help="OCR only pages with insufficient native text (requires Tesseract)")
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--ocr-dpi", type=int, default=300)
    parser.add_argument("--tessdata", type=Path, help="Directory containing Tesseract .traineddata files")
    parser.add_argument("--native-text-threshold", type=int, default=80)
    parser.add_argument("--strict", action="store_true", help="Stop at the first unreadable PDF instead of continuing")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.native_text_threshold < 0:
        raise SystemExit("--native-text-threshold must be non-negative")
    args.output.mkdir(parents=True, exist_ok=True)
    ocr_backend: Optional[OCRBackend] = None
    if args.ocr:
        try:
            ocr_backend = TesseractOCRBackend(
                language=args.ocr_language,
                dpi=args.ocr_dpi,
                tessdata=args.tessdata,
            )
        except RuntimeError as error:
            raise SystemExit(str(error)) from error
    work = Path(tempfile.mkdtemp(prefix="tracec_"))
    candidate_temp = args.output / ".evidence_candidates.jsonl.tmp"
    inventory_temp = args.output / ".page_inventory.csv.tmp"
    failed_documents = 0
    total = ProcessResult()
    try:
        pdfs = list(iter_pdfs(args.input, work))
        if not pdfs:
            raise SystemExit(f"No PDFs found under {args.input}")
        project_root = work / "unzipped" if args.input.is_file() and args.input.suffix.lower() == ".zip" else (args.input if args.input.is_dir() else args.input.parent)
        fields = [
            "document_id", "document_name", "document_type", "page", "page_type", "sheet",
            "page_width", "page_height", "native_text_chars", "extracted_text_chars",
            "needs_ocr", "ocr_applied", "text_extraction_method", "processing_error",
        ]
        with candidate_temp.open("w", encoding="utf-8", newline="\n") as out_jsonl, inventory_temp.open("w", newline="", encoding="utf-8") as page_file:
            writer = csv.DictWriter(page_file, fieldnames=fields)
            writer.writeheader()
            for pdf in pdfs:
                try:
                    result = process_pdf(pdf, out_jsonl, writer, project_root, ocr_backend=ocr_backend, native_text_threshold=args.native_text_threshold)
                    total.pages += result.pages
                    total.candidates += result.candidates
                    total.page_errors += result.page_errors
                except Exception as error:
                    failed_documents += 1
                    print(f"Warning: skipped unreadable PDF {pdf}: {error}", file=sys.stderr)
                    if args.strict:
                        raise
        os.replace(candidate_temp, args.output / "evidence_candidates.jsonl")
        os.replace(inventory_temp, args.output / "page_inventory.csv")
        print(f"Processed {len(pdfs) - failed_documents}/{len(pdfs)} PDFs, {total.pages} pages, {total.candidates} candidates")
        print(f"Page errors: {total.page_errors}; skipped PDFs: {failed_documents}")
        print(args.output / "page_inventory.csv")
        print(args.output / "evidence_candidates.jsonl")
        return 0 if not (args.strict and (failed_documents or total.page_errors)) else 1
    finally:
        candidate_temp.unlink(missing_ok=True)
        inventory_temp.unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
