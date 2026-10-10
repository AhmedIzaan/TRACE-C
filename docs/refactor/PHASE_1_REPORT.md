# Phase 1 — independent structural diagnostics

Completed: 2026-10-10 (Asia/Karachi). Implementation branch: `refactor/phase-1-diagnostics`.
Baseline/main remains `caf5649064ac99c849bea174e652046cd9d134c3`.

**Outcome:** diagnostic instrumentation, region manifests, failure tracing and coverage reporting are implemented. All six known missed structural facts now have reproducible source-linked explanations. Recognition, confidence, semantic rules, verification and confirmed-evidence generation are unchanged. **Phase 2 is not started.**

## Exact files

Created:

- `src/structural/__init__.py` — structural-only diagnostics package.
- `src/structural/diagnostics.py` — pure observation/region/failure explanations, table prerequisite inspection and coverage construction.
- `src/structural/run_diagnostics.py` — offline completed-run export, saved structural crop replay, input/code/output binding and authoritative revalidation CLI.
- `tests/structural/__init__.py`.
- `tests/structural/test_diagnostics.py` — 25 artificial diagnostic/integrity/compatibility tests; no reference truth added to benchmarks.
- `docs/refactor/PHASE_1_REPORT.md` — this report.

Modified:

- `src/pipeline/run_structural.py` — after existing v1 outputs/summary have been written, emit independent sidecars. Known diagnostic errors are reported separately to stderr without changing v1 return values or outputs.
- `README.md` — Phase 1 status and documentation links.
- `docs/instructions/structural_only_extraction.md` — artifact meanings, export/replay/validation commands and limitations.
- `docs/instructions/ocr_development_plan.md` — diagnostic-only status and next-phase boundary.

No existing tests, fixtures, benchmark references, requirements, paired pipeline, comparison implementation, OCR modules or evidence modules were modified. The implementation inspects their existing public functions and source-bound observations; there are no hooks changing their decisions.

Preserved untracked and uncommitted, byte-for-byte:

| File | SHA-256 |
| --- | --- |
| `REFACTOR_PLAN.md` | `21beeb4ad28de81104c532cefd9d176bf479d9c6c4c928a3d9c648caae8498ee` |
| `docs/refactor/PHASE_0_BASELINE.md` | `fc5879e6563ee64f55c3a9d8292e28752466eca92674dd5c04aa9f396e4490d6` |

Final generated artifacts, all new and ignored by Git, under `outputs/phase1/oaks_structural_diagnostics_final/`:

- `structural_region_manifest.jsonl`.
- `structural_failure_trace.jsonl`.
- `structural_diagnostics_summary.json`.

An earlier three-file rehearsal bundle remains under `outputs/phase1/oaks_structural_diagnostics/`; subsequent diagnostic-code changes superseded its binding. Two earlier scratch bundles under `/tmp/trace_c_phase1_crop_diagnostics/` and `/tmp/trace_c_phase1_crop_diagnostics_v2/` likewise are not final artifacts. Existing saved inference outputs were never overwritten. Unit/parity/reproducibility checks used disposable temporary directories.

## Diagnostic behavior and source binding

Standalone structural extraction automatically writes additive sidecars; paired extraction is untouched. The separate CLI supports completed structural-only runs and explicitly authorized saved structural crop replay. It never initializes OCR engines, calls a provider, consumes geotechnical cases or uses reference answers as diagnostic inputs.

Every known source/region trace retains document SHA, page, coordinate frame, polygon/token IDs and proposal/evidence links. Region manifests distinguish page fallback, observed primary layout, deferred raster gaps and reference-localized crop coverage. They include source outputs, recorded method attempts, page selection/warnings, unresolved reasons, citation availability and null durations when timings are unavailable. Empty/skipped/failed pages do not disappear because no tokens exist.

Failure traces retain both the canonical v1 reason and an independently inspected primary blocker, followed by additional unresolved prerequisites. Categories distinguish **RECOGNITION**, **OCR_CONFIDENCE**, **TABLE_CELL_ASSOCIATION**, **UNIT_ASSOCIATION**, **CONDITIONS**, **ASSOCIATION**, **VERIFICATION**, **COVERAGE** and missing **DIAGNOSTICS**. Later prerequisite inspection cannot repair a claim. Agreement from two readers is distinguished from the later REVIEW veto on unassigned table text.

Completed-run reading comparisons are checked by reconstruction from authoritative bound primary/secondary tokens. Crop comparisons are labelled REPLAYED. Table header selection follows existing narrow same-column/split-header/two-column consumer rules; inspection evaluates later blockers even when an earlier check would stop canonical construction. The bearing title's footnote is not applied to dimension columns. Unassigned unit tokens are context-only and never borrowed as accepted units.

