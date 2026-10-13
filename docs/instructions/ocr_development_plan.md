# TRACE-C OCR Engine Development Plan

Phase 4 adds optional deterministic semantic discovery downstream of validated
native/OCR/context observations and saved visual proposals. It adds parallel v2
sidecars and explicit within-document reference links without modifying OCR,
reader agreement, evidence gates or comparison. Native registered crops can be
inspected offline; no new provider request is performed. See the
[semantic guide](semantic_discovery.md) and [Phase 4 report](../refactor/PHASE_4_REPORT.md).
Phase 3B's separately authorized live pilots are documented in its follow-up
reports; earlier statements below describe historical milestones.

Phase 3A adds only disabled/mock visual-provider architecture after completed
structural extraction. It reuses bounded clip rendering and durable checkpoints,
keeps proposals independent of confirmed evidence, and defers optional work when
mandatory independent-reader verification is incomplete. Gemini live execution is
unavailable. OCR policies, scheduling, backends, confidence thresholds and evidence
rules are unchanged. See [Phase 3A report](../refactor/PHASE_3A_REPORT.md) and the
[structural guide](structural_only_extraction.md). Phase 3B requires separate approval.

> Phase 2C (10 October 2026): source-grounded context assembly is implemented as
> independent opt-in structural sidecars, with strict provenance/review guards,
> unresolved associations and offline source reconstruction. It does not generate
> additional evidence candidates or confirmed claims. Local validation and
> limitations: [Phase 2C report](../refactor/PHASE_2C_REPORT.md). Phase 2C and its
> stabilization were merged through PRs #4 and #5. Live cloud providers remain disabled.
>
> Phase 2B region routing was merged through PR #3. Its profiling/topology outputs
> remain independent of engineering completeness and context acceptance.
> See [Phase 2B report](../refactor/PHASE_2B_REPORT.md).

> Phase 2A (10 October 2026): durable tile and seam-reread persistence extends
> the existing checkpoint store for structural-only large-sheet OCR. Controlled
> interrupt/resume and compatibility tests are documented in
> `../refactor/PHASE_2A_REPORT.md`; merged through PR #2. No cloud provider has
> been implemented.

> Structural-only Phase 1 (10 October 2026): independent post-extraction diagnostic
> sidecars and offline saved-observation replay are implemented. Existing OCR,
> confidence and evidence decisions remain unchanged; this adds explanations and
> coverage reporting, not recovery. See `structural_only_extraction.md` and
> `../refactor/PHASE_1_REPORT.md`. Durable tile persistence is now implemented in Phase 2A;
> routing and context assembly remain opt-in; later phases require owner approval.

> Current update — 9 October 2026: the ordered benchmark hardening pass is
> implemented (local commit `f6f2c56`, 307 passing controlled tests). Oaks is now
> exposed and explicitly authorized for regression development, not an unseen
> holdout. San Gabriel and reserved `test_data` are not used in this pass. The
> historical Module 2 split/frozen results below remain unchanged. The new optional
> closed ruled-grid backend uses existing OCR and visible cells, not PP-Structure
> models. See the root README and `benchmark_hardening_plan.md` for current commands
> and scope. Full-project/independent accuracy gates remain unmet.
> The fresh 20-crop Oaks v2 run completed without timeout/backend failure in 691.44
> seconds: 13/22 target matches, no extras, all 13 native targets recovered but no
> accepted OCR target facts (nine remain unresolved). Implementation completion
> is not OCR accuracy readiness; see `benchmark_hardening_results_2026_10_09.md`.

## 1. Goal and boundary

The core TRACE-C input is one confirmed geotechnical report and one confirmed structural report for the same project. The existing folder classifier remains an optional fallback that must resolve exactly one document per role before extraction begins.

The OCR engine will recover traceable text from those two construction documents when reliable native PDF text is unavailable or incomplete. It must support narrative reports,
structural notes, schedules, title blocks, plan annotations, sections, and details.

OCR is not the semantic evidence extractor. It reports what text was observed, where
it was observed, how it was obtained, and how confident the engine was. A later stage
turns grounded OCR text into evidence candidates and validated evidence.

The engine is successful only when an extracted value can be traced back to a page
polygon and independently reviewed.

## 2. Non-negotiable design rules

