# Independent structural evidence extraction

Phase 4 adds default-off `--semantic-discovery` and an offline exporter for
parallel v2 semantic candidates and document-local links. See the
[semantic discovery guide](semantic_discovery.md) for commands, source-bound sample
support, migration and limitations. Existing v1 extraction remains unchanged;
semantic proposals never automatically become confirmed evidence.

Phase 3B adds an independent, default-disabled [bounded PDF sample workflow](visual_samples.md).
It supports offline mocks and a separately authorized optional Gemini transport;
visual proposals remain separate from OCR verification and confirmed evidence.
No full-document CLI default changes. Live evaluation remains approval-gated.

Coding pass: 10 October 2026, initially untested at the user's request. Subsequent
authorized [structural-only validation](structural_only_validation_2026_10_10.md)
passes 326 existing tests and 7 new safeguards. All 12 structural crops complete,
but recover 6/6 native facts and 0/6 OCR facts. The real page-20 attempt remains
incomplete; neither full-sheet OCR nor full-project performance is validated.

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

## Run: one structural note page first

From the repository root, after installing the existing optional OCR dependencies:

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural "data/Oaks Stairway & Overlook Project /Plans/Plans.pdf" \
  --project-id oaks_structural \
  --page 20 \
  --allow-holdout \
  --output outputs/oaks_structural_page20
```

The example output above was not used; validation used a fresh dated output and
stopped the sheet attempt before completion. See the linked report. The Oaks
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

## Validation and remaining gates

### Independent diagnostics (Phase 1)

After completing a standalone structural run, the pipeline writes three additive
files at its root; no existing v1 output/summary schema changes:

| File | Meaning |
| --- | --- |
| `structural_region_manifest.jsonl` | Source/page/region polygons, observed methods and attempts, page selection/warnings, processing states, unresolved coverage and citation availability. Includes empty-page fallback and deferred raster regions. |
| `structural_failure_trace.jsonl` | Primary blocker plus supplemental unresolved prerequisites, source tokens, reading comparisons, proposal/evidence IDs and canonical v1 reasons. Diagnostic checks do not change evidence. |
| `structural_diagnostics_summary.json` | Independent source/input/code/output hashes, reproducible run ID, coverage counts, missing artifacts and diagnostic status. Written last. |

`PROCESSED` means source outputs exist or the recorded processing completed; review
readings can still have unresolved prerequisites. No status certifies exhaustive
engineering extraction. Unknown attempt details/durations stay null. Crop replay
is labelled `REPLAYED`, with reference-localized crop scope; reference answers never
enter diagnostic checks. Missing inputs produce `DIAGNOSTICS_UNAVAILABLE` and
`INCOMPLETE`, rather than invented explanations. Altered sources or saved-result
bindings are rejected. A diagnostic error leaves v1 extraction outputs intact and
prints a separate stderr message; do not interpret absent sidecars as validated coverage.

Recheck a completed diagnostic bundle:

```bash
projenv/bin/python -m src.structural.run_diagnostics \
  --validate outputs/my_project_structural
```

Produce diagnostics from an existing structural-only run in a fresh separate
destination (add `--allow-holdout` only for an authorized protected source):

```bash
projenv/bin/python -m src.structural.run_diagnostics \
  --run outputs/my_project_structural \
  --output outputs/my_project_structural_diagnostics
```

Replay only the selected structural cases in an existing authorized Oaks crop run,
without redoing OCR or modifying the saved results:

```bash
projenv/bin/python -m src.structural.run_diagnostics \
  --crop-run outputs/benchmarks/oaks_structural_validation_20261010 \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --allow-exposed-regression \
  --output outputs/phase1/oaks_structural_diagnostics
```

Use a fresh diagnostic destination. Validation checks both hashes and reconstructed
records, so recomputing hashes does not authorize forged source associations.
Saved reading comparisons are independently reconstructed from bound tokens; crop
comparisons are reconstructed from saved primary/secondary observations. Neither
command initializes OCR, adds dependencies, calls a cloud API, processes geotechnical
cases, or changes comparison behavior. See the [Phase 1 report](../refactor/PHASE_1_REPORT.md)
for limitations and the six known missed-fact explanations.

After the coding pass, run the regression suite, a page-20 structural check, then:

```bash
projenv/bin/python -m src.evidence.validate_evidence \
  outputs/oaks_structural_page20/normalized_evidence
