# Phase 0 — structural extraction architecture baseline

Audit date: 2026-10-10 (Asia/Karachi). Decision: **GO for owner-reviewed Phase 1 diagnostic instrumentation; NO-GO for extraction-readiness claims, threshold relaxation, cloud inference, or implementation beyond Phase 0.**

This report records the current checkout, an offline regression run, and deterministic replay of existing Oaks structural crop observations. It does not report new OCR inference or independent blind accuracy. Only this report was created. Application code, dependencies, tests, frozen references, existing generated artifacts, Git history, branch and HEAD were left unchanged.

## 1. Checkout, authorization and inspection scope

| Item | Audited baseline |
| --- | --- |
| Source root | `/mnt/data2/Documents/FYP/TRACE-C` |
| Branch | `main` |
| HEAD | `caf5649064ac99c849bea174e652046cd9d134c3` |
| HEAD subject | `test(ocr): validate structural-only safeguards and Oaks extraction limits` |
| Initial worktree | Only `?? REFACTOR_PLAN.md`; no tracked modifications |
| Exception | Owner explicitly authorized preserving the untracked plan and continuing Phase 0 on unchanged main/HEAD |
| Plan SHA-256 | `21beeb4ad28de81104c532cefd9d176bf479d9c6c4c928a3d9c648caae8498ee` |
| New deliverable | `docs/refactor/PHASE_0_BASELINE.md`, uncommitted |
| Other pre-existing changes | None reported by repeated `git status --porcelain=v1` checks |
| Local instructions | No `AGENTS.md` found in repository/non-cache project search |

Read the complete refactor plan, README, project context, structural-only guide and October 10 validation report. Inspected structural ingestion/orchestration, native selection and candidate retrieval, rendering/transforms, tiled inference, region/table contracts, disagreement decisions, checkpoints, artifact exports, semantic collection, continuations, proposals, grounding, schema validation and crop scoring. Inspected relevant structural-only/checkpoint tests and source definitions for the optional OCR adapters. All compatibility paths listed in plan §1 exist. No path replacement or stale-path plan edit is needed.

Source takes precedence over historical instructions in `project_context.md`; its old single-script layout and earlier San Gabriel development direction are superseded by current structural-only scope. No San Gabriel source or reserved `test_data` was inspected. Synthetic tests labelled HOLDOUT use temporary artificial PDFs; they do not open the reserved corpus. Existing ignored Oaks outputs were read, not regenerated. The original Oaks structural PDF was hashed solely to verify saved source identity; no new real-PDF extraction was run.

No branch, commit, dependency installation, credentials, cloud call, model download, output regeneration or reference modification occurred. Implementation branches/rollback commits remain a later approval decision, overridden here by the owner's instruction to preserve main and HEAD.

## 2. Offline regression and environment baseline

The literal requested command `PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -q` could not start: shell exit 127, `python: command not found`. The documented existing virtual environment was available:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

Result: **333 tests, 13.213 seconds, OK, exit 0**, with no failures/skips reported. Temporary outputs used by tests stay in their temporary directories. Bytecode writes were disabled. This suite includes standalone native layer validation, rejection of geotechnical guidance/selectors in structural-only mode, review-only proposal separation, rehashed proposal tampering, canonical confirmed-subset validation, rendering/coordinate guards, disagreement handling and page/secondary checkpoint integrity. Passing controlled tests establishes regression mechanics, not real-document OCR quality.

`projenv/bin/python -m pip check` returned **No broken requirements found**, exit 0. It warned that the user's pip cache was unwritable and disabled that cache; no dependency was installed. `git diff --check` passed with no tracked changes.

| Environment component | Current installed version |
| --- | --- |
| Python | 3.12.3, GCC 13.3.0 |
| Host | Linux 7.0.0-38-generic x86_64, glibc 2.39 |
| PyMuPDF | 1.28.2 |
| PaddleOCR / PaddlePaddle / PaddleX | 3.7.0 / 3.3.1 / 3.7.2 |
| docTR | 1.1.0 |
| torch / torchvision | 2.8.0+cpu / 0.23.0+cpu |
| Pydantic | 2.13.5 (already installed transitively; not a base requirement) |
| google-genai | Not installed; expected for offline baseline |

Base `requirements.txt` requires only `pymupdf>=1.24,<2`. The two optional OCR requirements files pin the versions above. Four logical CPUs and approximately 15 GiB of host RAM were observed; these are host observations, not guaranteed sandbox allocation. The presence of optional packages does not prove all model weights or PP-Structure inference are usable. No real OCR adapter initialization, Tesseract inference, PP-Structure model run or GPU check was performed in Phase 0.

## 3. Current control and data flow