1. Prefer reliable native PDF text; do not OCR every page.
2. Preserve the original PDF and its coordinate system.
3. Store text polygons, confidence, engine, version, render settings, and page source.
4. Never manufacture missing text or engineering values.
5. Treat low confidence and engine disagreement as reasons to abstain or request review.
6. Keep OCR, candidate retrieval, semantic extraction, and compliance checking separate.
7. Make outputs deterministic and machine-readable.
8. Preserve document versions while suppressing byte-identical duplicates.
9. Evaluate numeric values, units, and engineering symbols separately from general prose.
10. Preserve historical frozen splits/results. Oaks is exposed and may be used only
    for authorized regression development; reserve a new untouched project for blind
    testing. Do not inspect or run user-reserved `test_data` without authorization.

## 3. Target document difficulties

- Large 24-by-36-inch and 30-by-42-inch drawing sheets.
- Small annotation fonts lost when a whole sheet is downscaled.
- Horizontal, vertical, rotated, skewed, or outlined text.
- Text intersecting leaders, grids, dimensions, hatching, and drawing geometry.
- Raster scans, mixed vector/raster pages, and vector glyphs converted to outlines.
- General notes, structural schedules, revision tables, and title blocks.
- Engineering notation such as `#5 @ 12" O.C.`, `f'c = 4,000 psi`, elevations,
  feet/inch marks, section references, and sheet identifiers.
- Similar characters such as `0/O`, `1/I/l`, `5/S`, and punctuation used as units.

## 4. Intended processing flow

The [complete visual workflow](../diagrams/ocr_engine_workflow.svg) shows all ten
modules, current implementation status, and the separate evaluation loop.
The [diagram guide](../diagrams/README.md) explains the branches and provides
editable sources. Modules 9–10 shown there are planned functionality, not implemented
features. Update the diagram when module status or routing changes.

```text
PDF ingestion and duplicate control
        |
        v
Native-text quality assessment
        |
        +---- reliable ----> normalized native text tokens
        |
        +---- unreliable --> page rendering
                               |
                               v
                      page and region analysis
                               |
                 +-------------+-------------+
                 |             |             |
                 v             v             v
              notes         tables       plans/details
                 |             |             |
                 +------ OCR backends --------+
                               |
                               v
                 coordinate normalization
                               |
                               v
                    tile/engine deduplication
                               |
                               v
                    OCR quality assessment
                               |
                 +-------------+-------------+
                 |                           |
              accepted                 review/abstain
                 |                           |
                 +-------------+-------------+
                               |
                               v
                  traceable OCR page artifact
                               |
                               v
                 evidence candidate retrieval
                               |
                               v
              constrained semantic extraction
                               |
                               v
                    evidence validation
```

## 5. Modules and implementation order

### Module 1 — Engine-neutral OCR contracts and selection policy

Status: **COMPLETE**

Create typed representations for:

- Page context and OCR request.
- OCR tokens/lines with PDF-space polygons.
- Engine identity and render metadata.
- Page-level OCR result, warnings, and errors.
- Native-text quality signals and an auditable OCR decision.
- Deterministic token identifiers and JSON serialization.

Keep the existing Tesseract interface operational during migration.

Completion gate:

- Unit tests cover validation, deterministic identifiers, serialization, and selection.
- No existing extractor tests regress.

### Module 2 — Reproducible OCR-quality benchmark corpus

Status: **COMPLETE — STRICT READINESS VALIDATION PASSED**

Build a no-copy benchmark from confirmed geotechnical/structural report pairs. Keep
OCR evaluation separate from engineering evidence validation. The benchmark contains:

- Native-text controls with deterministic automatic text/polygon references.
- OCR-required image or outlined-text pages recorded as unscored challenges.
- Whole-project isolation: San Gabriel development and Oaks holdout.
- Source hashes, page dimensions, rotation, selection reasons, roles, and content tags.

No production professional must label every page. Automatic native references test OCR
mechanics. Image-only challenges remain honestly unscored until later independent
references exist; they are never marked empty merely to pass validation. Engineering
meaning and cross-document correctness are evaluated after semantic extraction exists.

Controlled engineering notation fixtures live only under `tests/fixtures/ocr/`. They are unit-test inputs, are not part of this real-document benchmark, and must never enter evidence or comparison outputs.

