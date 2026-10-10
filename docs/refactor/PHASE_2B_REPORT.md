# Phase 2B — Region-aware structural processing

Implementation is restricted to Phase 2B and remains opt-in. It is ready for owner review after the local checks below; pushing, PR review, and merging remain separate owner-controlled steps. Phase 2C has not begun.

## Baseline and Git preparation

The worktree was clean on `refactor/phase-2a-tile-checkpoints`, at committed and published Phase 2A commit `00277c21ec9c68d3b1c7004ab90623a400b532c1`. Fetching `origin/main` established that GitHub merged PR #2 in `5e8fbeeafa7f203317b7fa795e01d200c52e76aa`; the Phase 2A commit is its ancestor. Local `main` was safely fast-forwarded to that merge, then `refactor/phase-2b-region-routing` was created from it. Implementation did not change `main` or rewrite history. No applicable `AGENTS.md` was present in the repository or its parent directories.

The baseline suite passed **385 tests in 19.099 seconds**. The migration plan and all three existing phase reports were preserved. No changes were made to `benchmarks/`, reserved `test_data`, evidence acceptance/extraction modules, geotechnical ingestion, paired comparison, or OCR readers/thresholds.

## Exact created and modified files

| Change | File | Purpose |
|---|---|---|
| Created | `src/structural/profiler.py` | Observable native/raster/vector geometry and bounded pre-OCR regions |
| Created | `src/structural/router.py` | Explicit routing policy, fallback decisions and shared processing budgets |
| Created | `src/structural/processing.py` | Thin orchestration of existing native, rendering, crop, topology and durable tile services |
| Created | `src/structural/resources.py` | Sequential supervised CPU workers, deadlines, memory monitoring and existing adapter initialization |
| Created | `tests/structural/test_region_routing.py` | Synthetic routing, integrity, coverage, resource and compatibility regressions |
| Created | `docs/refactor/PHASE_2B_REPORT.md` | This implementation and evaluation report |
| Modified | `src/ocr/integration.py` | Structural-only opt-in branch, source-bound routing checkpoints and downstream budget wrappers |
| Modified | `src/pipeline/run_structural.py` | Explicit `--region-routing` and routing budget options; legacy defaults retained |
| Modified | `src/structural/diagnostics.py` | Additive pre-OCR region/page coverage, attempts, unresolved causes and topology observations |
| Modified | `src/structural/run_diagnostics.py` | Offline routing-artifact integrity and missing-artifact checks |

No dependencies were installed or changed. No new OCR/layout model, framework, database, cloud service or semantic assembly layer was introduced.

## Architecture and routing policy

The profiler runs before OCR. It reuses `NativeTextSignals`, `decide_ocr`, PyMuPDF native lines/image bounds and drawing paths. Native text is evaluated against the existing normalized-text reliability policy independently of unread images, allowing mixed pages to keep reliable embedded observations while inspecting raster gaps.

Native and raster coverage fractions use a disclosed 32-by-32 geometric sampling grid. Raster gaps retain `UNKNOWN` content until actual observations exist: an image is not proof of text. Native keyword signals can identify notes or table-like text; crossing horizontal/vertical lines identify possible table geometry, without proving engineering table semantics. Vector paths receive an explicit unknown-content record. Outlined lettering is not classified as trustworthy text.

Regions are deterministic, source/hash/page/frame bound, clipped to page bounds, sorted and conservatively merged. Raster probes use an 18-point default context margin. Complete embedded lines crossing that margin are included geometrically before overlapping crops are merged. This protects observable surrounding labels without inventing note/unit associations. Profiling truncation emits a full-page `PROFILE_LIMIT` record rather than implying complete localization.