```mermaid
flowchart TD
  A[One structural PDF and project ID] --> B[create_structural_input: source SHA-256 and StructuralInput]
  B --> C[run_structural: IntegratedOCRConfig, geotechnical_guided false]
  C --> D[run_pair_ocr: validate identity, selectors and checkpoint binding]
  D --> E[Per-page NativeTextSignals and decide_ocr]
  E --> F[Reliable native blocks: native_tokens]
  E --> G[Unreliable selected page: render_pdf_page]
  E --> H[Skipped or deferred content: page review]
  G --> I[Paddle page OCR or run_tiled_manifest]
  I --> J[Region analysis and optional ruled or PP-Structure cells]
  J --> K[Secondary region OCR, alignment and reading decisions]
  F --> L[write_artifacts: page inventory, immutable readings and candidates]
  K --> L
  H --> L
  L --> M[load_run verifies input and source hashes]
  M --> N[collect_evidence: cells, rules, guarded continuations and references]
  N --> O[verify_claim and schema validation]
  O --> P[Normalized evidence and exact confirmed FOUND subset]
  O --> Q[Review queue and unverified proposals]
  P --> R[Structural summary: comparison_performed false]
  Q --> R
```

Important actual behavior:

- `run_structural()` accepts one PDF, rejects nonempty destinations, defaults to 300 DPI, docTR secondary and ruled tables, and invokes the shared `run_pair_ocr()` without a placeholder geotechnical document. Explicit page selectors force/bound expensive OCR; other reliable native pages still run, while omitted OCR-required pages remain reviewable.
- Selection is **page-first**. `NativeTextSignals.from_page()` samples embedded image/text coverage on a 32×32 grid and records uncovered image boxes. Dispersed small images can be deferred; a sufficiently large unread region requests page OCR. This is neither full region routing nor proof that vector/outlined content is covered.
- When page OCR is selected, available native fragments are retained as `NATIVE_FALLBACK`/`REVIEW`. They are not simultaneously authoritative native claims. Region analysis happens after primary OCR, so it cannot currently avoid initial full-sheet OCR by itself.
- Longest page side of at least 1,440 points selects tiling. Tile rasters are cached, but inference results accumulate in memory. Integration writes `.tiles.jsonl` only after `run_tiled_manifest()` returns. Page checkpoints and secondary-region checkpoints exist; in-flight tile inference has no durable resume boundary.
- `OCRToken` preserves original text/polygon, engine/model/version, primary or secondary provenance, confidence, line/region/tile identity, table coordinates/spans and seam warnings. Native confidence is null. Common serialized records add project, role, source SHA-256/path, coordinate frame and reading action.
- `candidates_from_tokens()` reuses baseline regex concepts and groups by engine, region, line or token, and cell. Review readings remain inspectable candidates but do not get trusted value hints. `collect_evidence()` adds verified cells, guarded continuations and a reference scan, then validates every record.
- `extract_candidate()` stops at unsafe readings before semantic interpretation. `build_proposals()` can interpret the same primary reading despite REVIEW, but emits only `PROPOSED_UNVERIFIED`, never comparison-ready or engineering-verified. Neighboring fragments are context-only.
- `load_run()` verifies upstream file hashes, source PDFs, role/project/page identities, token uniqueness and page geometry. `verify_claim()` reconstructs ordered citations and reruns semantic rules or canonical table construction. `validate_run()` also checks output hashes, reconstructed proposals, review queue and exact confirmed subset.

All coordinate contracts use **`ROTATED_PAGE_POINTS`**: displayed-page top-left origin, x right/y down. Crop/tile pixels must map back through actual raster dimensions and offsets; arbitrary unrotated PDF coordinates cannot be mixed into this contract. Character offsets refer to whitespace-normalized token text; token polygons do not locate individual characters.

Existing stable outputs to preserve: `page_inventory.csv`, `evidence_candidates.jsonl`, `ocr_page_inventory.csv`, `ocr_tokens.jsonl`, `ocr_review_queue.jsonl`, `ocr_run_summary.json`, the normalized canonical/review/summary JSONL/JSON files, `evidence_proposals.jsonl`, `confirmed_evidence.jsonl`, and `structural_extraction_summary.json`. The historical summary field named `pair` legitimately carries a `StructuralInput` in `TRACE_C_STRUCTURAL_OCR_V1`; do not rename it casually.

## 4. Preserve/adapt/replace matrix and source-root map

Paths below are relative to the source root above. Adaptations are proposals for separately approved phases; no implementations were made.

