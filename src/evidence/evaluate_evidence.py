"""Module 10 evidence precision/recall against explicitly independent references.

No references are generated here. Sparse/unverified labels cannot establish
precision; scope must declare exhaustively reviewed pages and evidence families.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path

from .extract_evidence import digest, read_jsonl
from .validate_evidence import validate_run
from src.evaluation.metrics import polygon_iou, ratio
from src.ocr.run_paddleocr import _atomic_write


def evaluate(references: dict, predictions: list[dict]) -> dict:
    if references.get("schema_version") != 1 or references.get("reference_status") != "INDEPENDENT_REVIEWED":
        raise ValueError("Independent reviewed references are required; extractor predictions are not truth")
    scopes = references["scopes"]
    scope_map = {}
    for scope in scopes:
        key = (scope["document_sha256"], scope["page_number"])
        if key in scope_map or scope["coverage"] != "EXHAUSTIVE_INCLUDED_KINDS" or not scope["included_kinds"]:
            raise ValueError("Unique exhaustive page/family reference scopes are required")
        scope_map[key] = scope
    if not scope_map:
        raise ValueError("Reference scope cannot be empty")
    truth = references["evidence"]
    ids = [r["reference_id"] for r in truth]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate evidence reference IDs")
    for reference in truth:
        scope = scope_map.get((reference["document_sha256"], reference["page_number"]))
        if not scope or reference["kind"] not in scope["included_kinds"] or not reference.get("source_text") or len(reference["polygon_pdf"]) != 4:
            raise ValueError("Evidence reference must cite a scoped source and polygon")
    considered = [r for r in predictions if r["status"] == "FOUND" and
                  (scope := scope_map.get((r["document_sha256"], r["page_number"]))) and r["kind"] in scope["included_kinds"]]
    edges = {}
    def value(r):
        if r["unit"] is None:
            return r["value"]
        number = Decimal(r["value"])
        if not number.is_finite():
            raise ValueError("Reference/prediction values must be finite")
        return number
    for i, reference in enumerate(truth):
        matching = []
        for j, prediction in enumerate(considered):
            keys = ("document_sha256", "page_number", "role", "kind", "parameter", "unit", "qualifier")
            if any(reference.get(k) != prediction.get(k) for k in keys) or value(reference) != value(prediction):
                continue
            overlap = max((polygon_iou(reference["polygon_pdf"], c["polygon_pdf"]) for c in prediction["citations"]), default=0.)
            if overlap >= .3:
                matching.append((overlap, j))
        edges[i] = [j for _, j in sorted(matching, reverse=True)]
    # Maximum one-to-one matching: duplicate predictions cannot inflate recall,
    # and overlapping citations cannot consume one reference multiple times.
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
    matched = set(owners.values())
    tp, fp, fn = len(owners), len(considered) - len(owners), len(truth) - len(matched)
    return {"schema_version": 1, "true_positives": tp, "false_positives": fp, "false_negatives": fn,
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "scoped_reference_count": len(truth),
            "scoped_found_count": len(considered), "scopes": scopes,
            "false_positive_ids": [r["evidence_id"] for j, r in enumerate(considered) if j not in owners],
            "missed_reference_ids": [r["reference_id"] for i, r in enumerate(truth) if i not in matched],
            "scope_notes": ["Exact family/value/unit/qualifier/role and overlapping source location required",
                            "Precision is valid only for declared exhaustively reviewed page/family scopes",
                            "Abstention and missing evidence count as false negatives against known references",
                            "These scoped metrics are not a whole-engine release decision"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--references", type=Path, required=True, help="Independent reviewed evidence reference JSON; never extractor output")
    parser.add_argument("--evidence-run", type=Path, required=True, help="Completed, verifiable Module 9 run directory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        output = args.output.resolve()
        if output.exists():
            raise FileExistsError("Use a fresh evidence evaluation report path")
        if output == args.references.resolve() or output == args.evidence_run.resolve() or output in args.evidence_run.resolve().parents:
            raise ValueError("Output must not replace evaluation inputs")
        validate_run(args.evidence_run)
        references = json.loads(args.references.read_text())
        run_summary = json.loads((args.evidence_run / "evidence_extraction_summary.json").read_text())
        document_hashes = {run_summary["pair"][role]["document_sha256"] for role in ("geotechnical", "structural")}
        if any(scope["document_sha256"] not in document_hashes for scope in references["scopes"]):
            raise ValueError("References must cite documents in the confirmed prediction pair")
        predictions = read_jsonl(args.evidence_run / "normalized_evidence.jsonl")
        report = evaluate(references, predictions)
        report["input_sha256"] = {"references": digest(args.references), "predictions": digest(args.evidence_run / "normalized_evidence.jsonl"), "evaluator": digest(Path(__file__))}
        _atomic_write(output, json.dumps(report, indent=2, sort_keys=True) + "\n")
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Evidence evaluation failed: {error}\n")
    print(json.dumps({k: report[k] for k in ("precision", "recall", "true_positives", "false_positives", "false_negatives")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
