# Independent structural evidence extraction

Coding pass: 10 October 2026. **Untested at the user's request:** no tests, CLI
execution, inference or benchmark evaluation were run for these changes. Earlier
326-test/20-crop results apply to the previous code.

## Workflow

`src.pipeline.run_structural` accepts exactly one structural PDF and a project ID.
It uses the shared renderer, native-text reader, tiled primary OCR, table processing,
secondary checks, checkpoints and evidence rules. It never supplies a dummy
geotechnical document, builds a geotechnical query plan or runs cross-report
comparison. Pair extraction and document separation remain available independently.

Structural reading is now unguided by default in the shared configuration and pair
CLI. Paired users may explicitly opt into `--ocr-geotechnical-guided` later.
The old `--ocr-full-structural` flag remains an explicit alias for the default.
Changing this setting invalidates older bound checkpoints; use fresh outputs.

## Run later: one structural note page first

From the repository root, after installing the existing optional OCR dependencies:

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural "data/Oaks Stairway & Overlook Project /Plans/Plans.pdf" \
  --project-id oaks_structural \
  --page 20 \
  --allow-holdout \
  --output outputs/oaks_structural_page20
```

This command is supplied for the user's later execution; it was not run. The Oaks
flag acknowledges its protected historical corpus entry and exposed regression use.
`--page` is 1-based and repeatable. It forces OCR of those pages and limits expensive
OCR to them. Other readable native pages are still extracted; omitted OCR-required
pages remain explicitly skipped. It is not a complete-report OCR run.

Inspect the trench-backfill subject, the literal density percentage, units/basis,
and conditions on page 20. Table diagnostics should follow in a fresh run using
`--page 31`. Omit `--page` only when ready to process all OCR-required report pages;
reliable native pages continue to use embedded text. Unguided OCR may take longer.

Available controls: `--dpi 300|400`, `--secondary doctr|tesseract|none`,
`--table-backend ruled|pp_structure|none`, `--max-pixels`, `--max-crop-pixels`,
`--cache`, `--workspace` and `--resume-from`. Default tables use the closed ruled-grid
backend with existing OCR; PP-Structure is an explicit optional choice. Selecting
`none` for secondary reading does not qualify unchecked OCR as confirmed evidence.
Outputs must be fresh; resume reuses compatible checkpoints into a different output.

## Three evidence layers

| File | Meaning |
| --- | --- |
| `ocr_tokens.jsonl` | Raw native, primary and secondary readings with page geometry, scores, provenance and review actions. |
| `normalized_evidence/evidence_proposals.jsonl` | Unverified interpretations of retrieved passages, including readings rejected by confirmation. |
| `normalized_evidence/confirmed_evidence.jsonl` | Exact subset of normalized records whose status is FOUND. |

Proposals have `status: PROPOSED_UNVERIFIED`, `comparison_ready: false`, original
text/citations, tentative `proposed_value`/`proposed_unit`, reading actions and
unresolved reasons. Nearby fragments are cited individually as context-only;
they are not joined into claim support. Table numbers without supported labels or
units remain raw cell text with no invented engineering interpretation. Proposals
must not be fed into comparison as verified values. All raw observations remain
available even when retrieval/rules produce no proposal.

Confirmed means the existing literal-reading and extraction checks passed; it does
not mean engineering approval or resolved applicability. Existing abstention and
completeness checks remain active. The canonical `normalized_evidence.jsonl` still
contains FOUND, AMBIGUOUS and ABSTAIN records, while `evidence_review_queue.jsonl`
retains unresolved records. New layer files are also emitted by paired Module 9
extraction and are bound into its summary by hashes.

The new top-level `structural_extraction_summary.json` links these layers and
explicitly records `comparison_performed: false`. Module 8 uses
`TRACE_C_STRUCTURAL_OCR_V1`; its historical `pair` manifest field contains only the
structural input and `input_scope: STRUCTURAL_ONLY`. Loaders validate this distinct
schema rather than loosening the two-report schema. Evidence validation can rebuild
proposals from authoritative inputs and check that the confirmed subset is exact.

## Later validation

After the coding pass, run the regression suite, a page-20 structural check, then:

```bash
projenv/bin/python -m src.evidence.validate_evidence \
  outputs/oaks_structural_page20/normalized_evidence
```

Check source crops against both proposals and confirmed evidence, then expand to
the structural benchmark and complete sheets. No recognition-accuracy improvement
is claimed from adding the standalone workflow or exposing proposals. The prior
0/9 OCR benchmark result remains the last measured result. Reserved `test_data`
remains untouched for a separately authorized blind evaluation.