| Boundary and exact entry points | Decision | Required direction |
| --- | --- | --- |
| `src/pipeline/run_structural.py`: `run_structural`, `main` | Preserve, later extend additively | Keep one structural PDF, existing flags/defaults/layers and no comparison; later add diagnostics and explicitly gated visual options |
| `src/pipeline/run_pipeline.py`; `src/comparison/` | Preserve unchanged | Paired workflow and comparison inventory remain outside extraction-only migration |
| `src/ingestion/document_pair.py`: `StructuralInput`, `PairDocument`, `create_structural_input`, `_pair_document` | Preserve | Stable hash identity and real single-document semantics |
| `src/extraction/baseline_candidate_extractor.py`: `matching_concepts`, `extract_values`, `detect_sheet`, `process_pdf` | Preserve | High-precision native retrieval remains available; separate broad discovery adapter later |
| `src/ocr/selection.py`: `NativeTextSignals.from_page`, `decide_ocr` | Adapt later | Add profiler/region decisions while keeping current page policy as compatibility mode |
| `src/ocr/integration.py`: `IntegratedOCRConfig`, `run_pair_ocr` | Adapt minimally | Phase 1 instrumentation around existing stages; later structural-specific routing through thin orchestration |
| `src/ocr/models.py`: `OCRToken`, `OCRPageContext`, `OCRPageResult` | Preserve v1 | New observation kinds use an envelope/sidecar; visual anchors must not impersonate OCRToken |
| `src/ocr/rendering.py`: `PageCoordinateTransform`, `render_pdf_page`; `src/ocr/regions.py`: `crop_region` | Preserve | Reuse hash checks, pixel budgets and coordinate mapping; add explicit crop resize transform later |
| `src/ocr/tiling.py`: `build_tiles`, `TileMetadata`, `deduplicate_tokens`; `src/ocr/run_tiled_paddleocr.py`: `run_tiled_manifest` | Preserve geometry, adapt persistence | Persist each result atomically before merge; retain deterministic seam rereads and token deduplication |
| `src/ocr/checkpoints.py`: `Checkpoints.binding/load/save` | Preserve and extend | Bind tile results to source/render/config/code/runtime/weights, reject tampering and incompatible resumes |
| `src/ocr/paddle_backend.py`: `PaddleOCRBackend.process_page/process_tile`; `src/ocr/doctr_backend.py`: `DocTRBackend.process_region` | Preserve | Independent readers and adapter provenance remain baseline |
| `src/ocr/disagreement.py`: `confidence_sufficient`, `compare_region_tokens`, `ComparisonConfig` | Preserve gates | Record detailed comparison reasons; never globally convert REVIEW into KEEP_PRIMARY |
| `src/ocr/regions.py`: `analyze_regions`, `DocumentRegion`, `TableCell`; `src/ocr/run_region_processing.py`: `analyze_page_records`, `enrich_ruled_regions`, `enrich_table_regions` | Adapt later | Extend topology and explicit coverage; region grouping is already present, not a blank slate |
| `src/ocr/ruled_tables.py`: `assign_ruled_cells`; `src/ocr/table_annotations.py`: `checked_annotation_candidates`; `src/ocr/pp_structure_backend.py`: `PPStructureBackend.process_table_region` | Preserve baselines, adapt safely | Benchmark unassigned headers, wrapped footnotes and merged cells; PP-Structure remains optional |
| `src/ocr/artifacts.py`: `native_tokens`, `token_record`, `candidates_from_tokens`, `write_artifacts` | Preserve serialization | Emit new diagnostics separately and hash-bind them without replacing existing files |
| `src/evidence/rules.py`: `RULES`, `observations`, `normalize_value`; `src/evidence/tables.py`: `header_spec`, `table_records`, `verify_table_claim` | Preserve | Deterministic rules and exact Decimal normalization remain canonical; add an independent discovery path later |
| `src/evidence/continuations.py`: `supported_ocr_continuation`, `continuation_candidates`; `src/evidence/completeness.py`: `requirement_audit` | Preserve checks, adapt assembly later | Complete subject/basis/conditions require supported checked joins; current OCR joins are already implemented |
| `src/evidence/proposals.py`: `build_proposals`; `src/evidence/grounding.py`: `cite`, `safety_reason`, `verify_claim` | Preserve | Visual proposal export must be separate until its own validator exists |
| `src/evidence/extract_evidence.py`: `load_run`, `collect_evidence`, `extract_run`; `src/evidence/schema.py`: `validate_record`; `src/evidence/validate_evidence.py`: `validate_run` | Preserve v1 | Do not insert new visual status or invented token citations into existing FOUND path |
| `src/evaluation/crop_benchmark.py`: `worker`, `score_case`, `run`; `src/evaluation/coverage.py`, metrics; `tests/`, frozen `benchmarks/` | Preserve | Instrument/reuse matching and coverage; fix reporting through additive selected-scope metrics, never truth edits |

**Replace now: nothing.** No second backend, queue, database, vector store or framework is warranted. New `src/structural/` modules would own profiling, diagnostic schemas, routing policy, discovery and relations, with optional `visual/` adapters. Existing services remain the execution/validation implementation. No frontend/database implementation was found in the tracked source map; adding one is outside this audit's purpose.

## 5. Frozen development results and replay evidence

Authoritative local diagnostic bundle: `outputs/benchmarks/oaks_structural_validation_20261010/`. Frozen inputs: `outputs/benchmarks/oaks_crops_v2/{manifest,references,freeze}.json`; versioned references: `benchmarks/diagnostic_crops/oaks_v2/source_checked_references.json`. The prepared and versioned reference JSON objects are equal; their byte hashes differ because serialization differs. Freeze hashes match the prepared files. This is not a changed-reference defect.

Read-only checks in this audit:

- All twelve selected result/checkpoint hashes match their recorded policy/result bindings. All 51 code hashes in the saved policy match current source.
- All twelve structural crop image hashes match saved job metadata. The Oaks structural source exists and matches SHA-256 `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af`.
- Rebuilt candidates and `collect_evidence()` from saved tokens reproduce **all twelve evidence lists exactly**. Rebuilt proposals total **89**. Recomputed selected-scope scores using `score_case()` match the diagnostic summary.
- Reconstructed primary/secondary comparisons for the three OCR-positive crops from saved immutable token polygons/text/confidence. This is deterministic comparison replay, not OCR model inference. Original comparison records are not persisted in crop result files; replay is explicitly labelled as such.