```

Check source crops against both proposals and confirmed evidence, then expand to
the structural benchmark and complete sheets. No recognition-accuracy improvement
is claimed from adding the standalone workflow or exposing proposals. The latest
structural-only crop run still recovers 0/6 OCR facts; the prior mixed benchmark
recovered 0/9 OCR facts. Reserved `test_data`
remains untouched for a separately authorized blind evaluation.

## Durable tile checkpoints (Phase 2A)

Structural-only large-sheet OCR now saves every completed raw tile result before
moving on, using the existing `Checkpoints` store. The additional files live in
`ocr_stages/checkpoints/tiles/`; file names are hashes of checkpoint keys. They
contain original token/result payloads and integrity-bound page progress. Successful
empty/partial readings can be reused without promoting their review status. Failed
inference is recorded and retried. Existing page and secondary checkpoints remain.

Resume into a fresh output using exactly the same source, project, page selectors,
render settings, model/cache, OCR and table settings:

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural /path/to/structural.pdf --project-id my_project \
  --output outputs/structural_resumed --resume-from outputs/structural_interrupted
```

Reuse requires matching source and rendered/tile image hashes, transforms/geometry,
configuration, OCR code, runtime and model-weight bindings. Corrupt or incompatible
persisted inference stops the run. Do not change code/configuration or weights
between interruption and resume; older Phase 1 checkpoints have different code
bindings and require a fresh run. Keep the render/model caches available. Checkpoints
are local sensitive OCR artifacts, ignored by Git, and should not be committed.

Page progress explicitly records `INCOMPLETE`, `INTERRUPTED` or `COMPLETE`, completed,
failed and deferred tile IDs, completed seam IDs and whether merging finished.
`COMPLETE` means the planned processing finished, not that readings or facts were
accepted. A hard process kill can leave the last journal conservatively incomplete;
individual committed results remain authoritative. The in-flight tile is retried.
Seam reread results are also persisted, while stitching and deduplication are rerun
with their existing rules. Disk write failures stop further inference.

The standalone `src.ocr.run_tiled_paddleocr` CLI also writes `checkpoints/` under its
output and accepts `--resume-from <previous-tiled-output>`. Use a fresh destination;
`--overwrite` cannot replace a directory containing durable checkpoints. The Python
`run_tiled_manifest` API accepts optional `checkpoints=Checkpoints(...)` and retains
its previous behavior when omitted. Integrated paired extraction does not enable
the new tile store. The shared store now fsyncs writes for all its consumers.

These guarantees assume a local filesystem honoring atomic replace/fsync and a
single writer per destination. They do not cover concurrent runs, whole-document
streaming, GPU determinism or real production runtime savings. Region routing and
context assembly remain separately approval-gated. See the
[Phase 2A report](../refactor/PHASE_2A_REPORT.md).

## Source-grounded context (Phase 2C, explicit opt-in)

Append `--context-assembly` to a structural-only command to write independent
artifacts under `<output>/context/`. Region routing is optional and retains its
existing `--region-routing` behavior. Neither mode changes evidence acceptance.

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural /path/to/authorized.pdf --project-id my_project \
  --output outputs/my_project_context --context-assembly
```

The existing raw/proposed/confirmed layers and v1 summaries remain separate. The
context hook runs after canonical extraction, then diagnostics include the new
artifact bindings. An opted-in context error stops with canonical outputs preserved;
absence of a context summary is incomplete context work, not successful assembly.

| Independent artifact | Meaning |
|---|---|
| `structural_context.jsonl` | Typed context objects/relationships, original citations, stable IDs, exact source text, separate normalized values and explicit unresolved/competing/REVIEW states |
| `structural_context_diagnostics.json` | Page processing status, represented/unrepresented observations, missing native line boundaries, relationship counts and unresolved causes |
| `structural_context_summary.json` | Original source/input/layout/rules/config/model provenance bindings and output hashes; written last |
| `checkpoints/` | Existing durable checkpoint envelopes for context pages/progress; never confirmed evidence |

`SUPPORTED` applies to a contextual link under disclosed source/layout criteria.
It never means FOUND, comparison-ready, engineering approval or complete drawing
understanding. Negations, exceptions, conditions and line boundaries are preserved.
Missing units/headers/footnotes and unsupported cross-region joins are not guessed.
Native line recovery requires an exact unchanged source block. Native schedules
without source-bound cell assignments remain unassembled text; geometry-only
Phase 2B probes do not automatically become header/value associations.

Export offline from an existing completed structural run, without model loading:

```bash
projenv/bin/python -m src.structural.run_context \
  --run outputs/my_project_structural --workspace . \
  --output outputs/my_project_context_sidecar