Completion gate:

- Every page comes from exactly one confirmed two-report pair.
- Every native control has nonempty text and valid page-space polygons.
- Image-only pages are explicitly marked `UNSCORED_CHALLENGE`.
- Entire projects are isolated between development and holdout.
- Deterministic regeneration and `--require-ready` validation pass without warnings.

### Module 3 — High-resolution rendering and coordinate transforms

Status: **COMPLETE — DEVELOPMENT RENDER SMOKE TEST PASSED**

Implement deterministic PDF rendering with:

- Configurable DPI, initially 300 and 400.
- Exact image-pixel to PDF-point transforms.
- Page rotation handling.
- Render metadata and stable cache keys.
- Blank-page and usable-image checks.

Completion gate:

- Point and polygon round trips stay within `1e-9` PDF points in automated tests.
- Source SHA-256 values are identical before and after rendering.
- 300/400-DPI dimensions, all cardinal page rotations, blank-page detection, the
  pixel guard, stable cache reuse, and benchmark split selection are covered by tests.
- All four San Gabriel development benchmark pages render at 300 DPI and a repeat
  run validates four cache hits. The Oaks holdout is not used for this smoke test.

Implementation notes:

- `src/ocr/rendering.py` owns immutable render settings, rotated-page coordinate
  transforms, source and image hashing, usability checks, atomic PNG/JSON writes,
  and cache validation.
- `src/ocr/render_pages.py` renders direct PDFs or Module 2 manifest pages. Benchmark
  mode defaults to `DEVELOPMENT`, verifies source hashes and rotations, and requires
  an explicit choice to render `HOLDOUT` or `ALL`.
- Render metadata uses actual raster dimensions to account for fractional pixel
  rounding. PDF-space coordinates are `ROTATED_PAGE_POINTS`, matching Module 2.
- Whole-page rendering is guarded at 160 million pixels by default. This is an
  explicit safety stop, not silent downscaling; Module 5 will add large-sheet tiling.

### Module 4 — PaddleOCR primary backend

Status: **COMPLETE — DEVELOPMENT BACKEND AND REPRODUCIBILITY GATES PASSED**

Add PaddleOCR as an optional backend. Capture text, recognition confidence, detection
confidence, quadrilateral polygons, orientation, model name, and model version.
Dependencies must remain optional so the baseline can run without PaddleOCR.

Completion gate:

- Backend failure is isolated to the affected page. Automated tests cover predictor
  failure and render-load failure without discarding successful pages.
- Results conform to Module 1 contracts. Tests cover geometry conversion, confidence,
  orientation, malformed-result isolation, blank-page abstention, and model identity.
- Benchmark output is reproducible from a recorded configuration. Two real runs of
  one San Gabriel geotechnical development page produced byte-identical page, token,
  and run artifacts.

Implementation and verification notes:

- `src/ocr/paddle_backend.py` provides a lazy optional PaddleOCR 3.x adapter;
  `src/ocr/run_paddleocr.py` consumes Module 3 manifests and writes deterministic
  page, token, and run records.
- The optional runtime is pinned separately in `requirements-ocr.txt`: PaddleOCR
  3.7.0, PaddlePaddle 3.3.1, and PaddleX 3.7.2. Exact configured model names and
  model-directory SHA-256 hashes are recorded in every run summary.
- The frozen models are `PP-OCRv6_medium_det`, `PP-OCRv6_medium_rec`, and
  `PP-LCNet_x1_0_textline_ori`. CPU MKLDNN is disabled by default because its tested
  PaddlePaddle 3.3.1 path failed upstream; the plain CPU path passed.
- PaddleOCR's combined result omitted detector confidence in the tested runtime.
  TRACE-C therefore uses the official text detector for a second pass and matches
  real detection scores to recognition polygons. It warns and marks the page
  `PARTIAL` rather than fabricating a missing score.
- A real San Gabriel geotechnical development page completed with 110 tokens; all
  tokens retained recognition confidence, detection confidence, orientation, and
  page-space polygons. The Oaks holdout was not accessed.
- A bounded whole-page attempt on a 12,600-by-9,000-pixel San Gabriel structural
  render did not finish within a practical CPU smoke-test window and was stopped
  without claiming a result. This establishes the need for Module 5 tiling; it does
  not weaken the report-page backend gate above.