| Method | Dispatch and limits |
|---|---|
| `NATIVE_TEXT` | Existing native tokens for reliable text; unreliable fragments remain native fallback REVIEW observations |
| `PRIMARY_OCR` | Existing Paddle adapter on a padded raster crop, or the established full-page/tiled fallback |
| `TABLE_TOPOLOGY` | Existing closed-rule cell detector on bounded crops when ruled tables are enabled; geometry-only observations contain empty text/token membership and explicitly unverified associations |
| `SECONDARY_OCR` | Existing independent-reader region selection, comparison and REVIEW/ABSTAIN decisions; disabled, unselected, failed and budget-limited attempts remain explicit |
| `DEFERRED_REVIEW` | Unknown vector content, blank/no-localizable content, restricted pages, exhausted budgets and unsupported/incomplete work |

Full-page fallback is allowed for explicit page selection, raster probes covering at least 70% of the page, or insufficient native text without a localized raster/vector/blank explanation. `--routing-no-fallback` disables it. Large fallback images use the existing deterministic tile geometry and seam repair. Crop or run budgets can defer work; fallback never bypasses a failed budget. Vector-only/outlined content remains unresolved unless an explicitly selected page is authorized for a fallback probe.

Pre-OCR topology is an independent diagnostic artifact. It does not add reconstructed engineering rows, header/value/unit links, or confirmed evidence. Existing post-OCR ruled topology remains available under supervised resource limits; no PP-Structure model is introduced in routed mode. Selecting PP-Structure with routing is rejected explicitly; legacy mode retains it.

For example, opt in on an authorized local PDF with:

```bash
python -m src.pipeline.run_structural \
  --structural /path/to/authorized.pdf --project-id project-id \
  --output /path/to/fresh-output --region-routing
```

Without that flag, the original processing mode and CLI defaults are retained.

## Resource bounds

| Bound | Default | Enforcement |
|---|---:|---|
| Profile regions per page | 32 | Truncate conservatively and record unknown remainder |
| Profile items | 2,048 | Limit detailed inspection; record omitted content |
| Processing calls per run | 32 | Shared primary, seam, secondary and topology admission counter |
| Page raster pixels | 16,000,000 | Check before allocating/rendering |
| Crop/call pixels | 4,194,304 | Check before crop/model processing; fallback may use compatible tiles |
| Total processing pixels | 32,000,000 | Shared raster plus OCR/topology admission accounting |
| Processing runtime | 900 seconds | Remaining run budget bounds each supervised worker |
| Per-worker deadline | 180 seconds | Parent deadline includes initialization and result transport |
| Memory | 4,096 MiB | Raster allocation estimate, sampled parent/worker-descendant RSS, and worker virtual-allocation limit |

Workers are sequential and use `spawn`, including serializable explicit test backends. Production workers initialize the existing adapters. Deadline/memory failures terminate the worker process group, including external-reader descendants. A separate result reader prevents a stalled response transport from blocking deadline supervision. CPU-only routing is enforced; accelerator memory is not covered by these RAM budgets.

Counters distinguish processing attempts/pixels from OCR inference attempts/pixels. Compatible cached inference consumes no new inference call. Final outcome telemetry is explicitly labeled `RUN_TOTAL`; it is not summed repeatedly across page sidecars. Worker RSS is sampled approximately every 25 ms, and virtual-allocation headroom is bounded relative to startup mappings. This is conservative application supervision, not a cgroup-level proof of instantaneous peak memory. Parsing/source validation, durable writes, and downstream semantic/export work also add overhead outside the supervised inference deadlines.

## Coordinates, persistence and interruption

`ROTATED_PAGE_POINTS` remains authoritative. Existing `rendering.py` transforms, `crop_region`, tile validation, token reconstruction, deduplication and `reread_seams` are reused. Targeted crops bind pixel offsets, sizes, PNG hashes and render IDs. Fallback records retain their constituent crop/tile geometry. Synthetic 0°, 90°, 180° and 270° pages pass crop-transform round trips and source-token boundary checks.