| Selected executed scope | Cases | Target facts | Matched | Missed | Scoped false positives | Correct cases |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native | 4 | 6 | 6 | 0 | 0 | 4 |
| OCR | 8 | 6 | 0 | 6 | 0 | 5 |
| Structural total | 12 | 12 | 6 | 6 | 0 | 9 |

Five OCR negatives correctly remain unresolved. Selected recall is 50%; accepted scoped precision is 100%, entirely from native positives. OCR precision is undefined with no accepted scoped predictions. Unrun geotechnical cases must be excluded: the historical report retains twenty rows and aggregates their missed facts. These scores are source-selected development crops, not full-document localization, exhaustive extraction accuracy or project holdout performance.

Historical inference elapsed time: **878.937995271 seconds**. Largest completed worker high-water RSS: **3,152,560,128 bytes (2.94 GiB)**. These values were read from saved artifacts, not measured anew. Concurrent CPU runs in that campaign invalidate uncontended speed comparisons or whole-project extrapolation. Ruled-grid processing was exercised; PP-Structure was not.

### Six missed facts: supported stage traces

All boxes below are displayed-page PDF points. Region IDs are `region-benchmark-<case_id>`; they were reference-localized by the crop benchmark, not discovered automatically. All six facts end without a numeric FOUND claim.

| Fact / source crop | Primary and independent reading | Assembly/proposal/verification outcome |
| --- | --- | --- |
| Fill 90% **maximum density**; page 20, `struct_05_fill_density`, `[1565,925,2075,1035]` | Primary `ocr-56f2d5e106aeb90737eb` includes the percentage/basis. Replayed text agrees, but secondary `DETERMINED` scores 0.718069, below ordinary 0.90; comparison returns `LOW_CONFIDENCE_CRITICAL_READING`. Subsequent lines contain `NI` for `IN`, `O` for `8`, and low-confidence/standard-text issues. 7/8 primary tokens REVIEW. | Zero supported continuations. Proposal `proposal-23268b4e703922c558b3` proposes 90%, parameter `MAXIMUM_DENSITY`, from the first line only. ASTM/lift/depth conditions remain outside checked support. `extract_candidate` stops at `UNRESOLVED_OCR_READING`; no completed checked requirement or FOUND value. |
| Trench 90% **relative density**; page 20, `struct_06_trench_density`, `[625,765,1085,835]` | Subject token `ocr-8f6e49e9170e010cee2b`; percentage token `ocr-995dcd18cb11c3702afd`. Both lines have exact normalized text agreement, but low secondary confidences; on the value line `TO`=0.870844, `RELATIVE`=0.665908 and `90%.`=0.841152. Last is below critical 0.95. All four primary tokens REVIEW. | Zero supported continuations because KEEP_PRIMARY is required. Proposal `proposal-2e2ad066052ec72be44c` proposes 90%, `RELATIVE_DENSITY`, from the value line. Storm-drain/easement subject appears only as neighboring context, not claim support. Confirmation abstains with `UNRESOLVED_OCR_READING`. |
| Basic bearing 3,000 psf; page 31, `struct_09_soil_bearing_table`, `[1790,998,2335,1147]` | Value `ocr-c8c723ffd9d5319cc2d9`, row 2/column 1, is KEEP_PRIMARY; primary and secondary agree. BASIC/ALLOW are checked. `(PSF)` token `ocr-dbddfd7d696aee956097` is outside assigned cells and primary confidence 0.939128 is below 0.95. | `header_spec('BASIC ALLOW', 'FOOTING')` cannot supply an explicit unit; title unit is not borrowed as a replacement column-unit association. Value becomes table review `TABLE_LABEL_UNIT_OR_CONDITION_UNRESOLVED`; proposal `proposal-6f34017307368c29153a` exposes raw 3,000 with no typed numerical observation. Wrapped starred footnote also lacks supported complete attachment. |
| Maximum bearing 5,000 psf, parameter MAXIMUM; same table | Value `ocr-d118b4a24cb0f7f8b38e`, row 2/column 6, and `MAXIMUM ALLOW (PSF)` are KEEP_PRIMARY. Numeric transcription is not the first failure here. | Recognizable header/title/row exist, but title `*` requires a checked complete footnote. First footnote line `ocr-21bb35e613d5dac6f721` ends `LOAD` without terminal sentence punctuation; second `ocr-afd388f822776719b11f` has no marker and secondary `LOADS.` confidence 0.623959. Geometry-only annotation assembly does not join these lines. First line is additionally forced REVIEW as unassigned table text, despite exact reading agreement. Increment instruction is merged across columns 4–5 and also REVIEW. `table_records` rejects missing footnote support before emitting a claim; increment support is another unresolved limitation. Review/proposal `proposal-ec4187344bd074d5349b` has raw 5,000, no invented interpretation. |
| Minimum embedment 12 in; same table | Value `ocr-7bbe0e7adc76c29d48a1`, row 2/column 2: primary ≈0.999992, secondary 0.655931, REVIEW despite agreement. Header `DEPT (IN)` is also REVIEW: secondary DEPT 0.627507. Source typo DEPT is deliberately supported by `header_spec`; not a reason to rewrite truth. | Header/value safety checks fail; table review reason `UNRESOLVED_OCR_READING`. Proposal `proposal-6d4f48506de7a9c5fe86` has only raw 12. No normalized dimension emitted. |
| Minimum width 12 in; same table | Value `ocr-d5519162a82c49b4408c`, row 2/column 3: secondary 0.655931, REVIEW. MIN/WIDTH checked; `(IN)` token `ocr-ae28275e38aba83ebc92` has exact agreement but no assigned cell and is forced REVIEW by the table adapter. | No explicit checked unit-bearing header and unsafe numeric reading. Review reason `UNRESOLVED_OCR_READING`; proposal `proposal-254650b9d1ccb3ab7cf5` exposes raw 12 without a typed width claim. |

