"""Resolve and materialize exactly one geotechnical/structural document pair."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Iterable, Optional

from ..extraction.baseline_candidate_extractor import sha256
from .separate_project_documents import DocumentRecord


GEOTECHNICAL = "GEOTECHNICAL"
STRUCTURAL = "STRUCTURAL_OR_DRAWING_SET"


class DocumentPairResolutionError(ValueError):
    """Raised when exactly one document cannot be established for each role."""


@dataclass(frozen=True)
class PairDocument:
    role: str
    document_type: str
    document_id: str
    document_sha256: str
    source_path: str
    document_name: str
    materialized_path: Optional[str] = None


@dataclass(frozen=True)
class DocumentPair:
    schema_version: int
    project_id: str
    selection_method: str
    geotechnical: PairDocument
    structural: PairDocument

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class StructuralInput:
    """A real single-document extraction input, without a placeholder geotech."""
    schema_version: int
    project_id: str
    selection_method: str
    structural: PairDocument
    input_scope: str = 'STRUCTURAL_ONLY'

    def to_dict(self) -> dict:
        return asdict(self)


def create_structural_input(pdf: Path, *, project_id: str, workspace: Path) -> StructuralInput:
    source = _validate_pdf(pdf, 'Structural')
    return StructuralInput(1, normalize_project_id(project_id), 'DIRECT_STRUCTURAL_INPUT',
        _pair_document(source, role='structural', document_type=STRUCTURAL, workspace=workspace))


def normalize_project_id(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().casefold()).strip("_")
    if not normalized:
        raise DocumentPairResolutionError("A nonempty project identifier is required")
    return normalized


def _portable_path(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _validate_pdf(path: Path, label: str) -> Path:
    resolved = path.resolve()
    if not resolved.is_file():
        raise DocumentPairResolutionError(f"{label} report does not exist: {path}")
    if resolved.suffix.casefold() != ".pdf":
        raise DocumentPairResolutionError(f"{label} report must be a PDF: {path}")
    return resolved


def _pair_document(
    path: Path,
    *,
    role: str,
    document_type: str,
    workspace: Path,
) -> PairDocument:
    content_hash = sha256(path)
    return PairDocument(
        role=role,
        document_type=document_type,
        document_id=content_hash[:16],
        document_sha256=content_hash,
        source_path=_portable_path(path, workspace),
        document_name=path.name,
    )


def create_explicit_pair(
    geotechnical_pdf: Path,
    structural_pdf: Path,
    *,
    project_id: Optional[str] = None,
    workspace: Optional[Path] = None,
) -> DocumentPair:
    workspace = (workspace or Path.cwd()).resolve()
    geotechnical = _validate_pdf(geotechnical_pdf, "Geotechnical")
    structural = _validate_pdf(structural_pdf, "Structural")
    if geotechnical == structural:
        raise DocumentPairResolutionError(
            "Geotechnical and structural inputs must be two different PDF files"
        )
    geotechnical_item = _pair_document(
        geotechnical,
        role="geotechnical",
        document_type=GEOTECHNICAL,
        workspace=workspace,
    )
    structural_item = _pair_document(
        structural,
        role="structural",
        document_type=STRUCTURAL,
        workspace=workspace,
    )
    if geotechnical_item.document_sha256 == structural_item.document_sha256:
        raise DocumentPairResolutionError(
            "Geotechnical and structural inputs cannot be byte-identical"
        )
    if project_id is None:
        common = Path(os.path.commonpath([geotechnical.parent, structural.parent]))
        project_id = common.name or geotechnical.parent.name
    return DocumentPair(
        schema_version=1,
        project_id=normalize_project_id(project_id),
        selection_method="DIRECT_INPUT",
        geotechnical=geotechnical_item,
        structural=structural_item,
    )


def resolve_classified_pair(
    records: Iterable[DocumentRecord],
    project_dir: Path,
    *,
    workspace: Optional[Path] = None,
) -> DocumentPair:
    workspace = (workspace or Path.cwd()).resolve()
    records = list(records)
    by_type = {
        GEOTECHNICAL: [
            record for record in records if record.separation_category == GEOTECHNICAL
        ],
        STRUCTURAL: [
            record for record in records if record.separation_category == STRUCTURAL
        ],
    }
    problems = []
    for document_type, label in (
        (GEOTECHNICAL, "geotechnical"),
        (STRUCTURAL, "structural"),
    ):
        candidates = by_type[document_type]
        if len(candidates) != 1:
            paths = ", ".join(record.relative_path for record in candidates) or "none"
            problems.append(
                f"expected exactly one {label} report, found {len(candidates)} ({paths})"
            )
    if problems:
        raise DocumentPairResolutionError(
            "Could not resolve the required report pair: "
            + "; ".join(problems)
            + ". Review document_manifest.csv, then rerun with explicit "
            "--geotechnical and --structural paths."
        )

    geotechnical_record = by_type[GEOTECHNICAL][0]
    structural_record = by_type[STRUCTURAL][0]
    project_dir = project_dir.resolve()
    geotechnical_path = _validate_pdf(
        project_dir / geotechnical_record.relative_path, "Geotechnical"
    )
    structural_path = _validate_pdf(
        project_dir / structural_record.relative_path, "Structural"
    )
    pair = create_explicit_pair(
        geotechnical_path,
        structural_path,
        project_id=project_dir.name,
        workspace=workspace,
    )
    return replace(pair, selection_method="FOLDER_CLASSIFICATION")


def _materialize(source: Path, target: Path, mode: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == "copy":
        shutil.copy2(source, target)
    elif mode == "hardlink":
        os.link(source, target)
    else:
        raise ValueError(f"Pair materialization mode must be copy or hardlink, not {mode}")


def materialize_pair(
    pair: DocumentPair,
    separation_dir: Path,
    *,
    mode: str,
    workspace: Optional[Path] = None,
) -> DocumentPair:
    workspace = (workspace or Path.cwd()).resolve()
    documents = []
    for item in (pair.geotechnical, pair.structural):
        source = Path(item.source_path)
        if not source.is_absolute():
            source = workspace / source
        source = source.resolve()
        relative = Path("confirmed_pair") / item.role / item.document_name
        _materialize(source, separation_dir / relative, mode)
        documents.append(replace(item, materialized_path=relative.as_posix()))
    materialized = replace(pair, geotechnical=documents[0], structural=documents[1])
    write_pair_manifest(materialized, separation_dir / "document_pair_manifest.json")
    return materialized


def write_pair_manifest(pair: DocumentPair, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(pair.to_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def direct_pair_records(pair: DocumentPair) -> list[DocumentRecord]:
    records = []
    for item in (pair.geotechnical, pair.structural):
        records.append(
            DocumentRecord(
                document_id=item.document_id,
                relative_path=item.source_path,
                document_name=item.document_name,
                document_type=item.document_type,
                separation_category=item.document_type,
                confidence="DIRECT",
                needs_review=False,
                review_reason=None,
                geotechnical_score=0,
                structural_score=0,
                matched_signals=[],
                page_count=None,
                file_size_bytes=(
                    Path(item.source_path).stat().st_size
                    if Path(item.source_path).is_absolute()
                    else (Path.cwd() / item.source_path).stat().st_size
                ),
                materialized_path=item.materialized_path,
                classification_method="direct_input_role",
            )
        )
    return records