projenv/bin/python -m src.structural.run_context \
  --validate outputs/my_project_context_sidecar
```

Resume an interrupted **context export** with the identical saved source run into
a fresh non-overlapping destination:

```bash
projenv/bin/python -m src.structural.run_context \
  --run outputs/my_project_structural --workspace . \
  --output outputs/my_project_context_resumed \
  --resume-from outputs/my_project_context_sidecar
```

Context reuse validates source files, original tokens/layout/settings, rule/dependency
code, model provenance, runtime and result integrity. Relationships are reconstructed
even on resume to reject rehashed forgeries; this is deterministic local computation,
not repeated OCR inference. A resumed OCR run has a new input bundle/summary and
receives fresh context assembly. Phase 2A inference checkpoints are unaffected in
legacy mode; routing code bindings deliberately invalidate older routed checkpoints
after structural code changes. No integrity check is weakened to permit reuse.

The default-off path preserves existing CLI defaults. Limits are 10,000 source
tokens per page, 32 lines per note block and 2,000 assigned cells per table. Limit
exhaustion stops or records incomplete work; it never invents a successful relation.
Disabled secondary readers permit inspectable REVIEW context; missing comparison
artifacts for independently checked OCR are rejected. No context result is appended
to evidence proposals or `confirmed_evidence.jsonl`. No new dependency, cloud
provider, reserved document processing or Phase 3 work is included. See the
[Phase 2C report](../refactor/PHASE_2C_REPORT.md) for synthetic-only measurements.

## Offline visual proposals (Phase 3A)

The separate structural-only post-extraction exporter is disabled by default.
It consumes a validated completed run, optional region routing and optional context
artifacts. It does not change the extraction command, OCR decisions or confirmed
evidence. Only `DISABLED` and `MOCK` are available; live Gemini execution is blocked
even through the Python interface with cloud approval and credentials present.

```bash
projenv/bin/python -m src.structural.visual.run_visual \
  --run outputs/my_project_structural --workspace . \
  --output outputs/my_project_visual_mock --mode MOCK \
  --authorization /path/to/local-mock-authorization.json
```

Use a fresh ignored output directory. Authorization JSON requires the exact
`document_id`, `document_sha256`, `provider: "mock"`,
`external_transmission: false`, `scope: "BOUNDED_IMAGE_CROPS_ONLY"`, and a `limits`
object. An empty limits object uses conservative defaults. `--limits` optionally
loads a JSON object overriding those defaults; requested limits cannot exceed the
authorization. `--allow-holdout` concerns local source access only. It grants no
cloud permission. No Gemini key is needed or requested.

The default mock returns empty observations, explicitly `UNSUPPORTED`. Test doubles
can inject synthetic responses through the Python API. This command does not
simulate engineering recognition or perform Gemini inference. If mandatory
independent OCR checks are missing, optional work is `DEFERRED` before rendering.

Independent artifacts: `visual_requests.jsonl`, `visual_proposals.jsonl`,
`visual_diagnostics.json`, `visual_summary.json` and the existing durable checkpoint
format under `checkpoints/`. Bounded local crop cache images remain sensitive runtime
files; do not commit them. No private full prompt or credential is saved.
Valid proposals remain `REVIEW_REQUIRED`, `VISUAL_PROPOSAL_ONLY`, and never enter
`confirmed_evidence.jsonl`. Coordinates describe well-formed source locations,
not independently verified transcription or engineering applicability.

`--resume-from /path/to/previous-visual-export` requires a fresh destination and
identical source/observations/selection/configuration/authorization/model/rules.
Completed compatible mocks are not repeated. Interrupted admissions still consume
request budgets. Cached proposals are reconstructed and remain unverified.
The Python `validate_export` helper checks completed sidecars against independently
validated caller-supplied source observations; missing/corrupt artifacts fail closed.
See the [Phase 3A report](../refactor/PHASE_3A_REPORT.md) for boundaries and limitations.