The table has 23 primary tokens, 51 secondary tokens, 14 detected cells, 14 KEEP_PRIMARY and 9 REVIEW actions, ten proposals and zero confirmed records. Prose candidate paths cannot infer a table number from title/label-only candidates; cell construction must establish the link. `table_records()` silently skips several failed prerequisites before emitting coarse review reasons. Phase 1 should expose **all blocking prerequisites**, distinguishing the earliest return/skip from additional unresolved conditions. Current saved results do not include those internal stage events.

Do not conflate numerical readability with complete claim support. Lowering thresholds would not fix missing source conditions, header units, cell assignment or wrapped-footnote association. Preserve literal ASTM wording and the distinction between maximum density and relative density.

### Interrupted page 20: current artifacts versus historical documentation

`outputs/oaks_structural_page20_validation_20261010/validation_attempt.json` records interruption, exit 130, last entered tile 4/24 and no verified completed tile count. The log confirms entry lines only. No page-20 result, tile-result export, raw-token export, structural summary or completed normalized evidence exists.

**Correction to the historical “only render manifest and log” description:** the current directory also contains **19 page checkpoints for pages 1–19**, with valid body hashes and `reusable: true` (nine SUCCEEDED, ten REVIEW_REQUIRED). They do not contain page-20 tile inference. No interrupted page-20 checkpoint is present. Current code has a KeyboardInterrupt handler that attempts a nonreusable page checkpoint; its absence in this saved attempt cannot establish how the process terminated. Do not invent a termination cause or completed-tile count. Resume compatibility of those checkpoints against current environment/weights was not executed; hash validity alone does not establish resumability.

## 6. Architectural limitations and risk priorities

1. **Recognition gates:** primary line confidence cannot replace weak/conflicting independent word readings. Even exact 90% text remains unconfirmed with inadequate confidence. Existing adaptive rereads are bounded and sometimes expire (`ADAPTIVE_TIME_LIMIT` in saved crop warnings).
2. **Context assembly:** guarded OCR continuations already exist for 2–6 checked prose lines, but REVIEW excludes both density cases. General paragraph, footnote and cross-note assembly must establish support and conditions without guessing.
3. **Topology:** complete-token cell containment leaves some unit/header fragments outside detected cells; single-cell and narrow same-column header rules cannot reconstruct all merged/wrapped layouts. Numeric cell reviews lack granular rejection diagnostics.
4. **Coverage:** page status, image boxes, region outputs and review queues exist, but there is no single complete region/fact trace distinguishing localization, recognition, interpretation, association and verification. Crop SUCCEEDED means the worker ran, not that all engineering content was extracted. Token-derived regions cannot describe all missed/detection-empty regions.
5. **Recoverability/performance:** checkpoints reuse completed pages/secondary regions, not partially inferred sheets. Full page raster allocation precedes tiling; tile caching does not remove the full-render memory cost. Model/cache binding scans can be expensive, but their incremental cost was not profiled here.
6. **Breadth:** discovery remains concept/regex bounded; `RULES`/`SUPPORTED` cover explicit families, not arbitrary unfamiliar structural facts. Existing detail references are literal labels, not validated component/reference-target associations. Outlined lettering, graphical leaders and design calculations have no general visual-semantic adapter.
7. **Contracts:** v1 requires token citations and known status semantics. A visual-only anchor cannot truthfully pass through current v1 FOUND validation. Separate proposal envelopes are required before any future visual-confirmed schema.
8. **Evaluation:** Oaks is exposed; source-selected crops bypass localization. Historical aggregate reports can count skipped targets as misses. Precision is scope-limited and native-only; no multi-project blind generalization is established.

## 7. Proposed versioned interfaces (design only)

Use immutable dataclasses/typed protocols in the offline core, explicit JSON serializers and runtime validation. Keep Pydantic/schema validation isolated to the optional visual adapter if introduced. These are concrete proposed contracts for review, not new application files or v1 schema modifications.

### Shared region and diagnostic contracts