The independent summary binds inputs (including source PDF and absent artifacts), diagnostic/dependency source hashes, both sidecar hashes and a full summary SHA-256. A deterministic run ID depends on inputs/settings/code, not output directory or timestamps. Validation rechecks source hashes and rebuilds diagnostics; rehashing a forged sidecar cannot make it valid. Frozen crop policy/result/checkpoint/source/image hashes are checked, and saved evidence must exactly match production semantic replay. Frozen reference files are hash-checked without reading their answers into explanations.

`COMPLETE_FOR_AVAILABLE_OBSERVATIONS` describes diagnostic execution, not extraction completeness. `PROCESSED` regions can contain unresolved readings. Missing artifacts produce `DIAGNOSTICS_UNAVAILABLE`/`INCOMPLETE`. A wholly missing run has no fabricated page count or geometry. An export error cannot change a completed v1 extraction; it produces a separate stderr notice and absent diagnostic summary must be treated as unavailable.

## Tests and unchanged-output evidence

Final full suite:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

**358 tests passed in 13.942 seconds, exit 0: all 333 original tests plus 25 new tests.** A previous full pass also completed 358 tests in 14.216 seconds. The focused new suite passed after correcting an artificial fixture that initially omitted `coordinate_frame`; no production gate was changed to address that fixture error. Existing tests remained passing throughout implementation.

New tests exercise reproducible ordering/bytes, immutable inputs, confidence versus recognition conflicts, truncated requirements, missing subjects, units/rows/footnotes, bearing-versus-dimension scope, verification failures, source tampering, summary tampering, rehashed sidecar forgery, missing comparisons/results/checkpoints, deferred/zero-token/failed coverage, no overwrite, offline replay, and nonfatal diagnostic-export failure.

Compatibility checks:

1. Tests compare complete output file maps with the sidecar hook disabled/enabled using identical temporary sources, settings and paths, for native and mocked independent-reader OCR conflict fixtures. All existing outputs, including summaries/checkpoints/intermediates, are byte-identical; only three sidecars are added.
2. An independent manual check loaded `run_structural.py` directly from baseline Git commit `caf5649` and compared its execution with current `run_structural()` at identical temporary source/cache/output paths. **All 15 native files and all 29 mocked-OCR files were byte-identical**, with identical function returns. Test caches were reset between runs; no real model was initialized.
3. Saved Oaks replay reproduces **all twelve canonical evidence lists exactly**. Baseline remains 6/6 native target facts, 0/6 OCR target facts, no scoped extras; no additional fact was recovered or promoted.
4. A second final export in a fresh temporary destination is byte-identical for all three diagnostic files. Final diagnostic validation passes, and every trace region/manifest parent ID resolves.
5. `git diff --check` passed; `main` and both preserved document hashes were checked unchanged. No dependency was installed or altered.

## Final saved-observation replay

Commands executed, with zero inference/API requests:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m src.structural.run_diagnostics \
  --crop-run outputs/benchmarks/oaks_structural_validation_20261010 \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --allow-exposed-regression \
  --output outputs/phase1/oaks_structural_diagnostics_final --workspace .

PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m src.structural.run_diagnostics \
  --validate outputs/phase1/oaks_structural_diagnostics_final