Persistence extends Phase 2A `Checkpoints` and `TileCheckpointSession`; no parallel persistence implementation was added. Successfully completed compatible crops are fsynced before later inference. Immutable routing plans and mutable outcomes are separate, preventing attempt recording from changing the plan identity.

Reuse binds the original PDF, rendering, crop/tile geometry, selection/routing settings, reader configuration and package runtime, OCR code, structural routing code, actual model-cache hashes and result integrity. Routing policy changes reject reuse, even if the change appears operationally harmless. Strict code bindings also reject older Phase 2A checkpoints after this code change; use a fresh run rather than weakening integrity.

`ocr_stages/routing/page-N.json` stores the envelope-bound plan and page processing outcome. `page-N-outcome.json` additionally binds downstream secondary observations and final run telemetry. The OCR summary records their file hashes; page checkpoints bind the original page artifact hash. Geometry-only topology uses the same checkpoint implementation. Missing, corrupted or mismatched required routing artifacts cannot silently restore a complete page.

Interrupted pages retain `INTERRUPTED`, durable completed tiles and incomplete processing journals. Successful empty inference can be reused but does not prove absence of text. Failed tiles are retried; budget-deferred tiles remain visible. Seam repair and unresolved seam warnings retain the existing behavior.

## Coverage and diagnostics

The Phase 1 manifest/traces are extended additively with source-bound pre-OCR regions, plans, native/raster sampled coverage, unknown vector content, crop geometry, processing states, raw observation identifiers, verified available token citations, budgets and unresolved causes. The page coverage report includes raster gaps and fallback decisions. Secondary attempts are associated through observed token/region provenance, rather than assigned indiscriminately to every page region.

Zero-token probes, disabled secondary readers, unselected reader regions, failed workers, restricted pages, unavailable artifacts and exhausted budgets remain distinct observations. Missing artifacts mark diagnostics incomplete; corruption rejects export. Offline re-export of saved inputs is reproducible. Unknown durations remain null instead of being fabricated.

`PROCESSED_FOR_PLANNED_REGIONS` describes completed planned processing only. Every routing plan and coverage export retains `engineering_completeness_verified: false`. Vector/outlined limitations and uninspected regions prevent any claim that a structural drawing is fully understood.

## Tests and compatibility evidence

Final command:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

**421 tests passed (385 existing + 36 new), in 67.722 seconds, on Python 3.12.3. No skipped or bypassed failing tests.**

Synthetic tests exercise all requested groups:

- Fully native, fully raster and mixed pages; reliable native observations and independent raster gaps.
- Padded image-boundary labels, overlapping regions, stable IDs and deterministic output deduplication.
- Four page rotations and crop-coordinate round trips.
- Blank pages, sparse/unknown text and successful zero-token OCR observations.
- Vector-heavy grids, unknown outlined/vector content, and closed-rule geometry without invented associations.
- Region/item, crop/render/total pixel, runtime and memory limits; stalled result transport; explicit incomplete/deferred tile journals.
- Full-page fallback, disabled fallback and restricted/unselected work.
- Interrupt after two completed tiles, resume without repeating those compatible calls, and byte-identical uninterrupted/resumed OCR tokens and page results including provenance.
- Changed source, routing/configuration, code/runtime and model-weight bindings; corrupted raw crop checkpoints.
- Missing/corrupted routing artifacts, symlinked artifact paths and reproducible offline diagnostics.
- Explicit CLI opt-in, CPU-bound enforcement, and existing independent-reader REVIEW decisions.

The compatibility regression loads the merged Phase 2A orchestrator from `5e8fbee` without changing the checkout, processes identical synthetic native/raster/mixed PDFs at identical paths, and compares **every top-level OCR artifact and every normalized-evidence artifact byte for byte**. This includes the v1 summaries, tokens, candidates, reviews, normalized evidence, proposals and confirmed-evidence layers. All comparisons pass in legacy mode. This baseline test requires Git and that baseline commit in local history; shallow CI checkouts must fetch the baseline history.

