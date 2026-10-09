"""Extract grounded evidence from completed Module 8 artifacts, without OCR."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import fields
import hashlib
import json
from pathlib import Path

from src.ocr.artifacts import jsonl
from src.ocr.models import OCRToken
from src.ocr.run_region_processing import _atomic_write
from .grounding import cite, passage, safety_reason, verify_claim
from .rules import observations
from .schema import validate_record
from .continuations import continuation_candidates


OUTPUTS = ("normalized_evidence.jsonl", "evidence_review_queue.jsonl", "evidence_extraction_summary.json")
INPUTS = ("ocr_tokens.jsonl", "evidence_candidates.jsonl", "ocr_page_inventory.csv")
LAYER_OUTPUTS = ('evidence_proposals.jsonl', 'confirmed_evidence.jsonl')


def input_roles(summary):
    schema = summary.get('result_schema')
    if schema == 'TRACE_C_STRUCTURAL_OCR_V1':
        if summary['pair'].get('input_scope') != 'STRUCTURAL_ONLY' or 'geotechnical' in summary['pair']:
            raise ValueError('Invalid structural-only input manifest')
        return ('structural',)
    if schema == 'TRACE_C_INTEGRATED_OCR_V1':
        return ('geotechnical', 'structural')
    raise ValueError('Evidence extraction requires a completed integrated or structural OCR run')


SUPPORTED = {"allowable_bearing_pressure", "footing_width", "footing_embedment", "footing",
             "foundation_note", "compaction", "earthwork_fill", "site_class", "seismic_parameter",
             "concrete_strength", "reinforcement", "slab", "elevation", "detail_reference", "reference"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if any(not isinstance(r, dict) for r in records):
        raise ValueError(f"JSONL records must be objects: {path}")
    return records


def load_run(input_dir: Path, workspace: Path, *, allow_holdout: bool = False) -> tuple[dict, dict[str, dict], list[dict], dict]:
    summary = json.loads((input_dir / "ocr_run_summary.json").read_text())
    roles = input_roles(summary)
    hashes = {}
    for name in INPUTS:
        hashes[name] = digest(input_dir / name)
        if hashes[name] != summary.get("output_sha256", {}).get(name):
            raise ValueError(f"Module 8 artifact hash mismatch: {name}")
    hashes["ocr_run_summary.json"] = digest(input_dir / "ocr_run_summary.json")
    pair = summary["pair"]
    if pair["project_id"] != summary["project_id"]:
        raise ValueError("Project identity mismatch")
    manifest = workspace / "benchmarks/ocr/benchmark_manifest.csv"
    if not manifest.is_file():
        raise ValueError("Benchmark manifest required to protect the project holdout")
    with manifest.open(newline="") as stream:
        holdouts = {r["document_sha256"] for r in csv.DictReader(stream) if r["split"].upper() == "HOLDOUT"}
    hashes["benchmark_manifest.csv"] = digest(manifest)
    for role in roles:
        document = pair[role]
        if document["role"] != role or (document["document_sha256"] in holdouts and not allow_holdout):
            raise ValueError("Invalid role or protected holdout document; use explicit final-evaluation mode, never development tuning")
        source = workspace / document["source_path"]
        if digest(source) != document["document_sha256"]:
            raise ValueError(f"Source PDF hash mismatch: {role}")
    if len({pair[r]['document_id'] for r in roles}) != len(roles):
        raise ValueError("Expected two distinct confirmed documents")
    with (input_dir / "ocr_page_inventory.csv").open(newline="") as stream:
        pages = list(csv.DictReader(stream))
    page_map = {}
    for page in pages:
        key = (page["document_id"], int(page["page"]))
        if key in page_map:
            raise ValueError("Duplicate page identity")
        page_map[key] = page
    tokens = {}
    token_fields = {f.name for f in fields(OCRToken)}
    for token in read_jsonl(input_dir / "ocr_tokens.jsonl"):
        OCRToken.from_dict({k: v for k, v in token.items() if k in token_fields})
        if token["token_id"] in tokens:
            raise ValueError("Duplicate token ID")
        role = token["role"]
        if role not in roles:
            raise ValueError("Unknown document role")
        doc = pair[role]
        if any(token.get(k) != doc[k] for k in ("document_id", "document_name", "document_sha256", "source_path", "document_type")) or token["project_id"] != pair["project_id"]:
            raise ValueError("Token source identity mismatch")
        page = page_map.get((token["document_id"], token["page_number"]))
        if not page or page["role"] != role or page["document_sha256"] != doc["document_sha256"] or token["coordinate_frame"] != "ROTATED_PAGE_POINTS":
            raise ValueError("Token page/coordinate identity mismatch")
        width, height = float(page["page_width"]), float(page["page_height"])
        if any(not (0 <= x <= width and 0 <= y <= height) for x, y in token["polygon_pdf"]):
            raise ValueError("Token polygon outside its source page")
        token["semantic_page_status"] = page["ocr_status"]
        token["semantic_sheet"] = page.get("sheet") or None
        tokens[token["token_id"]] = token
    candidates = read_jsonl(input_dir / "evidence_candidates.jsonl")
    ids = [c["candidate_id"] for c in candidates]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate candidate ID")
    return summary, tokens, candidates, hashes


def extract_candidate(candidate: dict, token_map: dict[str, dict]) -> list[dict]:
    """A retrieval hit may yield several observations or an explicit abstention."""
    concept = candidate["evidence_type"]
    ids = candidate.get("source_token_ids", [])
    tokens = [token_map[i] for i in ids if i in token_map]
    text, spans = passage(tokens)
    reason = None
    if not ids or len(ids) != len(set(ids)) or len(tokens) != len(ids):
        reason = "MISSING_OR_DUPLICATE_SOURCE_TOKEN"
    elif text != " ".join(candidate["source_text"].split()):
        reason = "CANDIDATE_TEXT_NOT_GROUNDED"
    elif any(any(t.get(k) != candidate.get(k) for k in ("document_id", "document_name", "document_sha256", "source_path", "coordinate_frame", "page_number")) for t in tokens):
        reason = "CANDIDATE_SOURCE_IDENTITY_MISMATCH"
    if reason is None:
        reason = safety_reason(tokens)
    found = observations(text, "reference" if concept == "detail_reference" else concept) if not reason else []
    grouped = defaultdict(set)
    for observation in found:
        if not observation["kind"].endswith(("_note", "_reference")):
            grouped[(observation["kind"], observation["parameter"])].add((observation["value"], observation["unit"]))
    base = {"schema_version": 1, "project_id": tokens[0]["project_id"] if tokens else None,
            "role": tokens[0]["role"] if tokens else None,
            "document_type": tokens[0].get("document_type") if tokens else candidate.get("document_type"),
            **{k: candidate.get(k) for k in ("document_id", "document_name", "document_sha256", "source_path", "page_number", "sheet", "coordinate_frame")},
            "source_candidate_ids": [candidate["candidate_id"]], "source_token_ids": ids,
            "source_context": text, "applicability": "REQUIRES_ENGINEERING_REVIEW",
            "source_concept": concept, "extraction_method": "explicit_text_rules_v1",
            "engineering_verified": False, "comparison_ready": False}
    if not found:
        identity = hashlib.sha256(json.dumps([candidate["candidate_id"], "abstain"]).encode()).hexdigest()[:20]
        return [{**base, "evidence_id": "evidence-" + identity, "kind": concept, "parameter": None,
                 "status": "ABSTAIN", "value": None, "unit": None, "raw_value": None, "raw_unit": None,
                 "qualifier": None, "quote": text, "citations": cite(text, spans, 0, len(text)) if text else [],
                 "reason_codes": [reason or ("NO_EXPLICIT_SUPPORTED_STATEMENT" if concept in SUPPORTED else "UNSUPPORTED_EVIDENCE_TYPE")]}]
    result = []
    for observation in found:
        claim = {**base, **observation, "citations": cite(text, spans, observation["start"], observation["end"])}
        if observation["kind"] == "bearing_pressure":
            from .applicability import bearing_context
            claim["applicability_context"] = bearing_context(claim, token_map)
        from .context import requirement_context
        claim['requirement_context'] = requirement_context(claim, token_map)
        reason = observation["reason"]
        from .completeness import requirement_audit
        claim['requirement_audit'] = requirement_audit(claim, token_map)
        if reason is None and claim['requirement_audit']['reason_codes']:
            reason = claim['requirement_audit']['reason_codes'][0]
        ambiguous = (len(grouped[(observation["kind"], observation["parameter"])]) > 1
                     and reason != "NON_DESIGN_LABORATORY_CONTEXT")
        if ambiguous:
            reason = "MULTIPLE_VALUES_REQUIRE_CONTEXT_RESOLUTION"
        if reason is None and not verify_claim(claim, text, token_map):
            reason = "LITERAL_GROUNDING_CHECK_FAILED"
        claim["evidence_id"] = "evidence-" + hashlib.sha256(json.dumps([ids, observation["kind"], observation["start"], observation["end"]]).encode()).hexdigest()[:20]
        claim["status"] = "AMBIGUOUS" if ambiguous else "ABSTAIN" if reason else "FOUND"
        claim["reason_codes"] = [reason] if reason else []
        if reason == "NON_DESIGN_LABORATORY_CONTEXT":
            claim["applicability"] = "LABORATORY_OBSERVATION_NOT_DESIGN_REQUIREMENT"
        claim["comparison_ready"] = reason is None and observation["kind"] not in {"foundation_note", "slab_note"} and not observation["kind"].endswith("_reference")
        if claim['requirement_context'].get('status') == 'UNRESOLVED':
            claim["comparison_ready"] = False  # Governing applicability is not resolved.
        # Proposed interpretations cannot leak as accepted normalized values.
        if reason:
            claim["value"] = claim["unit"] = None
        del claim["reason"]
        result.append(claim)
    return result


def collect_evidence(candidates: list[dict], tokens: dict[str, dict]) -> list[dict]:
    """Shared production semantic path, also used by bounded crop evaluations."""
    from .tables import table_records, table_review_records
    accepted_tables = table_records(tokens)
    records = {r['evidence_id']: r for r in accepted_tables + table_review_records(tokens, accepted_tables)}
    for candidate in candidates + continuation_candidates(tokens):
        for record in extract_candidate(candidate, tokens):
            if record['evidence_id'] in records:
                existing = records[record['evidence_id']]['source_candidate_ids']
                existing.extend(i for i in record['source_candidate_ids'] if i not in existing)
            else:
                records[record['evidence_id']] = record
    for token in tokens.values():
        if token['hypothesis_role'] != 'PRIMARY' or not observations(' '.join(token['text'].split()), 'reference'):
            continue
        candidate = {**token, 'candidate_id': 'reference-' + token['token_id'], 'evidence_type': 'reference',
                     'source_text': token['text'], 'source_token_ids': [token['token_id']], 'sheet': token.get('semantic_sheet')}
        for record in extract_candidate(candidate, tokens):
            records.setdefault(record['evidence_id'], record)
    ordered = sorted(records.values(), key=lambda r: (r['document_id'] or '', r['page_number'] or 0, r['evidence_id']))
    for record in ordered:
        validate_record(record)
    return ordered


def extract_run(input_dir: Path, output_dir: Path, *, workspace: Path | None = None, overwrite: bool = False, allow_holdout: bool = False) -> dict:
    input_dir, output_dir, workspace = input_dir.resolve(), output_dir.resolve(), (workspace or Path.cwd()).resolve()
    if output_dir == input_dir or output_dir in input_dir.parents:
        raise ValueError("Evidence output cannot replace or contain Module 8 inputs")
    summary, tokens, candidates, hashes = load_run(input_dir, workspace, allow_holdout=allow_holdout)
    for role in input_roles(summary):
        if output_dir in (workspace / summary["pair"][role]["source_path"]).resolve().parents:
            raise ValueError("Evidence output must not contain source PDFs")
    if output_dir.exists():
        entries = list(output_dir.iterdir())
        if entries and not overwrite:
            raise FileExistsError("Evidence output is not empty; use a fresh directory or --overwrite")
        if any(p.name not in OUTPUTS + LAYER_OUTPUTS or p.is_symlink() or not p.is_file() for p in entries):
            raise ValueError("Refusing to overwrite unrelated files or symlinks")
    derived_candidates = continuation_candidates(tokens)
    ordered = collect_evidence(candidates, tokens)
    from .proposals import build_proposals
    proposals = build_proposals(candidates + derived_candidates, tokens, ordered)
    # Recheck all consumed artifacts and original PDFs before publishing.
    for name, sha in hashes.items():
        path = workspace / "benchmarks/ocr/benchmark_manifest.csv" if name == "benchmark_manifest.csv" else input_dir / name
        if digest(path) != sha:
            raise ValueError("Input changed during evidence extraction")
    for role in input_roles(summary):
        doc = summary["pair"][role]
        if digest(workspace / doc["source_path"]) != doc["document_sha256"]:
            raise ValueError("Source PDF changed during evidence extraction")
    result = {"schema_version": 1, "module": 9, "project_id": summary["project_id"],
              "holdout_evaluation": allow_holdout,
              "input_directory": str(input_dir), "output_directory": str(output_dir), "input_sha256": hashes,
              "pair": summary["pair"], "candidate_count": len(candidates), "record_count": len(ordered),
              "continuation_candidate_count": len(derived_candidates),
              "status_counts": dict(sorted(Counter(r["status"] for r in ordered).items())),
              "found_by_kind": dict(sorted(Counter(r["kind"] for r in ordered if r["status"] == "FOUND").items())),
              "reason_counts": dict(sorted(Counter(reason for r in ordered for reason in r["reason_codes"]).items())),
              "engineering_verified": False,
              "input_scope": summary.get('input_scope', 'REPORT_PAIR'),
              "proposal_count": len(proposals),
              "layer_semantics": {'raw': 'Upstream ocr_tokens.jsonl retains native, primary and secondary readings',
                  'proposals': 'Unverified interpretations; never input to automated comparison',
                  'confirmed': 'FOUND literal evidence only; engineering applicability may remain unresolved'},
              "limitations": ["Explicit text and independently checked structured cells only; no drawing-entity inference",
                              "Quoted notes are not numeric evidence", "No automatic cross-document compliance decision",
                              "Grounded means source-literal, not proven OCR correctness or engineering applicability",
                              "Holdout accuracy/coverage evaluation is reserved for Module 10"]}
    output_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write(output_dir / OUTPUTS[0], jsonl(ordered))
    _atomic_write(output_dir / OUTPUTS[1], jsonl([r for r in ordered if r["status"] != "FOUND"]))
    _atomic_write(output_dir / LAYER_OUTPUTS[0], jsonl(proposals))
    _atomic_write(output_dir / LAYER_OUTPUTS[1], jsonl([r for r in ordered if r['status'] == 'FOUND']))
    result["output_sha256"] = {name: digest(output_dir / name) for name in OUTPUTS[:2]}
    result['layer_output_sha256'] = {name: digest(output_dir / name) for name in LAYER_OUTPUTS}
    _atomic_write(output_dir / OUTPUTS[2], json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Completed integrated Module 8 output directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="Repository root for relative source paths and holdout manifest")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--allow-holdout", action="store_true", help="Explicit final evaluation only; never use for development tuning")
    args = parser.parse_args(argv)
    try:
        result = extract_run(args.input, args.output, workspace=args.workspace, overwrite=args.overwrite, allow_holdout=args.allow_holdout)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Evidence extraction failed: {error}\n")
    print(json.dumps({"records": result["record_count"], "statuses": result["status_counts"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