```

Run ID: `diagnostics-967e2543bfa805467372eee5`. Selected cases: **12 structural cases**, **20 region records** (including crop containers), **89 failure/coverage traces**. Container/child counts are not full-page coverage denominators. All six targets below link to saved tokens; unrun geotechnical cases are excluded.

| Artifact | Final SHA-256 |
| --- | --- |
| Region manifest | `832a2227c448a0382d9442550a473f84ab1c403381581e6af71c7cfd00faf7e6` |
| Failure traces | `e0ca12155e7923b350a199b9e48294ff9536764349126d95158f178ad702d780` |

## Diagnostic traces for all six missed facts

Each row names the exact trace in the final failure JSONL. It is an explanation of a known development miss, not an accepted numerical claim. Region/crop polygons and canonical evidence/proposal IDs are present in the artifact. Additional cells such as increments and other unresolved facts are also traced; the implementation contains no Oaks-specific hardcoded answers or token IDs.

| Missed target / source token | Primary blocker | Additional unresolved prerequisites | Exact trace ID |
| --- | --- | --- | --- |
| Fill 90% maximum density, page 20, `ocr-56f2d5e106aeb90737eb` | OCR_CONFIDENCE / `LOW_CONFIDENCE_CRITICAL_READING`: exact line agreement, but secondary DETERMINED score 0.718069 fails ordinary 0.90 threshold | `REQUIREMENT_CONTINUATION_NOT_INCLUDED`, `TRUNCATED_REQUIREMENT_CONTEXT`, unchecked context; existing canonical `UNRESOLVED_OCR_READING`. Standard/lift/depth lines remain outside checked claim support and are separately traced where retrieved | `trace-case-56f439d18d5de4cbaa7f2728` |
| Trench 90% relative density, page 20, `ocr-995dcd18cb11c3702afd` | OCR_CONFIDENCE / `LOW_CONFIDENCE_CRITICAL_READING`: exact agreement, but 90%.=0.841152 fails critical 0.95; TO=0.870844 and RELATIVE=0.665908 also fail ordinary confidence | `REQUIREMENT_SUBJECT_UNRESOLVED`, unchecked context; trench/storm-drain/easement subject line is not checked joined support. Canonical `UNRESOLVED_OCR_READING` retained | `trace-case-3507f40eb4ea6f3ae53d82fe` |
| Basic bearing 3,000 psf, page 31, `ocr-c8c723ffd9d5319cc2d9` | UNIT_ASSOCIATION / `TABLE_UNIT_ASSOCIATION_UNRESOLVED`: BASIC ALLOW cell has no associated unit | Missing complete starred footnote; unassigned unit tokens; post-reading table REVIEW veto. Canonical `TABLE_LABEL_UNIT_OR_CONDITION_UNRESOLVED`. Value transcription itself is checked | `trace-case-9f7f51716f8dda30335962ce` |
| Maximum bearing 5,000 psf, page 31, `ocr-d118b4a24cb0f7f8b38e` | CONDITIONS / `TABLE_FOOTNOTE_UNRESOLVED`: no complete checked marker-to-note association; first footnote line ends LOAD | `TABLE_INCREMENT_CONTEXT_UNCHECKED`, post-reading REVIEW of the unassigned wrapped note and low-confidence increment context; canonical table association reason. No guessed wind/seismic or depth/width condition is attached | `trace-case-8b0feff891214466d773f17a` |
| Minimum embedment 12 in, page 31, `ocr-7bbe0e7adc76c29d48a1` | OCR_CONFIDENCE / `LOW_CONFIDENCE_CRITICAL_READING`: header DEPT secondary confidence 0.627507 is unsafe | Numeric 12 also has independent confidence 0.655931 and remains REVIEW despite a ≈0.999992 primary score. Canonical `UNRESOLVED_OCR_READING`. It does not inherit the bearing footnote | `trace-case-510d210eecc14000d102e00b` |
| Minimum width 12 in, page 31, `ocr-d5519162a82c49b4408c` | UNIT_ASSOCIATION / `TABLE_UNIT_ASSOCIATION_UNRESOLVED`: MIN WIDTH cell lacks its assigned (IN) token | Unassigned units/table REVIEW; numeric 12 secondary confidence 0.655931 fails critical threshold; canonical `UNRESOLVED_OCR_READING` remains visible | `trace-case-b2e8f0032d320e401a95cdf0` |

Recognition conflicts (e.g. fill condition lines with NI versus IN and O versus 8) are separate from these exact-text low-confidence failures. Original gates are intact. No density-basis substitution, borrowed table unit, inferred condition, reference edit or manual promotion occurred.

## Limitations and Phase 2 recommendation

- These are post-extraction observations, not new adaptive routing, exhaustive pre-OCR localization or full-page coverage. Unknown regions cannot be enumerated from token output alone. Parent/crop containers are explicitly scoped and never establish document completeness.
- Supplemental table checks mirror the existing narrow consumer. Future semantic-policy changes require updating those diagnostics and retaining scope/ordering tests; the canonical modules remain authoritative.
- Missing comparisons stay unknown, not automatically low-confidence failures. Missing complete-run summaries cannot reconstruct total page coverage or in-flight tile results. Known interrupted page-20 inference was not restarted.
- Timings are null unless observed; production runtime/RSS overhead on large documents has not been benchmarked. Input revalidation and table explanations add CPU/memory work but no recognition/provider requests. No Phase 0 ≤10% performance claim is made.
- Existing fixtures and exposed Oaks crops do not establish independent OCR accuracy. No new source visual review, full-sheet extraction or blind evaluation was conducted.
- No Gemini/provider code, new dependencies, cloud inference, geotechnical guidance, cross-document comparison changes, threshold changes or schema v2 were introduced. Raw source content stayed local.

Recommend Phase 2 in this order, **only after explicit approval**: (1) atomic integrity-bound tile results and interrupt/resume parity; (2) bounded region routing with explicit uncovered areas; (3) safe complete note/condition and header/unit/footnote assembly, benchmarked with wrong-unit/row/condition negatives and unchanged independent-reader gates. Keep the Phase 1 traces as regression expectations for why previously unresolved prerequisites were resolved or remain unresolved.

Phase 1 is complete. Phase 2 remains unapproved and unstarted.