The v1 acceptance/confidence/disagreement/semantic rules and OCR recognition implementation were not edited. Routed mode may produce additional source observations by choosing different bounded crops; it does not promise identical OCR predictions to legacy full-page inference. Only opt-in summaries receive routing metadata, and new diagnostic outputs remain independent artifacts.

## Synthetic measurements against legacy

| Input | Mode | OCR calls | OCR pixels | Page raster pixels | Wall seconds | Worker peak RSS MiB | Parent RSS after MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| native | legacy | 0 | 0 | 0 | 0.0565 | — | 67.54 |
| native | routed | 0 | 0 | 0 | 0.5304 | 62.36 | 67.83 |
| raster | legacy | 1 | 750,000 | 750,000 | 0.3745 | — | 108.52 |
| raster | routed | 1 | 750,000 | 750,000 | 1.5111 | 70.55 | 115.08 |
| mixed | legacy | 0 | 0 | 0 | 0.0539 | — | 115.12 |
| mixed | routed | 1 | 180,056 | 750,000 | 1.3835 | 70.14 | 115.19 |

These are one-run measurements on identical synthetic 240-by-180-point PDFs, 300 DPI, separate fresh caches, an injected deterministic predictor and secondary readers disabled. They include profiling, worker startup, rendering, checkpoint fsync and orchestration. They are not real Paddle/docTR inference, OCR accuracy, recovered-fact or production throughput measurements.

Native raster coverage is 0%; fully raster coverage is 100%; the mixed fixture has one localized raster gap and approximately 8.89% sampled raster coverage. The mixed gap is padded to `[62,72,198,148]` points. Its OCR crop uses 180,056 pixels, 24.01% of a 750,000-pixel page. Legacy mode defers that small image under the existing page-selection policy, so its zero calls/pixels must not be presented as a like-for-like accuracy comparison.

Rendering is still full-page before cropping. There is **no demonstrated rendered-pixel saving or speed improvement**. Worker initialization makes this mock path slower. Parent RSS readings taken after each run are cumulative observations in the same benchmark process, not isolated per-run peaks; worker RSS is sampled separately. Synthetic geometry localization is known by construction, without engineering-evidence recall claims. No fresh Oaks inference, private/holdout inspection or cloud requests were performed.

## Remaining limitations and Phase 2C recommendations

- Raster presence, grid geometry and native-text coverage do not prove text presence or engineering completeness. Outlined lettering, irregular/unruled tables, leader lines and graphical associations remain unknown/review work.
- Native reliability is the existing page text-quality heuristic, not a trained regional text-quality model. Sampling can miss tiny geometry; image boxes and padding can include nontext graphics. Observable intersecting embedded lines are included, but finite context cannot guarantee every distant condition is present.
- Rendering and tile-cache construction still use the established full-page raster path. Large pages can be explicitly deferred by conservative render/memory limits instead of being made fully processable.
- Each uncached supervised model call initializes a child adapter. Real CPU/GPU model performance and restart costs were not measured; accelerator routing is intentionally unsupported until memory enforcement is separately validated.
- Budgets bound admitted processing and supervised workers, not every downstream semantic operation or filesystem latency. Sampled RSS does not replace OS-level containment.
- Topology probes record closed cells without attaching engineering interpretations. Native schedules and raster table readings still need checked same-document header/unit/condition context; Phase 2C assembly was not implemented.
- Strict source/code/config/model bindings intentionally limit reuse across migrations. SHA-256 envelopes detect corruption and mismatch, not coordinated hostile rewrites of all authoritative files.

After owner review, push and merge through a PR targeting `main`, consider Phase 2C only with separate approval. Its focus should be source-grounded note/table context assembly using these immutable observations, preservation of qualifications/conditions, and explicit unresolved links. Validate that work against controlled positives and frozen negatives before enabling broader interpretation or changing any default. Further model/performance evaluation should use separately authorized local inputs and retain processing-coverage versus evidence-completeness distinctions.