- This gate verifies backend mechanics and repeatability, not OCR accuracy. Whole-page
  large-sheet processing remains a compatibility smoke test; Module 5 is responsible
  for tiled small-annotation recall.

### Module 5 — Large-sheet tiling and overlap deduplication

Status: **COMPLETE — CONTROLLED GATES AND REAL STRUCTURAL-TILE SMOKE PASSED**

Render large sheets at high resolution, split them into overlapping tiles, OCR each
tile, transform polygons to page coordinates, and merge duplicate detections using
polygon overlap plus normalized text similarity.

Completion gate:

- A controlled scale-sensitive regression recovers annotation text from tiles after
  the same predictor abstains on the whole page.
- No duplicate token IDs remain after tile merging; uniqueness is enforced in code
  and tested.
- Controlled overlapping-border detections are retained exactly once. Identical text
  in separate page locations and different text in the same area are not merged.

Implementation and verification notes:

- `src/ocr/tiling.py` creates evenly distributed overlapping windows, cached PNG
  crops, per-tile hashes and offsets, convex-quadrilateral overlap measurements,
  normalized text similarity, and deterministic union/deduplication.
- `src/ocr/paddle_backend.py` accepts a verified tile crop and translates its local
  polygons through the original Module 3 transform. Every pre-merge token retains
  its source `tile_id`.
- `src/ocr/run_tiled_paddleocr.py` isolates page failures, skips exact blank tiles,
  reports per-tile console progress, records tile/page/model provenance, and emits
  deterministic page, token, tile, and run artifacts.
- Cold and warm tile-cache runs produce byte-identical final artifacts. A corrupted
  cached tile is detected by hash and regenerated.
- The 12,600-by-9,000-pixel San Gabriel structural development render produced 35
  deterministic tiles; a repeat pass verified 35/35 cached hashes. The Oaks holdout
  was not accessed.
- One real dense structural title-block tile completed with 16 tokens, all carrying
  recognition confidence, detection confidence, orientation, page coordinates, and
  tile provenance, with no warnings. Its adjacent tile produced 17 tokens; that pair
  contained no shared overlap detection, so real duplicate removal is not claimed.
- A full real 35-tile CPU OCR attempt was stopped after an extended bounded run. One
  dense tile required roughly 90 seconds because confidence preservation performs a
  second detector pass. Full-sheet runtime and non-resumable inference are documented
  operational limitations; they are not disguised as accuracy results.

### Module 6 — Region-aware document processing

Status: **COMPLETE — CONTROLLED TABLE GATE AND REAL REGION SMOKE PASSED**

Detect and route:

- General-note blocks.
- Structural schedules and tables.
- Title/revision blocks.
- Plan, detail, and section regions.

Use PP-StructureV3 selectively for tables and text-dense document regions. Do not
assume its generic layout labels understand structural drawing semantics.

Completion gate:

- Region type, stable region ID, and page-space region polygon are retained in every
  derived token. Controlled tests cover all four structural region types and generic
  PP-StructureV3 label mapping.
- Table cells retain zero-based row/column coordinates, row/column spans, cell and
  table IDs, page polygons, document/page provenance, and linked OCR token IDs.

Implementation and verification notes:

- `src/ocr/regions.py` owns the engineering-aware region vocabulary, deterministic
  token clustering, routing policy, stable IDs, and hash-validated region crops.
  Structural keyword rules are gated by document type so geotechnical prose mentioning
  a table or plan is not treated as a structural schedule or drawing region.
- `src/ocr/pp_structure_backend.py` is a lazy PP-StructureV3 3.x adapter with explicit
  model names and CPU settings. It preserves generic layout labels as source metadata
  but never treats those labels as engineering truth.
- Only `TABLE_OR_SCHEDULE` regions are sent through the expensive structure pipeline.
  Formula, chart, seal, document-unwarping, and general region-detection features are
  disabled for this selective path.
- HTML table structure supplies row, column, `rowspan`, and `colspan`; official cell
  boxes supply geometry; and table OCR supplies text and recognition confidence.
  Missing or misaligned scores cause warnings and abstention rather than fabricated
  tokens.