All sidecars use `schema_version: 1` and a distinct `artifact_type`. IDs are deterministic SHA-256 identities over canonical JSON with sorted keys, finite numbers and UTF-8; hashes bind content, not timestamps/secrets. Unordered ID sets serialize sorted, ordered spans/polygons remain ordered. Explicit run IDs bind source SHA, HEAD/code hashes and configuration. Page numbers are 1-based.

| Proposed type | Required fields / validation |
| --- | --- |
| `SourceRef` | `project_id: str`, `document_id: str`, `document_sha256: str`, `source_path: str`, `page_number: int`, `sheet: str|null`, `coordinate_frame: Literal['ROTATED_PAGE_POINTS']`, `page_width_points: float`, `page_height_points: float`; validate source identity and positive dimensions |
| `RegionManifestEntry` | `schema_version`, `artifact_type='TRACE_C_STRUCTURAL_REGION_V1'`, `run_id`, `region_id`, `parent_region_id: str|null`, `source: SourceRef`, `polygon_pdf: tuple[Point,...]`, `region_type: existing RegionType or 'UNKNOWN'`, `origin: NATIVE_LAYOUT/RASTER_GAP/PRIMARY_LAYOUT/EXPLICIT_SELECTION/PAGE_FALLBACK`, `observation_ids: tuple[str,...]`, `profile_signals: dict`, `localization_status: LOCALIZED/NOT_LOCALIZED`; finite source-bounded polygon required except an explicitly unknown location |
| `RegionAttempt` | `attempt_id`, `region_id`, `stage`, `method`, `status: PENDING/RUNNING/PROCESSED/SKIPPED/FAILED/UNRESOLVED`, `reason_codes`, `duration_seconds: float|null`, `observation_ids`, `candidate_ids`, `proposal_ids`, `evidence_ids`, `binding_sha256`; unknown timing stays null |
| `FailureTrace` | `schema_version`, `artifact_type='TRACE_C_STRUCTURAL_FAILURE_V1'`, `run_id`, `trace_id`, `source`, `region_id: str|null`, `stage: LOCALIZATION/RECOGNITION/LAYOUT/INTERPRETATION/ASSOCIATION/VERIFICATION/EXPORT`, `outcome`, `reason_codes`, `source_token_ids`, `comparison_ids`, `candidate_ids`, `proposal_ids`, `evidence_ids`, `blocking_prerequisites: tuple[dict,...]`, `diagnostic_origin: RECORDED/REPLAYED/MISSING`; no reference-derived facts in inference inputs |
| `ObservationRef` | `observation_id`, `source`, `method: NATIVE_TEXT/PADDLE/DOCTR/VISUAL_ANCHOR`, `artifact_path`, `artifact_sha256`, `token_ids` or `visual_anchor_id`; refers to immutable existing readings, never rewrites them |

Proposed entry points:

```python
profile_document(source: StructuralInput, policy: ProfilePolicy) -> DocumentProfile
route_region(region: RegionManifestEntry, policy: RoutingPolicy,
             remaining: RunBudget) -> RegionDispatch
record_attempt(attempt: RegionAttempt) -> None
trace_candidate(candidate: dict, observations: Mapping[str, dict],
                outcome: dict) -> tuple[FailureTrace, ...]
write_diagnostics(output: Path, manifest: Sequence[RegionManifestEntry],
                  traces: Sequence[FailureTrace], binding: RunBinding) -> DiagnosticSummary
```

`DocumentProfile` contains source/hash, page dimensions/rotation/native/image/vector signals and region entries; a signal is an observation, not a claim that a page is engineering-complete. `RegionDispatch` contains `region_id`, ordered methods (`NATIVE_TEXT`, `PRIMARY_OCR`, `TABLE_TOPOLOGY`, `SECONDARY_OCR`, `VISUAL_PROPOSAL`), dispatch reason, pixel/time limits and explicit skip/unresolved outcome. `RunBudget` includes remaining wall time, regions, pixels, provider attempts and concurrency. Disabled cloud routing never initializes an SDK or checks for a key.

Phase 1 only observes current routing. First manifests include page fallback and deferred raster regions even with zero tokens; don't misrepresent a post-OCR region manifest as pre-OCR adaptive routing. Later structural orchestration calls existing adapters and returns their source-bound results. Do not introduce parallel native/OCR verification behavior until Phase 2 is approved.

Phase 1 additive outputs: `structural_region_manifest.jsonl`, `structural_failure_trace.jsonl`, and `structural_diagnostics_summary.json`. Summary binds source/input/sidecar hashes, source code/config, counts and incomplete coverage. Legacy output contents stay unchanged. This separate summary avoids altering old summary hashes or v1 validators during diagnostic-only rollout. Synthetic benchmark reference IDs may appear only in an evaluation overlay, never production discovery or worker requests. Missing artifacts produce `DIAGNOSTICS_UNAVAILABLE`, not a manufactured replay.

### Visual proposal contract for later Phase 3

Keep a provider-independent protocol:

```python
class VisualEvidenceProvider(Protocol):
    def propose(self, request: VisualRequest,
                limits: VisualCallLimits) -> VisualResult: ...
```

