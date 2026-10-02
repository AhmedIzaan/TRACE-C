#!/usr/bin/env python3
"""Build the reproducible TRACE-C OCR-quality benchmark from confirmed report pairs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz


ALLOWED_DOCUMENT_TYPES = {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET"}
ALLOWED_ROLES = {"OCR_REQUIRED", "NATIVE_TEXT_CONTROL"}

SYNTHETIC_CASES = (
    {
        "case_id": "synthetic-bearing-pressure",
        "text": "Allowable bearing pressure = 3,000 psf",
        "category": "bearing_pressure",
        "expected_numbers": ["3,000"],
        "expected_units": ["psf"],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-reinforcement-spacing",
        "text": "#5 @ 12\" O.C.",
        "category": "reinforcement",
        "expected_numbers": ["5", "12"],
        "expected_units": ["inches", "O.C."],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-concrete-strength",
        "text": "f'c = 4,000 psi",
        "category": "concrete_strength",
        "expected_numbers": ["4,000"],
        "expected_units": ["psi"],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-elevation",
        "text": "T.O.F. = 102'-6\"",
        "category": "elevation",
        "expected_numbers": ["102", "6"],
        "expected_units": ["feet", "inches"],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-compaction",
        "text": "Structural fill: 95% relative compaction",
        "category": "compaction",
        "expected_numbers": ["95"],
        "expected_units": ["%"],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-site-class",
        "text": "Seismic Site Class D",
        "category": "site_class",
        "expected_numbers": [],
        "expected_units": [],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-sds",
        "text": "SDS = 1.12g",
        "category": "seismic_parameter",
        "expected_numbers": ["1.12"],
        "expected_units": ["g"],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-footing-width",
        "text": "MINIMUM FOOTING WIDTH = 24 INCHES",
        "category": "footing_width",
        "expected_numbers": ["24"],
        "expected_units": ["inches"],
        "split": "DEVELOPMENT",
    },
    {
        "case_id": "synthetic-groundwater",
        "text": "Groundwater encountered at 18 feet below grade",
        "category": "groundwater",
        "expected_numbers": ["18"],
        "expected_units": ["feet"],
        "split": "HOLDOUT",
    },
    {
        "case_id": "synthetic-lateral-pressure",
        "text": "Active equivalent fluid pressure = 45 pcf",
        "category": "lateral_earth_pressure",
        "expected_numbers": ["45"],
        "expected_units": ["pcf"],
        "split": "HOLDOUT",
    },
)


@dataclass(frozen=True)
class BenchmarkPage:
    benchmark_page_id: str
    project_id: str
    source_pdf: str
    project_relative_path: str
    document_id: str
    document_sha256: str
    document_type: str
    page_number: int
    sheet: Optional[str]
    page_width_points: float
    page_height_points: float
    page_rotation_degrees: int
    native_text_chars: int
    selection_reasons: tuple[str, ...]
    benchmark_role: str
    reference_kind: str
    content_tags: tuple[str, ...]
    split: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["selection_reasons"] = list(self.selection_reasons)
        payload["content_tags"] = list(self.content_tags)
        return payload


def _portable_path(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _page_id(project_id: str, document_id: str, page_number: int) -> str:
    value = f"{project_id}:{document_id}:{page_number}"
    return "ocr-page-" + hashlib.sha256(value.encode()).hexdigest()[:20]


def _as_bool(value: str) -> bool:
    return value.strip().casefold() == "true"


def _resolve_source(path_value: str, workspace: Path) -> Path:
    path = Path(path_value)
    if not path.is_absolute():
        path = workspace / path
    return path.resolve()


def collect_benchmark_pages(
    pipeline_output: Path,
    *,
    workspace: Path,
    split: str = "DEVELOPMENT",
    control_pages_per_document: int = 1,
) -> list[BenchmarkPage]:
    if split not in {"DEVELOPMENT", "HOLDOUT"}:
        raise ValueError(f"Unsupported benchmark split: {split}")
    pipeline_output = pipeline_output.resolve()
    with (pipeline_output / "pipeline_summary.json").open(encoding="utf-8") as source:
        summary = json.load(source)
    project_id = summary["project_id"]

    pair_path = pipeline_output / "separated_documents/document_pair_manifest.json"
    if not pair_path.is_file():
        raise ValueError(
            f"Pipeline output has no confirmed document pair manifest: {pair_path}"
        )
    with pair_path.open(encoding="utf-8") as source:
        pair = json.load(source)
    if pair.get("project_id") != project_id:
        raise ValueError("Pipeline summary and pair manifest project IDs disagree")

    pair_documents = {
        item["document_id"]: item
        for item in (pair["geotechnical"], pair["structural"])
    }
    if len(pair_documents) != 2:
        raise ValueError("Benchmark input must contain exactly two distinct pair documents")

    with (pipeline_output / "page_inventory.csv").open(
        encoding="utf-8-sig", newline=""
    ) as source:
        pages = list(csv.DictReader(source))
    pages_by_document: dict[str, list[dict[str, str]]] = {}
    for page in pages:
        if page["document_id"] in pair_documents:
            pages_by_document.setdefault(page["document_id"], []).append(page)

    missing_documents = set(pair_documents) - set(pages_by_document)
    if missing_documents:
        raise ValueError(
            f"Confirmed pair documents are absent from page inventory: {sorted(missing_documents)}"
        )

    entries: list[BenchmarkPage] = []
    for document_id, document_pages in sorted(pages_by_document.items()):
        item = pair_documents[document_id]
        document_type = item["document_type"]
        if document_type not in ALLOWED_DOCUMENT_TYPES:
            raise ValueError(f"Unsupported pair document type: {document_type}")
        source_path = _resolve_source(item["source_path"], workspace)
        if not source_path.is_file():
            raise FileNotFoundError(f"Benchmark source PDF is missing: {source_path}")
        with fitz.open(source_path) as source_document:
            page_rotations = {
                page_index + 1: int(source_document.load_page(page_index).rotation)
                for page_index in range(source_document.page_count)
            }
        role_tag = (
            "geotechnical_report"
            if document_type == "GEOTECHNICAL"
            else "structural_report"
        )

        def make_entry(
            page: dict[str, str],
            *,
            reason: str,
            role: str,
            reference_kind: str,
        ) -> BenchmarkPage:
            page_number = int(page["page"])
            tags = {role_tag, role.casefold(), page.get("page_type", "").casefold()}
            if page.get("sheet"):
                tags.add("sheet_identified")
            tags.discard("")
            return BenchmarkPage(
                benchmark_page_id=_page_id(project_id, document_id, page_number),
                project_id=project_id,
                source_pdf=_portable_path(source_path, workspace),
                project_relative_path=item["source_path"],
                document_id=document_id,
                document_sha256=item["document_sha256"],
                document_type=document_type,
                page_number=page_number,
                sheet=page.get("sheet") or None,
                page_width_points=float(page["page_width"]),
                page_height_points=float(page["page_height"]),
                page_rotation_degrees=page_rotations[page_number],
                native_text_chars=int(page["native_text_chars"]),
                selection_reasons=(reason,),
                benchmark_role=role,
                reference_kind=reference_kind,
                content_tags=tuple(sorted(tags)),
                split=split,
            )

        for page in document_pages:
            if _as_bool(page["needs_ocr"]):
                entries.append(
                    make_entry(
                        page,
                        reason="PIPELINE_NEEDS_OCR",
                        role="OCR_REQUIRED",
                        reference_kind="UNSCORED_CHALLENGE",
                    )
                )
        controls = sorted(
            (page for page in document_pages if not _as_bool(page["needs_ocr"])),
            key=lambda row: (-int(row["native_text_chars"]), int(row["page"])),
        )[:control_pages_per_document]
        for page in controls:
            entries.append(
                make_entry(
                    page,
                    reason="HIGH_NATIVE_TEXT_CONTROL",
                    role="NATIVE_TEXT_CONTROL",
                    reference_kind="AUTO_NATIVE_TEXT",
                )
            )

    return sorted(
        entries,
        key=lambda item: (
            item.project_id,
            item.document_type,
            item.project_relative_path.casefold(),
            item.page_number,
        ),
    )


def assign_project_splits(
    entries: list[BenchmarkPage],
    *,
    holdout_projects: Optional[set[str]] = None,
) -> list[BenchmarkPage]:
    projects = sorted({entry.project_id for entry in entries})
    if len(projects) < 2:
        raise ValueError(
            "Module 2 requires at least two projects so one complete project can be held out"
        )
    if holdout_projects is None:
        holdout_projects = {projects[-1]}
    unknown = holdout_projects - set(projects)
    if unknown:
        raise ValueError(f"Unknown holdout project IDs: {sorted(unknown)}")
    if not holdout_projects or holdout_projects == set(projects):
        raise ValueError("Holdout selection must leave at least one development project")
    return [
        replace(
            entry,
            split=(
                "HOLDOUT"
                if entry.project_id in holdout_projects
                else "DEVELOPMENT"
            ),
        )
        for entry in entries
    ]


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            target.write(content)
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _reference_records(
    entries: list[BenchmarkPage],
    *,
    workspace: Path,
) -> list[dict[str, Any]]:
    records = []
    documents: dict[Path, fitz.Document] = {}
    try:
        for entry in entries:
            if entry.reference_kind == "UNSCORED_CHALLENGE":
                records.append(
                    {
                        "benchmark_page_id": entry.benchmark_page_id,
                        "reference_status": "UNSCORED_CHALLENGE",
                        "reference_source": None,
                        "annotations": [],
                    }
                )
                continue
            source_path = _resolve_source(entry.source_pdf, workspace)
            document = documents.setdefault(source_path, fitz.open(source_path))
            page = document.load_page(entry.page_number - 1)
            annotations = []
            for block_index, block in enumerate(page.get_text("blocks", sort=True)):
                x0, y0, x1, y1, text, *_ = block
                rotated_rect = fitz.Rect(x0, y0, x1, y1) * page.rotation_matrix
                x0, y0, x1, y1 = rotated_rect
                normalized = " ".join(text.split())
                if not normalized:
                    continue
                seed = (
                    f"{entry.benchmark_page_id}:{block_index}:{normalized}:"
                    f"{x0:.3f}:{y0:.3f}:{x1:.3f}:{y1:.3f}"
                )
                annotations.append(
                    {
                        "annotation_id": (
                            "native-"
                            + hashlib.sha256(seed.encode()).hexdigest()[:20]
                        ),
                        "text": normalized,
                        "polygon_pdf": [
                            [x0, y0],
                            [x1, y0],
                            [x1, y1],
                            [x0, y1],
                        ],
                        "source": "NATIVE_PDF_TEXT",
                    }
                )
            if not annotations:
                raise ValueError(
                    "Native-text control produced no reference annotations: "
                    f"{entry.benchmark_page_id}"
                )
            records.append(
                {
                    "benchmark_page_id": entry.benchmark_page_id,
                    "reference_status": "AUTO_VERIFIED_NATIVE",
                    "reference_source": "PYMUPDF_NATIVE_TEXT",
                    "annotations": annotations,
                }
            )
    finally:
        for document in documents.values():
            document.close()
    return records


def write_benchmark(
    entries: list[BenchmarkPage],
    output_dir: Path,
    *,
    workspace: Optional[Path] = None,
    overwrite: bool = False,
) -> None:
    workspace = (workspace or Path.cwd()).resolve()
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(f"Benchmark output is not empty; use --overwrite: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    if overwrite:
        legacy_truth = output_dir / "ground_truth_template.jsonl"
        if legacy_truth.is_file():
            legacy_records = [
                json.loads(line)
                for line in legacy_truth.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if any(record.get("annotations") for record in legacy_records):
                raise ValueError(
                    "Legacy ground truth contains annotations; migrate it before rebuilding"
                )
            legacy_truth.unlink()
        (output_dir / "native_text_suggestions.jsonl").unlink(missing_ok=True)
    payloads = [entry.to_dict() for entry in entries]
    _atomic_write(
        output_dir / "benchmark_manifest.jsonl",
        "".join(
            json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n"
            for item in payloads
        ),
    )
    fields = (
        list(payloads[0])
        if payloads
        else list(BenchmarkPage.__dataclass_fields__)
    )
    csv_temp = output_dir / ".benchmark_manifest.csv.tmp"
    with csv_temp.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(
            target,
            fieldnames=fields,
            lineterminator="\n",
        )
        writer.writeheader()
        for payload in payloads:
            writer.writerow(
                {
                    **payload,
                    "selection_reasons": json.dumps(
                        payload["selection_reasons"]
                    ),
                    "content_tags": json.dumps(payload["content_tags"]),
                }
            )
    os.replace(csv_temp, output_dir / "benchmark_manifest.csv")

    references = _reference_records(entries, workspace=workspace)
    _atomic_write(
        output_dir / "ocr_reference.jsonl",
        "".join(
            json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n"
            for item in references
        ),
    )
    _atomic_write(
        output_dir / "synthetic_cases.jsonl",
        "".join(
            json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n"
            for item in SYNTHETIC_CASES
        ),
    )

    counts: dict[str, dict[str, int]] = {
        "role": {},
        "split": {},
        "project": {},
        "document_type": {},
    }
    for entry in entries:
        for group, value in (
            ("role", entry.benchmark_role),
            ("split", entry.split),
            ("project", entry.project_id),
            ("document_type", entry.document_type),
        ):
            counts[group][value] = counts[group].get(value, 0) + 1
    _atomic_write(
        output_dir / "benchmark_summary.json",
        json.dumps(
            {
                "schema_version": 2,
                "pages": len(entries),
                "synthetic_cases": len(SYNTHETIC_CASES),
                "counts": counts,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pipeline-output",
        type=Path,
        action="append",
        required=True,
    )
    parser.add_argument("--output", type=Path, default=Path("benchmarks/ocr"))
    parser.add_argument("--control-pages-per-document", type=int, default=1)
    parser.add_argument(
        "--holdout-project",
        action="append",
        help="Project ID assigned wholly to holdout; defaults deterministically",
    )
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.control_pages_per_document <= 0:
        raise SystemExit("--control-pages-per-document must be positive")
    workspace = Path.cwd()
    entries = []
    for pipeline_output in args.pipeline_output:
        entries.extend(
            collect_benchmark_pages(
                pipeline_output,
                workspace=workspace,
                control_pages_per_document=args.control_pages_per_document,
            )
        )
    unique = {entry.benchmark_page_id: entry for entry in entries}
    if len(unique) != len(entries):
        raise SystemExit(
            "A benchmark source page appeared more than once across pipeline outputs"
        )
    entries = assign_project_splits(
        list(unique.values()),
        holdout_projects=(
            set(args.holdout_project) if args.holdout_project else None
        ),
    )
    entries.sort(
        key=lambda item: (
            item.project_id,
            item.project_relative_path.casefold(),
            item.page_number,
        )
    )
    write_benchmark(
        entries,
        args.output,
        workspace=workspace,
        overwrite=args.overwrite,
    )
    print(f"Built OCR benchmark manifest with {len(entries)} pages")
    print(args.output / "benchmark_manifest.jsonl")
    print(args.output / "ocr_reference.jsonl")
    print(args.output / "synthetic_cases.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