- `src/ocr/run_region_processing.py` consumes Module 4/5 page-result JSONL and writes
  deterministic page, region, region-token, table-cell, and run artifacts. Upstream
  failure/review states are preserved, and an unprocessed routed table is `PARTIAL`.
- A real San Gabriel structural title-area smoke classified all 16 tokens with region
  polygons: 13 as title/revision content and three as a general-note heading. A real
  geotechnical page retained all 110 tokens as ordinary report text after a discovered
  structural-keyword false positive was corrected. Oaks was not accessed.
- Row/column extraction and PP-StructureV3 schema conversion pass controlled tests
  modeled on the official 3.7 result contract. The large PP-StructureV3 model stack
  has not yet been run on a real structural schedule, so table accuracy is not claimed.

### Module 7 — Secondary OCR and disagreement handling

Status: **COMPLETE — CONTROLLED SAFETY GATE AND REAL DOCTR REGION CHECKS PASSED**

Add docTR as an optional secondary backend for low-confidence or high-value regions.
Compare normalized tokens and explicitly record agreement, disagreement, and chosen
review action. Tesseract remains a lightweight fallback/control.

Completion gate:

- Conflicting numerical readings are never silently resolved.
- Low-confidence critical values are routed to review.

Implementation notes:

- `secondary_backend.py` verifies crop hashes, dimensions, render/page/region identity,
  and pixel-to-page transforms before either optional secondary engine runs.
- `doctr_backend.py` lazily loads pinned docTR 1.1.0, records package versions and a
  SHA-256 of the actual loaded model state, and preserves word quadrilaterals, real
  recognition scores, detector scores when available, and crop orientation.
- `tesseract_backend.py` provides an optional TSV control with actual word recognition
  scores, a subprocess timeout, and binary/trained-data hashes. It invents no detection
  score. The baseline's legacy Tesseract adapter remains available.
- `disagreement.py` selects low-confidence or high-value regions and aligns opposite
  engines spatially, including line-to-word comparisons. Only case and whitespace are
  normalized. Numerical/unit/punctuation conflicts always request review; exact
  low-confidence critical agreement also requests review. Failed checks abstain.
- `run_secondary_ocr.py` consumes Module 6 artifacts without modifying them, isolates
  region failures, protects holdout before inference, and produces separate hypotheses,
  comparisons, per-primary-token decisions, attempt logs, and reproducible run metadata.
  Tesseract fallback runs only after failure/no text, and cannot vote away disagreement.
- Default thresholds 0.90/0.95 are conservative development settings. Calibration
  remains in Module 10. `KEEP_PRIMARY` records retained OCR hypotheses, not accepted
  semantic engineering evidence. Unchecked tokens are explicitly recorded.
- Real San Gabriel docTR checks cover a geotechnical identifier region and an existing
  structural title-area crop. Tesseract runtime inference was unavailable on this
  machine; its TSV conversion and fallback mechanics are covered by controlled tests.
  Oaks was not used for secondary inference.
- The identifier check preserved seven secondary words and routed both an extra-dash
  conflict and low-confidence exact agreement to review. The structural title check
  preserved 28 words, retained three primary reading groups, and requested review for
  ten groups including scale/sheet-reference conflicts. Two repeated real identifier
  runs produced byte-identical artifacts. These bounded checks establish runtime and
  provenance behavior; whole-document accuracy is still evaluated in Module 10.

### Module 8 — Pipeline integration and OCR artifact outputs

Status: **COMPLETE — CONTROLLED INTEGRATION GATES AND BOUNDED REAL PAIR RUN PASSED**

Implementation approach (2026-10-05): opt-in integrated PaddleOCR processing on a
confirmed pair, reusing Modules 3–7 rather than replacing them. Preserve the existing
native-only and legacy Tesseract commands. Reliable native tokens carry null OCR
confidence (embedded text has no measured OCR score), and all integrated geometry
uses rotated-page PDF points. Keep primary and secondary hypotheses separate;
review/abstain readings cannot supply comparison value hints. Protect benchmark
holdout documents by source hash before rendering/inference. Bounded explicit page
selection must record skipped OCR-required pages rather than implying completeness.
Modules 9–10 and VLM reasoning remain out of scope.

Real integration finding: native glyph boxes can cross a displayed page edge.
Retain their original bounds in `native_unclipped_polygon_pdf`, clip only the
visible polygon, and request token-level review; never discard the entire page.

