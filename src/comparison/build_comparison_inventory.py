#!/usr/bin/env python3
"""Build a cross-document evidence comparison-readiness inventory.

This stage consumes baseline candidates and page inventory metadata. It does not
compare engineering values, decide compliance, or promote candidates to evidence.
It identifies where geotechnical and drawing candidates exist for the same
engineering question and whether compatible value hints exist on both sides.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional


GEOTECHNICAL = "GEOTECHNICAL"
DRAWING = "STRUCTURAL_OR_DRAWING_SET"


@dataclass(frozen=True)
class SideSelector:
    evidence_types: tuple[str, ...]
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class ComparisonSpec:
    comparison_type: str
    label: str
    question: str
    comparison_mode: str
    geotechnical: SideSelector
    drawing: SideSelector
    compatible_units: tuple[Optional[str], ...]
    caution: str


COMPARISON_SPECS = (
    ComparisonSpec(
        comparison_type="foundation_bearing_pressure",
        label="Foundation bearing pressure",
        question="Does the foundation design use a bearing pressure supported by the geotechnical recommendation?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("allowable_bearing_pressure",)),
        drawing=SideSelector(("foundation_note", "footing"), (r"\bbearing\b", r"\bpsf\b", r"\bksf\b")),
        compatible_units=("psf", "ksf"),
        caution="Net/gross pressure, allowable increases, load duration, and governing report version must be resolved first.",
    ),
    ComparisonSpec(
        comparison_type="minimum_footing_width",
        label="Minimum footing width",
        question="Are footing widths shown in the drawings at least the geotechnical minimum?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("footing_width",)),
        drawing=SideSelector(("footing", "foundation_note"), (r"\bwidth\b", r"\bwide\b", r"\bfooting\b.*\b[xX]\b")),
        compatible_units=("feet", "inches", "ft-in"),
        caution="A structural footing may have two plan dimensions; the governing minimum and footing type must be identified.",
    ),
    ComparisonSpec(
        comparison_type="minimum_footing_embedment",
        label="Minimum footing embedment",
        question="Does the drawing embedment/depth satisfy the geotechnical minimum?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("footing_embedment",)),
        drawing=SideSelector(("footing", "foundation_note"), (r"\bembed", r"\bbelow\b", r"\bdepth\b")),
        compatible_units=("feet", "inches", "ft-in"),
        caution="Drawing elevations require a known grade/datum before they can be converted to embedment.",
    ),
    ComparisonSpec(
        comparison_type="compaction_requirement",
        label="Soil compaction requirement",
        question="Do drawing earthwork notes use the relative compaction required by the geotechnical documents?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("compaction",)),
        drawing=SideSelector(("compaction",)),
        compatible_units=("%",),
        caution="Different requirements may apply to structural fill, pavement, landscaping, and test acceptance.",
    ),
    ComparisonSpec(
        comparison_type="seismic_site_class",
        label="Seismic site class",
        question="Does the structural design basis use the site class reported by the geotechnical engineer?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("site_class",)),
        drawing=SideSelector(("design_load", "foundation_note"), (r"site\s+class",)),
        compatible_units=(None,),
        caution="Seismic Design Category is not the same field as Site Class.",
    ),
    ComparisonSpec(
        comparison_type="seismic_parameters",
        label="Seismic design parameters",
        question="Are seismic parameters in structural notes consistent with the geotechnical seismic recommendations?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("seismic_parameter",)),
        drawing=SideSelector(
            ("design_load", "foundation_note"),
            (r"\bSDS\b", r"\bSD1\b", r"\bSs\b", r"\bS1\b", r"seismic\s+design"),
        ),
        compatible_units=("g", None),
        caution="Each named parameter must be matched individually; values from different code editions are not interchangeable.",
    ),
    ComparisonSpec(
        comparison_type="groundwater_coordination",
        label="Groundwater coordination",
        question="Do foundation/excavation notes account for groundwater conditions reported geotechnically?",
        comparison_mode="COORDINATION",
        geotechnical=SideSelector(("groundwater",)),
        drawing=SideSelector(("groundwater", "foundation_note"), (r"ground\s*water", r"dewater")),
        compatible_units=("feet", "inches", "ft-in"),
        caution="Groundwater depth and structural elevation need a common datum; construction dewatering notes are not depth evidence.",
    ),
    ComparisonSpec(
        comparison_type="settlement_allowance",
        label="Settlement allowance",
        question="Are settlement limits or assumptions coordinated between the geotechnical report and foundation design notes?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("settlement",)),
        drawing=SideSelector(("foundation_note", "footing"), (r"settlement", r"differential")),
        compatible_units=("feet", "inches", "ft-in"),
        caution="Total and differential settlement are separate quantities and must not be merged.",
    ),
    ComparisonSpec(
        comparison_type="expansive_soil_coordination",
        label="Expansion-index coordination",
        question="Do slab/foundation notes respond to the geotechnical expansion classification?",
        comparison_mode="COORDINATION",
        geotechnical=SideSelector(("expansion_index",)),
        drawing=SideSelector(("foundation_note", "slab"), (r"expansion\s+index", r"expansive\s+soil")),
        compatible_units=(None,),
        caution="An Expansion Index value must be distinguished from descriptive expansive-soil language.",
    ),
    ComparisonSpec(
        comparison_type="lateral_earth_pressure",
        label="Lateral earth pressure",
        question="Do retaining-wall design notes use the geotechnical lateral earth-pressure parameters?",
        comparison_mode="DIRECT_VALUE",
        geotechnical=SideSelector(("lateral_earth_pressure",)),
        drawing=SideSelector(("foundation_note",), (r"lateral\s+(?:earth|soil)", r"retaining\s+wall", r"equivalent\s+fluid")),
        compatible_units=("pcf", "psf"),
        caution="At-rest, active, passive, restrained, and surcharge cases must be matched separately.",
    ),
    ComparisonSpec(
        comparison_type="foundation_system_coordination",
        label="Foundation system coordination",
        question="Is the foundation system shown in the drawings consistent with the geotechnical foundation recommendations?",
        comparison_mode="QUALITATIVE",
        geotechnical=SideSelector(
            ("foundation_note", "allowable_bearing_pressure", "footing_width", "footing_embedment"),
            (r"foundation", r"footing", r"shallow", r"pier"),
        ),
        drawing=SideSelector(("foundation_plan", "foundation_note", "footing")),
        compatible_units=(),
        caution="Foundation type, location, soil bearing stratum, and report/addendum version require semantic normalization.",
    ),
    ComparisonSpec(
        comparison_type="slab_subgrade_coordination",
        label="Slab and subgrade coordination",
        question="Do slab and subgrade notes reflect geotechnical earthwork and compaction recommendations?",
        comparison_mode="COORDINATION",
        geotechnical=SideSelector(("slab", "compaction", "earthwork_fill")),
        drawing=SideSelector(("slab", "compaction", "foundation_note"), (r"slab", r"subgrade", r"compaction", r"fill")),
        compatible_units=("%", "feet", "inches", "ft-in"),
        caution="Moisture conditioning, fill depth, compaction, and slab thickness are different fields and require separate extraction.",
    ),
)


def load_inputs(page_inventory: Path, candidate_file: Path) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    with page_inventory.open(encoding="utf-8-sig", newline="") as source:
        pages = list(csv.DictReader(source))
    candidates = []
    with candidate_file.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                candidates.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON on {candidate_file}:{line_number}: {error}") from error
    return pages, candidates


def _searchable_text(candidate: dict[str, Any]) -> str:
    return " ".join(
        str(candidate.get(field) or "")
        for field in ("match_text", "source_text", "context_text")
    )


def _matches_selector(candidate: dict[str, Any], selector: SideSelector) -> bool:
    if candidate.get("evidence_type") not in selector.evidence_types:
        return False
    if not selector.keywords:
        return True
    text = _searchable_text(candidate)
    return any(re.search(pattern, text, re.I) for pattern in selector.keywords)


def _candidate_values(candidate: dict[str, Any], units: tuple[Optional[str], ...]) -> list[dict[str, Any]]:
    if candidate.get("ocr_review_action") in {"REVIEW", "ABSTAIN"}:
        return []
    if not units:
        return []
    source = str(candidate.get("source_text") or "").replace(",", "").casefold()
    grounded = []
    for value in candidate.get("extracted_values", []):
        if value.get("unit") not in units:
            continue
        rendered = str(value.get("value") or "").replace(",", "").casefold()
        if rendered and rendered in source:
            grounded.append(value)
    return grounded


def _candidate_summary(candidate: dict[str, Any], units: tuple[Optional[str], ...]) -> dict[str, Any]:
    summary = {
        "candidate_id": candidate.get("candidate_id"),
        "document_name": candidate.get("document_name"),
        "page_number": candidate.get("page_number"),
        "sheet": candidate.get("sheet"),
        "evidence_type": candidate.get("evidence_type"),
        "candidate_quality": candidate.get("candidate_quality"),
        "compatible_values": _candidate_values(candidate, units),
        "all_extracted_values": [] if candidate.get("ocr_review_action") in {"REVIEW", "ABSTAIN"} else candidate.get("extracted_values", []),
        "source_text": candidate.get("source_text"),
        "bbox": candidate.get("bbox"),
        "context_bbox": candidate.get("context_bbox", candidate.get("bbox")),
        "extraction_method": candidate.get("extraction_method"),
    }
    for key in ("source_token_ids", "source_polygons_pdf", "document_sha256", "source_path",
                "coordinate_frame", "ocr_review_action", "requires_semantic_validation"):
        if key in candidate:
            summary[key] = candidate[key]
    return summary


def _status(
    spec: ComparisonSpec,
    geo_candidates: list[dict[str, Any]],
    drawing_candidates: list[dict[str, Any]],
) -> tuple[str, bool]:
    if geo_candidates and drawing_candidates:
        if spec.comparison_mode == "DIRECT_VALUE":
            geo_values = any(_candidate_values(candidate, spec.compatible_units) for candidate in geo_candidates)
            drawing_values = any(_candidate_values(candidate, spec.compatible_units) for candidate in drawing_candidates)
            if geo_values and drawing_values:
                return "VALUE_CANDIDATES_ON_BOTH_SIDES", True
        return "TEXT_CANDIDATES_ON_BOTH_SIDES", True
    if geo_candidates:
        return "GEOTECHNICAL_ONLY", False
    if drawing_candidates:
        return "DRAWING_ONLY", False
    return "NOT_FOUND", False


def build_inventory(
    pages: list[dict[str, str]],
    candidates: list[dict[str, Any]],
    *,
    max_candidates_per_side: int = 20,
) -> list[dict[str, Any]]:
    page_index = {(row["document_id"], int(row["page"])): row for row in pages}
    incomplete_pages = [
        {'document_id': row['document_id'], 'page': int(row['page'])}
        for row in pages if str(row.get('needs_ocr', '')).lower() in {'true', '1'}
        or row.get('processing_error')
    ]
    routed: dict[str, list[dict[str, Any]]] = {GEOTECHNICAL: [], DRAWING: []}
    for candidate in candidates:
        key = (candidate.get("document_id"), candidate.get("page_number"))
        page = page_index.get(key)
        if page is None:
            continue
        document_type = page.get("document_type")
        if document_type in routed:
            routed[document_type].append(candidate)

    records = []
    for spec in COMPARISON_SPECS:
        geo = sorted(
            (candidate for candidate in routed[GEOTECHNICAL] if _matches_selector(candidate, spec.geotechnical)),
            key=lambda item: (item.get("document_name", ""), item.get("page_number", 0), item.get("candidate_id", "")),
        )
        drawing = sorted(
            (candidate for candidate in routed[DRAWING] if _matches_selector(candidate, spec.drawing)),
            key=lambda item: (item.get("document_name", ""), item.get("page_number", 0), item.get("candidate_id", "")),
        )
        status, comparison_possible = _status(spec, geo, drawing)
        identifier_source = f"comparison:{spec.comparison_type}"
        records.append({
            "comparison_id": hashlib.sha256(identifier_source.encode("utf-8")).hexdigest()[:16],
            "comparison_type": spec.comparison_type,
            "label": spec.label,
            "question": spec.question,
            "comparison_mode": spec.comparison_mode,
            "status": status,
            "comparison_possible": comparison_possible,
            "requires_semantic_validation": comparison_possible,
            "coverage_status": 'UNRESOLVED' if incomplete_pages else 'NO_RECORDED_PAGE_GAPS_NOT_RECALL_VALIDATED',
            "incomplete_pages": incomplete_pages,
            "absence_verified": False,
            "compatible_units": list(spec.compatible_units),
            "geotechnical_candidate_count": len(geo),
            "drawing_candidate_count": len(drawing),
            "geotechnical_value_candidate_count": sum(bool(_candidate_values(item, spec.compatible_units)) for item in geo),
            "drawing_value_candidate_count": sum(bool(_candidate_values(item, spec.compatible_units)) for item in drawing),
            "geotechnical_candidates_truncated": len(geo) > max_candidates_per_side,
            "drawing_candidates_truncated": len(drawing) > max_candidates_per_side,
            "geotechnical_candidates": [_candidate_summary(item, spec.compatible_units) for item in geo[:max_candidates_per_side]],
            "drawing_candidates": [_candidate_summary(item, spec.compatible_units) for item in drawing[:max_candidates_per_side]],
            "caution": spec.caution,
        })
    return records


def _candidate_references(candidates: Iterable[dict[str, Any]]) -> str:
    return "; ".join(
        f"{candidate.get('document_name')}|p{candidate.get('page_number')}"
        + (f"|{candidate.get('sheet')}" if candidate.get("sheet") else "")
        + f"|{candidate.get('candidate_id')}"
        for candidate in candidates
    )


def write_outputs(records: list[dict[str, Any]], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = output_dir / "comparison_inventory.jsonl"
    csv_path = output_dir / "comparison_inventory.csv"
    with jsonl_path.open("w", encoding="utf-8", newline="\n") as target:
        for record in records:
            target.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    fields = [
        "comparison_id", "comparison_type", "label", "comparison_mode", "status",
        "comparison_possible", "requires_semantic_validation", "compatible_units",
        "coverage_status", "absence_verified",
        "geotechnical_candidate_count", "drawing_candidate_count",
        "geotechnical_value_candidate_count", "drawing_value_candidate_count",
        "geotechnical_references", "drawing_references", "question", "caution",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        for record in records:
            writer.writerow({
                **{field: record[field] for field in fields if field in record},
                "compatible_units": json.dumps(record["compatible_units"]),
                "geotechnical_references": _candidate_references(record["geotechnical_candidates"]),
                "drawing_references": _candidate_references(record["drawing_candidates"]),
            })
    return jsonl_path, csv_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page-inventory", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-candidates-per-side", type=int, default=20)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.max_candidates_per_side <= 0:
        raise SystemExit("--max-candidates-per-side must be positive")
    pages, candidates = load_inputs(args.page_inventory, args.candidates)
    records = build_inventory(pages, candidates, max_candidates_per_side=args.max_candidates_per_side)
    jsonl_path, csv_path = write_outputs(records, args.output)
    status_counts: dict[str, int] = {}
    for record in records:
        status_counts[record["status"]] = status_counts.get(record["status"], 0) + 1
    print(f"Built {len(records)} comparison topics: {json.dumps(status_counts, sort_keys=True)}")
    print(jsonl_path)
    print(csv_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