`VisualRequest`: `request_id`, `source: SourceRef`, `region_id`, bounded `crop_image: bytes`, `crop_mime_type`, `crop_sha256`, `crop_width_px`, `crop_height_px`, `anchor: CropAnchor`, `observations: tuple[ObservationContext,...]`, `page_context`, `requested_capabilities`, `model_id`, `prompt_version`, `proposal_schema_version`. Cloud authorization is validated by orchestration before provider construction; it is not model-supplied output.

`CropAnchor`: source polygon, render ID/hash, crop hash and origin, original/call raster dimensions, resize metadata, forward and inverse 2×3 affine coefficients mapping **submitted crop pixels** to displayed PDF points. Validate inverses, finite in-bounds coordinates and corner round trips (proposed numerical tolerance ≤1e-6 PDF points, separate from pixel-edge rounding). Do not use a generic unvalidated transform dict.

`ObservationContext`: authoritative observation/token ID, raw text, polygon and reading action. Only actual submitted observations may be referenced in provider output; context-only usage must be explicit. No desired answers, fabricated token IDs or hidden source documents enter a request.

`VisualProposal`: `proposal_id`, `request_id`, nullable `subject_text`, nullable extensible `predicate`, nullable `raw_value`/`raw_unit`, nullable normalized Decimal string/unit (computed locally, not trusted), `qualifiers: tuple[str,...]`, `conditions: tuple[str,...]`, `supported_observation_ids`, nullable submitted-pixel source box, `proposed_relation_targets`, `ambiguity_reasons`, `status: PROPOSED_UNVERIFIED/UNRESOLVED`, `comparison_ready=false`, `engineering_verified=false`. A box supplies a proposed visual anchor, not independent source confirmation. Literal-token grounding delegates to existing checks where compatible; visual-only proposals remain separate.

`VisualResult`: `schema_version=1`, `artifact_type='TRACE_C_VISUAL_PROPOSAL_V1'`, request/binding hashes, resolved provider/model, prompt/schema versions, transport status, semantic result status, proposals, reason codes, request-attempt count, sanitized usage/latency, local timestamps and bounded raw response JSON. HTTP success, schema validity, anchor validity and independent evidence verification are distinct states. New `structural_visual_proposals.jsonl` would not enter `confirmed_evidence.jsonl` or comparison. A fake provider and zero-network tests are mandatory before a live pilot.

### Tile persistence contract for later Phase 2

`TileInferenceCheckpointV1` contains tile ID/geometry/hash, source and render SHA, original coordinate transform, model/weights/runtime/code/config binding, primary result, result digest, status/reusable flag and retry metadata. Persist atomically immediately after each tile finishes, before seam processing/merge. Separate partial-page manifest records completed/deferred/failed tiles. Resume validates each binding, reruns failed tiles, then deterministically rereads seams/merges; resumed output and provenance must equal uninterrupted output. Reuse `Checkpoints` mechanisms rather than adding a second persistence service. Old page checkpoints stay intact.

## 8. Security, dependencies and performance proposals

No new dependency is proposed for Phase 1 or basic Phase 2 routing/persistence. Use current stdlib/PyMuPDF/OCR interfaces. A new layout model must first justify accuracy, license, model size and CPU/RAM implications on frozen cases.

For Phase 3 only, propose a separate optional `requirements-vision.txt` with maintained `google-genai` and explicit constrained-output validation requirements. No version is selected or package installed here. Verify maintained release, license (expected Apache-2.0 for the SDK, **not verified in this audit**), transitive compatibility, model/data terms and actual account rate/pricing before that implementation/pilot. SDK licensing does not grant private-document upload permission. Model ID remains configuration, never an assumed forever-free default. Official online references in the plan were not fetched: no SDK integration or live service selection was performed.

Required constraints:

- Offline default; environment key presence cannot authorize a request. Explicit provider selection, per-run source authorization and cloud-processing flag are all required. Key comes from environment/ignored local configuration and never enters artifacts, errors, checkpoints or prompts.
- Local artifacts can already contain sensitive OCR text/crops. Default usage ledger stores identifiers/hashes/status/usage only; retaining images/prompts/raw JSON requires an explicit local storage policy. Never send held-out/private plans without specific permission. No cloud caching without authorized policy.
- Preserve `engineering_verified=false`; unresolved conditions/associations and all visual proposals remain `comparison_ready=false`. No geotechnical ingestion/guidance, professional approval or compliance conclusions in structural-only execution.
- Finite attempts/retries, timeout, pixel/output size/concurrency bounds; honor retry-after and finite jittered backoff. Budget/quota exhaustion preserves partial state with explicit coverage reason (`INCOMPLETE_QUOTA` / `GEMINI_QUOTA_EXHAUSTED`), never automatic paid fallback.

Proposed performance budgets, **not approved or measured guarantees**:

