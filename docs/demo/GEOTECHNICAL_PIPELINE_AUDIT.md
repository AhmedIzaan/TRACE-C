# Demo Milestone A — geotechnical pipeline audit

Date: 2026-10-15. Branch: `feat/demo-sample-refinement-audit`.
Inspected base: `90ae67c3d6477c583e5b45639b3b23b8ed3aec77` (demo-backend PR #11).
Milestone implementation commit: `0704b199b55f557a411597b2ccff9b811a5eadfb` (code/tests; reports committed separately).
Part B began after Part A generated and independently validated all five selected crops
and local visual inspection completed. This is a code/test audit and future design;
no geotechnical engine, API orchestration or evidence policy was modified.

## Findings

Geotechnical processing is more capable than the current demo endpoint suggests.
The **paired integrated OCR path already runs PaddleOCR and docTR on geotechnical
pages**, preserves reader disagreement, applies conservative evidence rules, and resumes
completed pages/secondary regions. The demo backend currently exposes bounded native
extraction only. Structural region routing, durable per-tile integration, general context
assembly and open-world semantic v2 are not automatically geotechnical features.

A shared, bounded sample-stage orchestrator is the smallest safe next step. It should
reuse existing readers/rendering/evidence APIs and preserve role-specific result contracts.
Calling the whole paired pipeline for a sample, relabeling a geotechnical document as
structural, or treating a visual proposal as confirmed evidence would be unsafe shortcuts.

## Actual execution paths

### Ingestion and source identity — implemented and tested

`src/ingestion/document_pair.py`:

- `create_explicit_pair()` validates two distinct PDFs and establishes exact roles.
- `_pair_document()` binds original source path/name, SHA-256 and hash-prefix document ID.
- Folder classification is available through `resolve_classified_pair()`; ambiguous
  selection raises rather than guessing the report role.
- `materialize_pair()` creates selected copies/hardlinks without making them new source
  identities. `create_structural_input()` is a separate structural-only contract;
  there is no equivalent geotechnical-only input contract used by the current orchestrator.

Tests: `tests/ingestion/test_document_pair.py`, `test_document_separation.py`,
`tests/pipeline/test_pipeline.py`. Hashing establishes identity, not correctness or consent.

### Legacy native / optional Tesseract retrieval — implemented and tested

`src/pipeline/run_pipeline.py:run_pipeline()` resolves the pair, then calls
`src/extraction/baseline_candidate_extractor.py` when integrated OCR is absent.
`blocks_with_text()` reads PyMuPDF blocks in source layout; `GEO_CONCEPTS` performs
closed-vocabulary retrieval. `extract_values()` extracts only concept-appropriate units,
architectural dimensions and some explicit qualifiers. Native text is preferred;
legacy `--ocr` enables Tesseract for low-text pages. This legacy OCR is not independent
Paddle/docTR verification and should not be described as such.

`Candidate` output is CANDIDATE data with source text and block geometry. Baseline
value strings and keyword matches do not establish a normalized engineering requirement.
The legacy block coordinate contract lacks the integrated pipeline's explicit rotated
frame; curation revalidates/transforms it against the original PDF before rendering.
Baseline whitespace normalization collapses raw line breaks; original PDF/native geometry
is required when reconstructing line layout.

Tests: `tests/extraction/test_baseline_candidate_extractor.py`, pipeline tests and
`tests/demo/test_backend.py` native role/schema tests.

### Integrated PaddleOCR / docTR — implemented and tested at paired page/region level

`run_pipeline(integrated_ocr=IntegratedOCRConfig(...))` calls
`src/ocr/integration.py:run_pair_ocr()` with both PairDocuments.

1. Validate original PDF SHA-256, ID, page count, selectors, holdout policy and configuration.
2. Iterate both documents; `NativeTextSignals.from_page()` and `decide_ocr()` assess
   embedded text and uncovered raster areas. Explicit `geotechnical:N` / `structural:N`
   selectors constrain expensive OCR, but the orchestrator still visits all pair pages.
3. Reliable embedded blocks become original `native_tokens()` with native provenance
   and no invented OCR confidence. Unreliable fragments remain REVIEW/NATIVE_FALLBACK.
   Small unread raster areas and clipping are explicit review states.
4. Selected low-reliability pages render with `render_pdf_page()` and run PaddleOCR
   through `run_render_manifest()`. Physical large-sheet detection can invoke
   `run_tiled_manifest()`. In the paired path, this still follows full-page rendering.
5. `analyze_page_records()` locates primary OCR regions. Optional PP-Structure or the
   ruled-grid backend supplies topology. Optional table processing can fail/abstain
   without deleting primary observations.
6. `run_secondary_regions()` renders/crops eligible primary regions, constructs a validated
   `SecondaryRegionInput`, and calls `DocTRBackend.process_region()` by default.
   Tesseract is an explicit alternative/fallback, not the same independent model.
7. `compare_region_tokens()` preserves both hypotheses, checks that reader engines
   differ, evaluates critical readings/confidence, and emits KEEP_PRIMARY, REVIEW or
   ABSTAIN decisions. A failed/missing secondary reader never becomes agreement.
8. Export tokens, page inventory, regions, comparisons, review queues and source/model
   metadata; failed or unselected pages remain visible.

`IntegratedOCRConfig.routing` is **explicitly rejected for paired inputs**. Phase 2B
profiling/routing is only reached for `StructuralInput`. It is not available on geotechnical
PDFs through the current public runner. Direct-region rendering and generic lower-level
crop transforms are reusable, but a bounded geotechnical sample entry point is missing.

Evidence: `tests/ocr/test_integration.py` includes native laziness, mixed sources,
rotation, disagreement, secondary failure, explicit selection, protected holdouts,
tables and provenance tests. `tests/ocr/test_secondary_backends.py` checks original-page
crop offsets, quadrilateral transforms, corruption and missing confidence;
`tests/ocr/test_doctr_layout.py` checks the scoped layout guard.
These are controlled/synthetic/fake-predictor regression tests, not fresh real-model
validation of this curated campaign. No real-model OCR was run during this milestone.

### Tables, multi-line notes and quantities — partially supported

Reusable table topology is implemented under `src/ocr/regions.py`,
`run_region_processing.py`, `pp_structure_backend.py`, `ruled_tables.py` and
`table_annotations.py`. `src/evidence/tables.py:table_records()` can generate narrow
claims from checked cells with explicit row/header/unit/title support. It handles some
split headers, two-column parameter labels, and explicitly linked qualifications.
Ambiguous/unchecked/merged unsupported cells remain unresolved; arbitrary schedules,
soil logs and multi-page tables are not generally reconstructed.

`src/evidence/continuations.py:supported_continuation()` deliberately supports a narrow
**geotechnical native two-block footing-width grammar**, with source/page/column/gap
checks. `supported_ocr_continuation()` supports at most six independently checked prose
lines with explicit statement grammar and excludes table/new-paragraph joins. This is
not a general geotechnical note/context assembler. General note blocks, multi-level
headers and relationship artifacts in `src/structural/context_assembly.py` explicitly
require a structural role and cannot be applied to geotechnical observations unchanged.

`src/evidence/rules.py` parses explicit values/units/qualifiers using exact decimal
normalization. Conditions, negations, alternatives and laboratory context can cause
abstention. `context.py`, `completeness.py` and `applicability.py` preserve literal
requirements and unresolved applicability. Groundwater, settlement, liquefaction and
other retrieval concepts do not all have equivalent confirmed-fact rules. A candidate
may remain ABSTAIN/unsupported despite a correct visible source statement.

Tests: `tests/evidence/test_continuations.py` (including two-block native citations and
wrong-column rejection), `test_ocr_continuations.py`, `test_table_hardening.py`,
`test_requirement_completeness.py`, `test_applicability.py`, `test_evidence.py`.

### Normalized v1 verification — implemented and tested

With `--extract-evidence`, the paired pipeline requires integrated token artifacts and
calls `src/evidence/extract_evidence.py:extract_run()`.
`load_run()` validates output hashes, original PDFs, project/role/page identities,
polygons and token uniqueness. `collect_evidence()` applies table/continuation rules,
then `verify_claim()` independently replays literal rules/citations. `safety_reason()`
rejects unchecked OCR, wrong hypotheses, failed pages and unsupported cross-token joins.

`src/evidence/schema.py:validate_record()` preserves FOUND, AMBIGUOUS and ABSTAIN;
unresolved values are null with reason codes. FOUND means source-grounded software
extraction, **not professional verification or engineering applicability**.
`engineering_verified` is always false. Bearing applicability remains unresolved and
review-only. Export layers distinguish proposals from confirmed evidence. This milestone
preserves all existing rules and does not create any new normalized evidence artifacts.

### Checkpoints/resumption — partially supported relative to the intended sample demo

`src/ocr/checkpoints.py:Checkpoints` atomically binds policy, source/configuration,
OCR code, runtime and model artifacts. Paired runs checkpoint each page and secondary
region; interruptions record non-reusable failed work. Resumption requires a fresh,
non-overlapping output. Render hashes and policy changes are validated before reuse.

**Phase 2A durable primary tile checkpoints are initialized only for structural-only
input** (`tile_checkpoints = ... if structural_only else None`). Paired geotechnical
large-sheet tiling exists, but successfully inferred individual primary tiles are not
persisted/reused through that Phase 2A integration. Do not claim full tile-level parity.
The legacy baseline runner also has no equivalent inference checkpoint workflow.

Tests: `tests/ocr/test_checkpoints.py` explicitly resumes interrupted paired geotechnical
primary pages and secondary regions; rejects model/configuration/corruption changes.
`test_tile_checkpoints.py` covers tile mechanics, not an enabled geotechnical tile runner.

### Gemini and semantic discovery — reusable components, missing role-correct integration

`src/structural/visual/gemini.py:LiveGeminiAdapter` consumes a bounded source-bound
request; transport, normalized YXYX conversion, strict local validation, diagnostics,
request accounting and REVIEW_REQUIRED output are reusable mechanisms.
`authorization.py`, `requests.py`, `run_visual.py` and `samples.py` provide exact source,
crop, provider, model, consent and durable pilot checks. Gemini cannot verify OCR or
promote engineering evidence.

However, the public sample registration uses **`create_structural_input()`** even if
passed a PDF with geotechnical content. `emit_visual()` uses structural run metadata.
Using those entry points directly for a geotechnical report would misrepresent its role.
A role-neutral, independently validated sample adapter is needed; shared transport alone
does not establish geotechnical support. Existing structural crop consent is never
geotechnical consent or authorization for expanded/new crops.

`src/structural/run_discovery.py` and `context_assembly.py` enforce structural source roles.
No geotechnical open-world semantic-v2 entry point was found.
`src/demo/extraction.py:extract_side()` correctly returns `semantic_v2: null` and
`UNSUPPORTED_GEOTECHNICAL_V2` for that role. Extending geotechnical interpretation would
need an explicit scoped contract and negative association tests, not relabeling v1 as v2.

Tests: `tests/structural/test_visual_live.py`, `test_visual_normalized.py`,
`test_visual_provider.py` and `test_semantic_discovery.py` establish structural/provider
contracts only. Real geotechnical multimodal/semantic behavior is **not implemented**;
its engineering accuracy is unknown pending a separately authorized evaluation.

## Capability comparison

“Implemented and tested” below refers to existing offline/controlled regression coverage,
not live inference on these five samples. Partial indicates an actual integration limit.

| Capability | Structural path | Geotechnical path | Classification / boundary |
|---|---|---|---|
| PDF ingestion / SHA identity | Single structural or pair input | Explicit confirmed pair role | Implemented and tested; geo-only orchestrator input absent |
| Native text/provenance | Blocks, native lines, original coordinates | Original blocks with provenance; narrow continuations | Implemented and tested |
| Bounded original-PDF rendering | Direct crops with rotations/transforms | Shared renderer reusable for prepared crops | Implemented and tested rendering; partial extraction orchestration |
| Region-aware pre-OCR routing | Phase 2B explicit opt-in | Paired runner rejects routing | Not implemented for geotechnical |
| PaddleOCR | Integrated page/tile and routed primary crops | Paired page/tile processing | Implemented and tested; bounded sample API missing for both roles |
| docTR | Selected secondary regions | Same paired secondary mechanism | Implemented and tested; absent from demo worker |
| Disagreement / reader verification | Independent readers and review states | Same comparison engine | Implemented and tested; Gemini cannot replace it |
| Table reconstruction | Optional topology + context assembly | Optional topology + narrow v1 table claims | Partially supported; no general geo context schema |
| Multi-line note assembly | Phase 2C context with conservative links | Narrow native/checked OCR continuations | Partially supported geotechnical |
| Gemini interpretation | Disabled/mock/live source-authorized proposals | Generic transport reusable; registration/export not role-correct | Not implemented as a geotechnical workflow |
| Source grounding | Source/token/page/crop checks | Shared v1 grounding and hashes | Implemented and tested |
| Evidence verification | Strict v1 plus separate proposals | Same v1 rules/statuses | Implemented and tested within supported grammars |
| Open-world semantic discovery | Separate Phase 4 v2 and linking | No corresponding geotechnical interface | Not implemented geotechnical |
| Primary checkpoints | Pages and structural durable tiles | Pages; no wired durable tile store | Partially supported geotechnical |
| Secondary checkpoints / resume | Bound region store | Same paired region store | Implemented and tested |
| Processing budgets | Routed pixels/calls/deadline/memory | Rendering/crop limits + outer process needed | Partial parity; no unified geo stage budget/scheduler |
| FastAPI | Bounded native + optional structural v2 | Bounded native + existing v1 | Implemented and tested native-only, full pipeline absent |
| Output contracts | v1, context JSONL, parallel semantic v2, visual proposals | Candidates + v1 with review queue | Different contracts must remain explicit |

## Current FastAPI behavior and reusable interfaces

`apps/api/main.py`, `src/demo/registry.py`, `jobs.py` and `extraction.py` implement
validated dataset/sample lookup, preview integrity, strict offline requests, a bounded
process queue, partial-side results, cancellation, timeouts, restart interruption and
saved-result replay. Registry admits strict legacy manifests only. The curated extension
is deliberately incompatible until a reviewed adapter is added.

`apps/api/worker.py` currently applies 2 GiB virtual-memory, 110 CPU-second and 32 MB
file limits; parent timeout defaults to 90 s, max two workers, default one. It strips
credentials and blocks socket connections. This is appropriate for current native-only
work. Loading Paddle/docTR under these limits is **not demonstrated**. Current result
validation deterministically repeats cheap native extraction; this must not be reused
as an accidental model-inference replay when OCR is added.

Reusable APIs for the next milestone:

| Interface | Safe reuse | Integration work still needed |
|---|---|---|
| `source_check`, `page_tokens`, crop metadata | Verify approved original source and native observations | Admit curated extension with exact capability/state semantics |
| `render_pdf_region`, `RegionCoordinateTransform` | Bounded raster with original page frame and hashes | Use original document context, never a cropped replacement PDF identity |
| `run_render_manifest`, `run_tiled_manifest`, existing Paddle backend | Existing recognition and seam repair | Source-bound selected-region adapter and durable tile binding for each role |
| `SecondaryRegionInput`, `DocTRBackend`, `compare_region_tokens` | Independent bounded reader verification | Budget and queue stage wrapper; preserve original model/version/token IDs |
| `collect_evidence`, `verify_claim`, `validate_record` | Existing v1 verification for both roles | Validate per-stage saved inputs/results without live/model replay |
| `assemble_page`, structural discovery/link/validation | Existing structural-only context/v2 | Invoke only for structural role; disclose unsupported geotechnical stages |
| Visual request/consent/ledger/adapter | Separate bounded proposals | Role-correct entry, reviewed cloud-capable worker and exact crop authorization |
| `Jobs` process lifecycle / partial-side protocol | Bounded queue, termination, durable statuses | Stage progress, per-stage limits, inference-aware result/cache validation |

## Proposed future “Run Evidence Extraction” design

No part of this orchestration is implemented in this milestone.

1. Browser submits only a prepared sample ID and available sides, with a server-owned
   pipeline profile. It never supplies source paths, model choices, keys or consent flags.
2. Admit the curated manifest via an explicit versioned adapter; verify original sources,
   crop hashes, page geometry and compatible preparation bindings. Reuse preprocessing
   only after validation. No manual rectangle selection or whole-PDF OCR fallback.
3. Build separate per-role stage plans. Read fully contained original native observations;
   retain original block/line geometry and report partial neighbors as omitted.
4. Route each bounded region according to supported native reliability/layout signals.
   Invoke existing Paddle/tile processing only where applicable. Native-only stages may
   succeed while OCR/table stages fail or remain unavailable.
5. Reserve independent docTR resources before optional work. Run existing secondary
   region comparison; retain both readings and explicit disagreement/ABSTAIN. No
   threshold or verification-policy change is necessary.
6. Generate strict existing v1 candidate/evidence outputs independently for each role.
   Run existing structural context/v2 only on structural observations. Return geotechnical
   v1 separately; do not manufacture a semantic-v2 equivalent.
7. Optional Gemini can run only for an eligible crop with exact, current server-validated
   source/crop/model/provider/free-tier consent and a durable available admission.
   Missing, denied, exhausted or incompatible consent yields NOT_AUTHORIZED/DEFERRED/
   unavailable status, not transmission. Existing admissions cannot be reset by a new job.
   Prepared/Gemini-suitable does not mean approved for cloud use.
8. In a full OCR run, optional visual work must wait until required independent-reader
   attempts are available. The existing `verification_complete()` check prevents absent
   readers from being bypassed; it does not mean the readings agree or are confirmed.
   A separately approved standalone visual investigation may yield REVIEW_REQUIRED
   proposals without claiming OCR verification. It cannot complete a failed verification
   stage or produce confirmed evidence.
9. Publish per-stage and per-side observations, candidates, evidence, context/semantic
   proposals, coverage, resource use and unresolved causes. Preserve partial results
   immediately; overall job completion is not engineering-information completeness.

A future server-side preapproval profile may make eligible Gemini calls automatic after
the user's single extraction click, but only within reviewed source-specific consent
and admission budgets. The present API intentionally has no such switch. Enabling network
inside the existing offline worker or passing .env broadly would be inappropriate;
use a narrowly reviewed provider execution boundary with the existing privacy controls.

## Proposed job/API changes

Retain `/api/v1/extractions` and existing dataset/sample/preview/result endpoints.
Add server-owned plan/version bindings and stage records such as:

```text
role, stage, status, input_binding, started_at, finished_at,
execution_kind, cache_binding, attempt_count, budget_remaining,
source_token_ids, output_artifact_hashes, safe_reason_code
```

Stage statuses should distinguish NOT_APPLICABLE, NOT_AUTHORIZED, DEFERRED,
RUNNING, SUCCEEDED, FAILED and INTERRUPTED, without rewriting canonical evidence statuses.
Keep overall existing QUEUED/RUNNING/COMPLETED/PARTIAL/FAILED/CANCELLED states.
A declared applicable stage that cannot run yields explicit incompleteness/partial status.
Fresh inference, compatible checkpoint reuse, saved-result replay, and reused crop
preparation must be individually visible. A cached visual proposal remains unverified.

Use the existing bounded subprocess queue, default one concurrent job. Add per-stage
pixel/call/timeout/memory limits and original-source/config/model/rules bindings.
Cancellation must terminate worker children and retain interrupted stage journals.
Do not rerun inference merely to serve results or verify saved results; validate durable
source-bound raw observations/provenance and deterministic downstream transformations.
Current checksums require a trusted local job store; do not describe them as signatures.

API errors should expose allowlisted stage codes, not raw OCR exception messages.
The historical engine sometimes stores exception strings in local page/region warnings;
filter those before returning API diagnostics. Keep full private observations local,
serve only validated prepared previews, reject traversal/symlinks/tampering, retain narrow
localhost CORS and make no public document-processing deployment.

## Prioritized next milestone and complexity

Estimates are engineering scope judgments from the above interfaces, not promised hours.

| Priority | Work | Complexity | Acceptance evidence |
|---|---|---|---|
| P0 | Curated-manifest admission plus shared source-bound per-role sample plan | Medium | Five gallery samples validate; wrong role/hash/crop/version rejected; no fake sides |
| P0 | Bounded Paddle adapter in isolated workers | Medium | Exactly selected crops/tiles, correct four-rotation provenance, no full-sheet raster; explicit failures |
| P0 | docTR independent verification with reserved budgets | Medium–high | Real local model measurements; disagreements, missing weights, timeout and low-confidence abstain; both readings retained |
| P0 | Stage journals/progress and partial failure/timeout/cancellation | Medium | Fresh/cached distinction; interruption/resume no repeated completed compatible inference; safe stage codes |
| P0 | Role-aware durable tile/cache binding and output validation | Medium | Source/render/crop/config/code/model changes reject reuse for both roles; no inference on GET results |
| P1 | Structural context/v2 + geotechnical v1 adapters | Small–medium | Existing output contracts unchanged; absent geotechnical semantic capability explicitly reported |
| P1 | Role-correct visual sample entry using existing Gemini safeguards | Medium | Mock geotechnical and structural crops, consent denial before encoding/network, persistent budget tests |
| P1 | Optional reviewed cloud execution boundary | Medium | No request from default/offline mode; exact preapproved consent enforced; no key in worker/API/logs |
| P2 | Expanded geotechnical context/open-world interpretation | High, separately scoped | Negative column/scope/footnote tests, role-correct provenance, no automatic fact promotion |

Do not build a new matching or compliance engine. No graph database, distributed queue,
new model framework or frontend is required to close the first milestone's gaps.

## Measurements and resource limits

Actual current preparation used five crops totaling **5,071,951 pixels**, 300 DPI,
maximum individual dimensions 2263 × 530 / largest area 2137 × 830. Preparation took
47.12 s, separate independent validation 23.53 s; reported peak RSS 178,600 / 153,812 KiB.
These measure source parsing, vector inspection, hashing and rendering, **not OCR,
docTR, Gemini or complete job runtime**. Four crops have native observations; one has none.

End-to-end model latency and memory for these selected sizes are **NOT MEASURED**.
Installed weights, initialization peaks, crop layout and reader retries affect feasibility.
The stabilization report already documents optional/primary work consuming budget before
secondary verification; it is historical evidence, not a new matched benchmark.
The next milestone must measure cold and warm native/Paddle/docTR stages separately,
verify memory headroom, reserve verification resources, and report per-stage wall time,
pixels/calls and checkpoint reuse. Do not silently increase limits or assume a 90-second,
2-GiB native worker can host the full models safely. No cost or accuracy estimate is claimed.

## Validation and remaining unknowns

- Part A: all five source/crop/geometry/independent-render checks PASS; local image
  inspection complete with explicit partial-neighbor/context limits; owner review pending.
- Baseline: 778 offline tests PASS, 221.342 s.
- New curation suite: 33 tests PASS, 7.491 s.
- Full regression: **811 passed in 221.507 s**; wrapper wall time 223.72 s, peak RSS 436,596 KiB.
- No live API, fresh OCR, model download, reserved-data inspection or real geotechnical
  Gemini test was performed. Historical pilots/checkpoints were not changed.
- Real geotechnical model accuracy, arbitrary-table support, future role-neutral visual
  correctness and full-pipeline runtime remain unknown. A source-valid crop is not a
  verified engineering match or complete requirement.

## Acceptance criteria for the next authorized integration

A single extraction action must process prepared samples without operator model selection
or whole-document OCR. Demonstrate both roles and datasets, including the visual-only
annotation, a table, conditions and a deliberate unresolved case. Show original-source
click-through, compatible resume, OCR disagreement, partial results and budget exhaustion.
Preserve native text, original token IDs/transforms, strict v1 gates, independent-reader
requirements, structural v2 separation and visual REVIEW_REQUIRED status. Geo semantic-v2
absence must remain explicit until separately implemented. No unauthorized cloud request
may occur; live crop evaluation requires exact separate owner consent.

**CONDITIONAL GO for the smallest bounded integration milestone after owner review.**
The library and reusable engines are sufficient to start that separately authorized work.
They do not yet constitute the full intended supervisor demonstration. No frontend,
full-pipeline API integration, cross-document matching, compliance or Phase 5 work began.