Integrate structured OCR results with the existing page inventory and candidate
extractor. Produce dedicated outputs such as:

- `ocr_page_inventory.csv`
- `ocr_tokens.jsonl`
- `ocr_review_queue.jsonl`
- `ocr_run_summary.json`

Native and OCR tokens must expose a common downstream representation without losing
their distinct extraction methods.

Completion gate:

- Existing non-OCR runs remain compatible.
- OCR evidence coordinates point back to the correct PDF location.
- Partial failures do not corrupt completed outputs.

Implementation and verification notes:

- `src/ocr/integration.py` orchestrates a confirmed pair through native selection,
  rendering, whole-page/tiled PaddleOCR, regions/tables and optional secondary checks.
  `src/ocr/artifacts.py` exports common observations and baseline-rule candidates
  with token/polygon citations. `--ocr-engine paddle` enables this in the existing
  pair pipeline; native-only and legacy `--ocr` commands remain available.
- Common tokens distinguish primary, secondary and unreliable native fragments.
  Native confidence is null. No secondary hypothesis replaces primary text, table
  cells retain rows/columns/spans, and review/abstain candidates expose no comparison
  value hints. Comparison JSON preserves source-token citations and review states.
- 27 controlled Module 8 tests cover lazy native bypass, shared provenance, all-page
  inventory, rotation, source/hash validation, failed pages and dependencies, stage
  failures, strict failure publication, disagreements, confidence, native clipping,
  optional table cells, tile provenance, deterministic reruns, safe overwrites,
  explicit selection and whole-document holdout protection. The full 163-test suite
  passes. Strict benchmark readiness validation remains error/warning-free.
- A real San Gabriel pair run (`outputs/module8_san_gabriel_final/`) inventories all
  165 pages while forcing only geotechnical page 3 through primary and secondary OCR.
  It exports 14,774 observations and 581 rule candidates. The selected page retains
  110 primary tokens and 169 secondary words: 31 comparison groups KEEP_PRIMARY and
  66 REVIEW. Other OCR-required pages 2 and 29 are explicitly not selected; native
  edge labels on page 36 request review. Final page status is 161 SUCCEEDED and
  four REVIEW_REQUIRED, with no failed pages and no hidden completeness claim.
- Every exported token polygon was checked against its original displayed page;
  candidate/review IDs resolve to actual observations; input/output SHA-256 values
  match; and unresolved readings do not supply value hints. Optional dependencies
  remain isolated and the installed combined runtime passes `pip check`.
- The real run is bounded integration verification, not a whole-project OCR accuracy
  result. Structural tiling and table integration have controlled gates; full-sheet
  runtime, real table/Tesseract accuracy, threshold calibration and evidence metrics
  remain later evaluation work. Oaks was not used for OCR. Interrupted inference
  cannot resume, though render/tile/region caches can be reused safely.

### Module 9 — Grounded structural evidence extraction

Status: **COMPLETE — explicit-text grounding gates verified; spatial reasoning is not implemented**

Implementation decision: use deterministic, local, explicit-text rules first. Read
the hash-verified Module 8 artifacts without rerunning OCR. Both document roles
share one schema; literal values, units, qualifiers and token character spans are
retained. Unsafe OCR, ambiguous statements and unsupported spatial associations
abstain. No cloud/model inference or engineering compliance decision is introduced.
The existing candidate comparison inventory remains a separate retrieval artifact.
The shared record contract uses standard-library validation, consistent with the
current dependency-light OCR contracts; no new schema framework is required.

Extract normalized candidates for:

- Bearing pressure and foundation criteria.
- Footing width/embedment and elevations.
- Compaction.
- Site class and seismic parameters.
- Concrete strength.
- Reinforcement size and spacing.
- Slab/foundation notes.
- Sheet, detail, section, and revision references.

Rules or models may interpret OCR text, but every value must cite source token IDs.
A model-generated value absent from the cited source tokens is rejected.

Completion gate:

- Numeric value and unit grounding are exact.
- Ambiguous candidates abstain.
- Geotechnical and structural evidence use the same normalized schema.

Verified implementation (2026-10-05):

- `src/evidence/` implements explicit-text rules, the shared schema, token character
  spans/polygons, independent literal checks, extraction and verification CLIs.
  `--extract-evidence` integrates it after Module 8; standalone extraction reuses
  completed Module 8 artifacts without OCR/model calls.
