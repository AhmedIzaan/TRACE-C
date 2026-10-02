#!/usr/bin/env python3
"""Build a no-copy OCR benchmark manifest from completed TRACE-C pipeline runs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz

from ..extraction.baseline_candidate_extractor import sha256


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
    native_text_chars: int
    selection_reasons: tuple[str, ...]
    benchmark_role: str
    split: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["selection_reasons"] = list(self.selection_reasons)
        return payload


def _project_id(project_dir: Path) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", project_dir.name.strip().casefold()).strip("_")
    if not normalized:
        raise ValueError(f"Cannot derive project ID from {project_dir}")
    return normalized


def _portable_path(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _split_for_document(project_id: str, document_id: str) -> str:
    bucket = int(hashlib.sha256(f"{project_id}:{document_id}".encode()).hexdigest()[:8], 16) % 5
    return "HOLDOUT" if bucket == 0 else "DEVELOPMENT"


def _page_id(project_id: str, document_id: str, page_number: int) -> str:
    value = f"{project_id}:{document_id}:{page_number}"
    return "ocr-page-" + hashlib.sha256(value.encode()).hexdigest()[:20]


def _as_bool(value: str) -> bool:
    return value.strip().casefold() == "true"


def collect_benchmark_pages(
    pipeline_output: Path,
    *,
    workspace: Path,
    control_pages_per_document: int = 1,
    include_review_documents: bool = True,
) -> list[BenchmarkPage]:
    pipeline_output = pipeline_output.resolve()
    with (pipeline_output / "pipeline_summary.json").open(encoding="utf-8") as source:
        summary = json.load(source)
    project_dir = Path(summary["project_directory"]).resolve()
    project_id = _project_id(project_dir)

    with (pipeline_output / "separated_documents/document_manifest.csv").open(
        encoding="utf-8-sig", newline=""
    ) as source:
        documents = list(csv.DictReader(source))
    selected = {
        row["document_id"]: row
        for row in documents
        if row["separation_category"] in {"GEOTECHNICAL", "STRUCTURAL_OR_DRAWING_SET"}
    }

    with (pipeline_output / "page_inventory.csv").open(
        encoding="utf-8-sig", newline=""
    ) as source:
        pages = list(csv.DictReader(source))
    pages_by_document: dict[str, list[dict[str, str]]] = {}
    for page in pages:
        if page["document_id"] in selected:
            pages_by_document.setdefault(page["document_id"], []).append(page)

    entries: dict[tuple[str, str, int], BenchmarkPage] = {}
    hash_cache: dict[Path, str] = {}

    def add_page(
        document_row: dict[str, str],
        page_number: int,
        *,
        sheet: Optional[str],
        width: float,
        height: float,
        native_chars: int,
        reason: str,
        role: str,
    ) -> None:
        relative_path = document_row["relative_path"]
        source_pdf = project_dir / relative_path
        if not source_pdf.is_file():
            raise FileNotFoundError(f"Benchmark source PDF is missing: {source_pdf}")
        content_hash = hash_cache.setdefault(source_pdf, sha256(source_pdf))
        document_id = document_row["document_id"]
        key = (project_id, document_id, page_number)
        if key in entries:
            previous = entries[key]
            reasons = tuple(sorted(set(previous.selection_reasons) | {reason}))
            entries[key] = BenchmarkPage(
                **{**previous.to_dict(), "selection_reasons": reasons}
            )
            return
        entries[key] = BenchmarkPage(
            benchmark_page_id=_page_id(project_id, document_id, page_number),
            project_id=project_id,
            source_pdf=_portable_path(source_pdf, workspace),
            project_relative_path=relative_path,
            document_id=document_id,
            document_sha256=content_hash,
            document_type=document_row["document_type"],
            page_number=page_number,
            sheet=sheet or None,
            page_width_points=width,
            page_height_points=height,
            native_text_chars=native_chars,
            selection_reasons=(reason,),
            benchmark_role=role,
            split=_split_for_document(project_id, document_id),
        )

    for document_id, document_pages in pages_by_document.items():
        document_row = selected[document_id]
        for page in document_pages:
            if _as_bool(page["needs_ocr"]):
                add_page(
                    document_row,
                    int(page["page"]),
                    sheet=page.get("sheet"),
                    width=float(page["page_width"]),
                    height=float(page["page_height"]),
                    native_chars=int(page["native_text_chars"]),
                    reason="PIPELINE_NEEDS_OCR",
                    role="OCR_REQUIRED",
                )
        controls = sorted(
            (page for page in document_pages if not _as_bool(page["needs_ocr"])),
            key=lambda row: (-int(row["native_text_chars"]), int(row["page"])),
        )[:control_pages_per_document]
        for page in controls:
            add_page(
                document_row,
                int(page["page"]),
                sheet=page.get("sheet"),
                width=float(page["page_width"]),
                height=float(page["page_height"]),
                native_chars=int(page["native_text_chars"]),
                reason="HIGH_NATIVE_TEXT_CONTROL",
                role="NATIVE_TEXT_CONTROL",
            )

    if include_review_documents:
        for document_row in documents:
            if document_row["separation_category"] != "REVIEW_REQUIRED":
                continue
            source_pdf = project_dir / document_row["relative_path"]
            document = fitz.open(source_pdf)
            try:
                for page_index in range(document.page_count):
                    page = document.load_page(page_index)
                    native_text = page.get_text("text", sort=True)
                    add_page(
                        document_row,
                        page_index + 1,
                        sheet=None,
                        width=float(page.rect.width),
                        height=float(page.rect.height),
                        native_chars=len(native_text.strip()),
                        reason="DOCUMENT_REVIEW_REQUIRED",
                        role="POST_OCR_CLASSIFICATION",
                    )
            finally:
                document.close()

    return sorted(
        entries.values(),
        key=lambda item: (item.project_id, item.project_relative_path.casefold(), item.page_number),
    )


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            target.write(content)
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _ground_truth_records(
    entries: list[BenchmarkPage],
    existing_path: Path,
) -> list[dict[str, Any]]:
    """Merge benchmark changes without ever discarding reviewer annotations."""
    existing: dict[str, dict[str, Any]] = {}
    if existing_path.is_file():
        with existing_path.open(encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    existing[record["benchmark_page_id"]] = record
                except (json.JSONDecodeError, KeyError) as error:
                    raise ValueError(
                        f"Invalid ground truth record at {existing_path}:{line_number}"
                    ) from error
    records = []
    current_ids = set()
    for entry in entries:
        current_ids.add(entry.benchmark_page_id)
        record = existing.get(entry.benchmark_page_id, {
            "benchmark_page_id": entry.benchmark_page_id,
            "review_status": "UNLABELED",
            "annotations": [],
        })
        record.pop("orphaned_from_manifest", None)
        records.append(record)
    for benchmark_page_id in sorted(set(existing) - current_ids):
        record = dict(existing[benchmark_page_id])
        record["orphaned_from_manifest"] = True
        records.append(record)
    return records


def write_benchmark(entries: list[BenchmarkPage], output_dir: Path, *, overwrite: bool = False) -> None:
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(f"Benchmark output is not empty; use --overwrite: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    payloads = [entry.to_dict() for entry in entries]
    _atomic_write(
        output_dir / "benchmark_manifest.jsonl",
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in payloads),
    )
    fields = list(payloads[0]) if payloads else list(BenchmarkPage.__dataclass_fields__)
    csv_temp = output_dir / ".benchmark_manifest.csv.tmp"
    with csv_temp.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for payload in payloads:
            writer.writerow({**payload, "selection_reasons": json.dumps(payload["selection_reasons"])})
    os.replace(csv_temp, output_dir / "benchmark_manifest.csv")
    ground_truth_path = output_dir / "ground_truth_template.jsonl"
    ground_truth = _ground_truth_records(entries, ground_truth_path)
    _atomic_write(
        ground_truth_path,
        "".join(json.dumps(item, sort_keys=True) + "\n" for item in ground_truth),
    )
    counts: dict[str, dict[str, int]] = {"role": {}, "split": {}, "project": {}}
    for entry in entries:
        for group, value in (
            ("role", entry.benchmark_role),
            ("split", entry.split),
            ("project", entry.project_id),
        ):
            counts[group][value] = counts[group].get(value, 0) + 1
    _atomic_write(
        output_dir / "benchmark_summary.json",
        json.dumps({"pages": len(entries), "counts": counts}, indent=2, sort_keys=True) + "\n",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline-output", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/ocr"))
    parser.add_argument("--control-pages-per-document", type=int, default=1)
    parser.add_argument("--exclude-review-documents", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.control_pages_per_document < 0:
        raise SystemExit("--control-pages-per-document cannot be negative")
    workspace = Path.cwd()
    entries = []
    for pipeline_output in args.pipeline_output:
        entries.extend(
            collect_benchmark_pages(
                pipeline_output,
                workspace=workspace,
                control_pages_per_document=args.control_pages_per_document,
                include_review_documents=not args.exclude_review_documents,
            )
        )
    unique = {entry.benchmark_page_id: entry for entry in entries}
    write_benchmark(
        sorted(unique.values(), key=lambda item: (item.project_id, item.project_relative_path, item.page_number)),
        args.output,
        overwrite=args.overwrite,
    )
    print(f"Built OCR benchmark manifest with {len(unique)} pages")
    print(args.output / "benchmark_manifest.jsonl")
    print(args.output / "ground_truth_template.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