| Phase | Proposed limits and verification |
| --- | --- |
| 1 diagnostics | Zero OCR/provider requests added; streaming sidecars; target ≤10% runtime/RSS overhead on a comparable saved-token replay; deterministic semantic output. Measure on representative larger local artifacts before accepting the bound |
| 2 local pilot | One worker initially; retain 300/400 DPI and current 160M page / 16M region pixel guards, plus ruled-table function's 4M guard. Suggested 180s region/tile and 900s pilot wall budget with durable partial state; timeout support must be demonstrated, not assumed |
| 3 cloud pilot | Disabled request budget zero. Owner-approved selector dry-run first; initial suggestion ≤3 regions, ≤3 total HTTP attempts including retries, at most 2 retries/request within that global cap, concurrency 1, 60s attempt/180s pilot wall limits, ≤4M submitted pixels and ≤64KiB response JSON. Account-specific quota and any image resize need explicit checked policy |
| 4 discovery | Bounded regions/observations/proposals and deterministic deduplication; benchmark candidate recall separately from validated-fact recall |
| 5 evaluation | Freeze per-configuration budgets and resources on identical consented project cases; report failures/skips and confidence intervals, latency/RSS/requests/cost separately |

## 9. Prioritized milestones, acceptance tests and approval gates

| Phase | Work proposed after its own approval | Required tests / acceptance |
| --- | --- | --- |
| 1 — next | Add stage reasons and hash-bound region/failure sidecars around current selection, comparisons, continuations, table prerequisites and grounding. Carry existing IDs; emit explicit missing diagnostics and selected-scope coverage | All 333 baseline tests plus new meaningful diagnostic tests. Existing canonical/proposal/confirmed/review outputs unchanged for controlled fixtures and saved replay. Six misses reproduce correct first and secondary blockers; no missing artifact guessed. Distinguish raw comparison agreement from table-forced REVIEW. Trace wrong unit/row/number/condition and zero-token/deferred region. Reject sidecar/source tampering; stable ID ordering; null unknown timing; budget/skipped coverage explicit; zero network |
| 2 | Tile checkpoints first, then adaptive region routing and carefully checked note/table assembly | Interrupt after N tiles then resume: no repeated successful inference, exact final tokens/provenance/seam merge. Corrupt/source/config/code/model changes reject resume. Wrong-column unit, merged-cell increment, wrapped note and unsupported joins stay unresolved. Correct complete notes/tables improve only with genuine checked support. Mixed native/raster and outlined-content gaps explicit. Runtime/RSS measured under bounded sequential runs |
| 3 | Optional fake/provider contract, explicit Gemini adapter and separately authorized bounded visual pilot | SDK absent/disabled mode works without network/key; absent key when selected fails before HTTP. Mock bad JSON, unknown IDs, invented digits, invalid box, 429/retry-after, timeout, quota and output limit. Secret redaction and coordinate round trips on rotated/resized large sheets. Visual-only anchor stays proposal. Live pilot requires separate source/run approval |
| 4 | Separate open-world discovery, typed semantic model and within-document links; additive v2 serializer | Exact Decimal/unit normalization; unknown predicates retained; no unsupported component/reference links or missing conditions promoted. Wrong bar/component/row and incompatible predicates negative cases. v1 outputs and revalidation remain available. Owner approves any visual-confirmed class separately |
| 5 | Consented multi-project holdout evaluation and controlled rollout | Project-separated freeze; identical cases/configurations; candidate versus validated recall, scoped precision, exact digits/units/conditions, associations/localization/duplicates/coverage/abstention/time/RSS/cloud spend. Oaks stays development. No default change until owner go/no-go |

Phase 1 should explain existing failures without changing extraction behavior or aiming to recover the six facts yet. Proposed implementation files: new `src/structural/{__init__,diagnostics}.py` and minimal instrumentation in `src/ocr/integration.py`, `src/ocr/disagreement.py`, `src/evidence/extract_evidence.py`, `src/evidence/tables.py` where stage events require it. Prefer reusable read-only tracing helpers to avoid altering v1 decisions. No Gemini adapter, semantic schema migration or tile persistence in Phase 1.

## 10. Unexecuted checks and decision

Not performed: new OCR or source rendering, fresh crop timing, full-sheet/full-project extraction, model-weight compatibility resume, PP-Structure/Tesseract real inference, external SDK/pricing/terms verification, independent visual rereview of source crops, blind evaluation, visual proposal implementation, schema migration or any Phase 1 code. The report's source-level explanations and comparison replay are stronger than a historical summary, but cannot substitute for new recognition experiments or professional reference review.

A preliminary read-only aggregation script stopped on `KeyError: image_path` because image paths are in saved worker jobs, not manifest case records. The corrected script used the jobs, completed all twelve crop/source hash checks and exact evidence replay, and recomputed the selected scores. No artifacts were written by either attempt. Byte-different frozen/reference JSON was also checked semantically and found equal; no reference was edited.

**Recommendation:** approve Phase 1 instrumentation and coverage only, preserving v1 gates and exports. The codebase has substantial reusable provenance/OCR/evidence infrastructure; the immediate gap is explainable coverage and internal rejection traces, followed by tile durability and safe context/topology assembly. Do not attribute 0/6 solely to OCR digit recognition, and do not bypass the independent-reader gates.

Phase 0 ends with this report. **Phase 1 remains unstarted and requires explicit owner approval.**