- 25 controlled tests verify all listed evidence families, exact normalization,
  ambiguous/conditional/negated statements, missing units, invented values/units,
  unsafe OCR, cross-line/cell associations, source/artifact tampering, deterministic
  output, protected holdout and safe overwrite behavior. The full suite passes
  188 tests. Test fixtures never enter production output or the real benchmark.
- The existing bounded San Gabriel run yields 648 records: 81 FOUND and 567 ABSTAIN.
  Eleven FOUND records are numeric/category observations, two are quoted foundation
  notes and 68 are explicit references. Every FOUND value/unit and citation passes
  the verification CLI. Repeated extraction is byte-identical. No Oaks inference or
  evidence extraction was performed.
- FOUND means literal source support, not correct OCR, resolved engineering scope,
  applicability or professional approval. Unsupported baseline topics remain
  abstentions. The review queue preserves all unresolved records. Missing table
  associations, architectural marks/fractions, signed/mixed dimensions and drawing
  geometry are intentionally unsupported rather than guessed. No VLM/cloud call,
  cross-document compliance judgment or Module 10 calibration is implemented.

### Module 10 — Evaluation, calibration, and hardening

Status: **IMPLEMENTED IN PART — evaluation tooling available; completion/calibration gates NOT MET**

Implementation decision (2026-10-05): evaluate only against genuine automatic
native-text controls; the ten OCR-only challenges remain explicitly unscored.
Add reusable geometry/text/critical-sequence metrics, confidence/abstention
diagnostics and a frozen, hash-bound evaluation policy. Compare installed local
backends on deterministic reference-localized crops from both projects, with
development evaluated before holdout and no post-holdout tuning. Crop-localized
results are not whole-page detection recall. Missing Tesseract, absent independent
evidence truth and insufficient calibration samples must remain visible blockers,
not fabricated reference cases or passing accuracy gates. Cloud OCR is not enabled.

Measure:

- Text detection recall and polygon overlap.
- Character and word error rates.
- Numeric exact-match accuracy.
- Unit and engineering-symbol accuracy.
- Evidence candidate recall/precision.
- OCR confidence calibration and abstention quality.
- Runtime and memory by page type.

Compare Tesseract, PaddleOCR, docTR, and—if permitted—a small cloud OCR benchmark.
Test on both projects and a project-level holdout.

Completion gate:

- Thresholds are chosen from measured results.
- Failure cases are documented.
- The engine reports what it cannot read reliably.

Implemented checks:

- `src/evaluation/` provides character/word edit distance, exact ordered critical
  sequences, convex-polygon overlap, explicit-support aggregate metrics, confidence
  diagnostics and development-only threshold scans. A frozen evaluation runner
  compares installed PaddleOCR/docTR/Tesseract backends on deterministic native
  control crops. Settings/code/reference hashes and actual model provenance bind
  the completed development freeze to the holdout evaluation.
- Page rendering failures and four-million-pixel crop-budget limits are visible;
  successful attempts survive interruptions. Missing backends and references are
  never scored as successes. The final report is written last. Cloud OCR is disabled.
- `src/evidence/evaluate_evidence.py` supplies independently referenced, scoped,
  one-to-one evidence precision/recall. It rejects unverified/sparse reference
  declarations. No production reference cases have been fabricated. Module 9 now
  permits explicitly flagged final holdout evaluation, retaining that authorization
  in its summary; development defaults still protect original holdout hashes.
- Controlled tests cover metric exactness, empty support, high-confidence errors,
  abstention denominators, one-to-one evidence matching, freeze/settings/reference/
  model tampering and failure isolation. The full suite passes 220 tests.

Remaining completion blockers: ten OCR-only pages have no reference transcription;
the four available native controls do not provide independent engineering evidence
truth or full-page detection evaluation. Calibration support is insufficient, so
no production threshold was changed. Real bounded development/holdout findings and
failure cases are documented in `ocr_evaluation_findings.md`. These limitations
prevent a truthful claim that Module 10's stated acceptance gates have passed.

