"""Verify Module 9 artifact integrity and literal grounding, not accuracy/recall."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from .extract_evidence import OUTPUTS, digest, load_run, read_jsonl
from .grounding import passage, verify_claim
from .schema import validate_record
from .continuations import continuation_candidates


def validate_run(output_dir: Path, *, workspace: Path | None = None) -> dict:
    workspace = (workspace or Path.cwd()).resolve()
    summary = json.loads((output_dir / OUTPUTS[2]).read_text())
    input_dir = Path(summary["input_directory"])
    source_summary, tokens, candidates, hashes = load_run(input_dir, workspace, allow_holdout=summary.get("holdout_evaluation", False))
    if hashes != summary["input_sha256"] or summary["pair"] != source_summary["pair"]:
        raise ValueError("Evidence inputs no longer match the recorded run")
    for name in OUTPUTS[:2]:
        if digest(output_dir / name) != summary["output_sha256"][name]:
            raise ValueError(f"Evidence output hash mismatch: {name}")
    records = read_jsonl(output_dir / OUTPUTS[0])
    ids = set()
    candidate_ids = {c["candidate_id"] for c in candidates + continuation_candidates(tokens)}
    from .tables import table_records, table_review_records
    tables = table_records(tokens)
    candidate_ids.update(i for r in tables + table_review_records(tokens,tables) for i in r['source_candidate_ids'])
    for record in records:
        validate_record(record)
        if record["evidence_id"] in ids:
            raise ValueError("Duplicate evidence ID")
        ids.add(record["evidence_id"])
        if any(i not in candidate_ids and not (i.startswith("reference-") and i[len("reference-"):] in tokens)
               for i in record["source_candidate_ids"]):
            raise ValueError("Unknown source candidate")
        if record["kind"] == "bearing_pressure":
            from .applicability import bearing_context
            if json.dumps(record.get("applicability_context"), sort_keys=True, allow_nan=False) != json.dumps(bearing_context(record, tokens), sort_keys=True, allow_nan=False):
                raise ValueError("Bearing applicability context differs from authoritative source tokens")
        if 'requirement_context' in record:
            from .context import requirement_context
            if json.dumps(record['requirement_context'], sort_keys=True, allow_nan=False) != json.dumps(requirement_context(record, tokens), sort_keys=True, allow_nan=False):
                raise ValueError('Requirement context differs from authoritative source tokens')
        if record["status"] != "FOUND":
            continue
        cited_tokens = [tokens[i] for i in record["source_token_ids"]]
        text, _ = passage(cited_tokens)
        if text != record["source_context"] or not verify_claim(record, text, tokens):
            raise ValueError(f"Literal grounding failed: {record['evidence_id']}")
        if any(any(record[k] != t[k] for k in ("project_id", "role", "document_id", "document_name", "document_sha256", "source_path", "page_number", "coordinate_frame")) for t in cited_tokens):
            raise ValueError("Evidence provenance differs from cited tokens")
    statuses = dict(sorted(Counter(r["status"] for r in records).items()))
    if statuses != summary["status_counts"] or len(records) != summary["record_count"]:
        raise ValueError("Evidence summary count mismatch")
    review = read_jsonl(output_dir / OUTPUTS[1])
    if review != [r for r in records if r["status"] != "FOUND"]:
        raise ValueError("Evidence review queue differs from unresolved records")
    if 'layer_output_sha256' in summary:
        from .extract_evidence import LAYER_OUTPUTS
        from .proposals import build_proposals
        for name in LAYER_OUTPUTS:
            if digest(output_dir/name) != summary['layer_output_sha256'].get(name):
                raise ValueError(f'Evidence layer integrity mismatch: {name}')
        if read_jsonl(output_dir/LAYER_OUTPUTS[1]) != [r for r in records if r['status']=='FOUND']:
            raise ValueError('Confirmed layer differs from FOUND evidence')
        proposed = build_proposals(candidates+continuation_candidates(tokens),tokens,records)
        if read_jsonl(output_dir/LAYER_OUTPUTS[0]) != proposed:
            raise ValueError('Proposals differ from source observations')
    return {"valid": True, "records": len(records), "status_counts": statuses,
            "checks": "Input/output hashes, source PDFs, shared schema, FOUND literal grounding and provenance, review queue",
            "accuracy_measured": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        report = validate_run(args.output, workspace=args.workspace)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Evidence verification failed: {error}\n")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