Measured runs: San Gabriel scores 11 controls per installed reader plus one budget
omission; Oaks scores 15 PaddleOCR and 14 docTR controls plus one visible docTR
negative-stride runtime failure. Tesseract is unavailable. Numeric-sequence exact
matches are 7/8 (Paddle) and 4/8 (docTR) on development, 7/12 and 6/12 on holdout.
These crop diagnostics include TOC numbering and cannot establish engineering
evidence accuracy. Settings/code/reference/model hashes remained frozen across
both runs. Oaks is now exposed; later changes need a new untouched project for a
fresh blind test. No threshold or backend behavior was changed after holdout.

## 6. Initial dataset observations

San Gabriel:

- 27 pages previously required OCR before fallback was enabled.
- It contains geotechnical reports, drawing sets, addenda, schedules, and mixed scans.

Oaks:

- The confirmed Oaks structural report has eight zero-native-text pages, pages 20–27. The duplicate addendum copy is excluded from the benchmark.
- Those pages contain substantial vector drawing geometry with text represented as
  outlines, making them important render-and-OCR tests.
- The three-page `Addendums/Q&A.pdf` has no native text and is currently routed to
  review; it is an image-based OCR and post-OCR classification target.
- One plan PDF is byte-identical to the addendum plan set and is now excluded from
  repeated processing while remaining traceable in the manifest.

## 7. Evaluation policy

General OCR accuracy alone is not sufficient. A reading of `8,000 psf` instead of
`3,000 psf` can have low character error but unacceptable engineering impact.
Critical metrics therefore prioritize:

1. Exact numerical value.
2. Exact unit and qualifier.
3. Correct evidence type.
4. Correct page/sheet.
5. Source polygon accuracy.
6. Calibrated confidence or abstention.

No test page may be counted twice because the same PDF exists under two filenames.

### Preliminary acceptance gates

These are project safety targets, not a claim that any OCR engine can be literally
perfect. They may be tightened after measuring the first development results, but
they must not be relaxed merely to make a model pass.

- 100% exact match for accepted critical numeric values on the holdout set.
- 100% exact match for the unit and qualifier attached to an accepted critical value.
- No silently accepted disagreement between OCR engines on a critical value.
- At least 98% recall for labeled critical evidence; missed cases remain reviewable.
- At least 99% precision for automatically accepted evidence candidates.
- Every accepted token retains the correct page and a reviewable source polygon.
- Low-confidence, conflicting, or ungrounded readings abstain instead of guessing.
- Development tuning never uses holdout reference content.

## 8. Current implementation checkpoint

Module 1 was completed with engine-neutral contracts, deterministic token IDs,
validation, JSON serialization, and an auditable native-text selection policy.
Module 2 uses the confirmed two-report contract and passes strict readiness
validation. Its 14-page source corpus contains four automatic native-text controls
and ten explicit OCR challenges. San Gabriel is development data and Oaks is a
whole-project holdout. Human engineering labeling is intentionally outside this
OCR-mechanics benchmark. Module 3 now provides deterministic 300/400-DPI rendering,
rotated-page transforms, validated caching, blank-page checks, and memory guards.
Module 4 now provides the optional pinned PaddleOCR backend, full token provenance,
page-level failure isolation, real detector confidence, and byte-reproducible outputs
on the San Gabriel development page. Module 5 now provides deterministic overlapping
tiles, exact tile-to-page transforms, conservative duplicate merging, unique final
token IDs, and real structural-tile validation. Module 6 now provides engineering-aware
region routing, per-token region polygons, selective PP-StructureV3 table processing,
and structured table-cell provenance. Module 7 now provides optional secondary OCR,
spatial engine comparison, and explicit review/abstention decisions. Module 8 joins
the confirmed-pair workflow, preserves native/primary/secondary provenance, writes
common OCR artifacts and cited rule candidates, and passes controlled and bounded
real integration gates. Module 9 adds a shared normalized evidence schema, explicit
text extraction, exact decimal/unit grounding, citation verification and review
artifacts, with controlled and real San Gabriel grounding gates. Module 10 is now
authorized and has measured-evaluation tooling and explicit fail-closed reporting;
its accuracy/calibration completion gates remain unmet. Do not proceed to later
milestones or claim production readiness without resolving the documented gaps.
Later modules must not be marked complete until
their completion gate is tested. If implementation findings require changing this
plan, the reason and effect must be recorded here before changing the architecture.
