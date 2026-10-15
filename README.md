# TRACE-C: geotechnical-to-structural evidence cross-checking

TRACE-C is an FYP research pipeline that extracts traceable evidence from exactly one
geotechnical report and one structural report for the same project. It organizes
overlapping engineering information so working professionals can review whether the
structural document reflects the geotechnical recommendations.

For current OCR development, a separate **structural-only extraction workflow**
accepts one structural PDF, preserves raw readings and evidence proposals, and
exports confirmed evidence for later comparison. No geotechnical input is required
for that workflow; the paired cross-checking workflow remains available.

This README is the main onboarding and operating guide for students, contributors, and
coding agents. Read it completely before running or changing the repository.

> TRACE-C produces evidence candidates and reviewable comparisons. It does not replace
> an engineer, certify a design, or make a regulatory compliance decision.

## Current status

**Local demo backend:** automatic bounded sample preparation for the exposed Oaks
and San Gabriel pairs, independent crop validation, and an optional localhost
FastAPI service support evidence review without a rectangle-selection UI. Jobs use
bounded native extraction through existing APIs; raster OCR and Gemini are not
enabled by this adapter. Topic groups are unverified candidates, never compliance
judgments. See [sample preparation](docs/demo/DEMO_SAMPLE_PREPARATION.md),
[backend operations](docs/demo/FASTAPI_BACKEND.md), and the
[local validation report](docs/demo/DEMO_VALIDATION_REPORT.md).

**Semantic discovery (Phase 4):** default-off `--semantic-discovery` adds parallel
v2 candidates, explicit within-document links, exact Decimal values and source
citations under `semantic/`. Unseen source labels are retained without inventing
canonical predicates. New discoveries remain review-only; v1 evidence is unchanged.
Offline export also supports registered bounded PDF crops and saved visual proposals,
with no new Gemini calls. See the [semantic guide](docs/instructions/semantic_discovery.md)
and [Phase 4 report](docs/refactor/PHASE_4_REPORT.md) for tests and limitations.

**Visual proposals (Phases 3A–3B):** default-disabled structural post-extraction
and standalone bounded PDF sample paths preserve source identity, strict response
validation and independent review-only artifacts. The optional Gemini SDK transport
requires exact crop consent, operator confirmation and durable pilot budgets.
Separately authorized synthetic and one bounded development-crop live pilots are
documented in the Phase 3B follow-up reports; future calls need new consent. Offline defaults need
no key or SDK; existing OCR and confirmed evidence remain unchanged. Use
`python -m src.structural.visual.run_sample --help` and the
[sample guide](docs/instructions/visual_samples.md). See the
[Phase 3B report](docs/refactor/PHASE_3B_REPORT.md) for tests and live approval gates.

**Engineering context (Phase 2C):** the structural-only `--context-assembly` option
adds deterministic, source-cited note, table, quantity, unit and scoped footnote
relationships under `context/`. It remains disabled by default and independent of
confirmed evidence. Missing or ambiguous links stay unresolved; unsafe readings
stay REVIEW. Offline export, strict revalidation and page checkpoints require the
original source inputs. See the [Phase 2C report](docs/refactor/PHASE_2C_REPORT.md)
and [structural guide](docs/instructions/structural_only_extraction.md). Local
implementation was merged through PR #4; stabilization was merged through PR #5.

**Region routing (Phase 2B):** merged through PR #3; `--region-routing` remains
an explicit opt-in with bounded native/raster/vector profiling and existing OCR
readers. Unknown content and incomplete processing remain visible. See the
[Phase 2B report](docs/refactor/PHASE_2B_REPORT.md).

**Durable structural OCR tiles (Phase 2A):** the implementation adds atomic,
integrity-bound tile and seam-reread checkpoints. Interrupted structural-only pages
resume compatible completed inference without changing OCR or evidence decisions.
See the [Phase 2A report](docs/refactor/PHASE_2A_REPORT.md) for tests, controlled
measurements and limitations. Phase 2A was merged through PR #2.

**Structural diagnostics (Phase 1):** standalone structural runs now add independent,
source-bound region manifests, failure traces and coverage summaries. Recognition,
confidence thresholds, v1 evidence verification and confirmed outputs are unchanged.
The offline diagnostic command can replay saved structural crops without loading OCR
models or reading reference answers into its checks. It distinguishes confidence,
recognition, cell/unit associations, conditions and verification blockers; it does
not recover additional facts. See the [structural guide](docs/instructions/structural_only_extraction.md)
and [Phase 1 report](docs/refactor/PHASE_1_REPORT.md). Further phases remain approval-gated.

**Latest validation: structural-only safeguards pass; positive OCR recovery still fails.** See
[independent structural extraction](docs/instructions/structural_only_extraction.md)
for the command and output layers, and the
[10 October structural-only validation](docs/instructions/structural_only_validation_2026_10_10.md)
for measured results. All **326 existing tests plus 7 new structural-only safeguards**
pass. All **12 selected Oaks structural crops** complete in **14 minutes 39 seconds**:
**6/6 native facts**, **0/6 OCR facts**, zero scoped false positives, **50% selected-fact
recall**. Both 90% notes appear as unverified proposals; bearing-table numbers remain
uninterpreted review readings. Proposals are not confirmed evidence. A real page-20
attempt was stopped after about 11 minutes while entering tile 4/24; no complete
page/evidence exports were produced. Concurrent CPU runs make this timing unsuitable
as an uncontended performance benchmark. Full-sheet/full-project OCR remains unverified.
Geotechnical guidance is opt-in; San Gabriel and reserved `test_data` were not tested.

**Previous reliability pass: benchmark-tested; OCR recovery remains insufficient.** The
[six-part reliability changes](docs/instructions/ocr_reliability_coding_pass.md)
add native-first targeted localization, quality-adaptive word preparation,
complete-requirement audits, explicit table-footnote/review handling, coverage-aware
benchmark metrics and actionable abstention diagnostics. The
[9 October validation](docs/instructions/ocr_reliability_validation_2026_10_09.md)
passes **326/326 regression tests** and completes the frozen **20/20 Oaks crops in
12 minutes 9 seconds**, without failures/timeouts. It recovers **13/13 native facts
and 0/9 OCR facts**, with zero scoped false positives: **13/22 overall (59.09% recall)**.
Adaptive rereads and clearer reviews have not improved accepted OCR evidence recovery.
The earlier three problem crops still miss all six target facts. This is crop-scoped
regression testing, not full-project or independent blind accuracy; source-selected
crops bypass production localization. See the validation report for remaining gaps.

The [adaptive OCR hardening pass](docs/instructions/adaptive_ocr_hardening.md)
adds bounded source-pixel word rereads, token-granularity confidence checks,
longer checked prose continuations and same-column split table headers. It retains
conflicts for review and records retry provenance. This is not universal OCR or a
claim of improved measured accuracy; see the guide for limits and validation.
Use fresh outputs because code-bound checkpoints from earlier passes are incompatible.
The earlier adaptive-pass regression suite passed **317/317**. A three-case Oaks OCR smoke test
still recovered **0/6 target facts** and exposed a dropped merged-cell condition,
which has now been fixed and regression-tested. Positive OCR recovery remains an
open gate; do not interpret runtime success as extraction success.

The ordered [benchmark hardening plan](docs/instructions/benchmark_hardening_plan.md)
has now been implemented and passes **307/307 controlled regression tests** (engine
commit `f6f2c56`). The crop evaluator uses the shared production evidence collector,
including deduplication, guarded continuations and literal table-cell validation.
New explicit wording/feet-inch support, sentence-local guards and distinct density
bases preserve source meaning without resolving engineering applicability.
The new optional **closed ruled-grid** table backend adds visible cell coordinates
to existing readings; it does not generate text, guess borders or run PP-Structure.
Primary/secondary disagreement and critical confidence thresholds remain unchanged.

The [source-checked Oaks v2 benchmark](benchmarks/diagnostic_crops/oaks_v2/README.md)
preserves v1, corrects two pipe-paragraph transcriptions and replaces the incorrect
slab-callout crop. Its 22 facts are frozen before new inference. A native-only
check recovered **13/13 native facts with no extras**; the ten OCR cases were
explicitly untested in that check. The subsequent
[fresh 20-case run](docs/instructions/benchmark_hardening_results_2026_10_09.md)
finished **20/20 in 11 minutes 31 seconds**, with no timeouts/backend failures,
**13/22 matched target facts**, zero extra scoped facts and all six scoped negatives
correctly unresolved. Native extraction improved; **0/9 OCR target facts were
accepted** because complete checked readings/header context are still insufficient.
Detected table cells are not accepted evidence by themselves. Do not treat these
crop results as full-project or independent accuracy; the next gate is positive
OCR evidence recovery, not merely safe benchmark execution.
Oaks is an **exposed development/regression dataset**, not an unseen holdout.
San Gabriel and reserved `test_data` are outside this hardening test scope.
Independent reference review, new-project blind testing and full-project performance
remain outstanding; no VLM/compliance milestone has been started.

### Earlier runs (historical)

The [8 October structural reliability coding pass](docs/instructions/structural_reliability_implementation_2026_10_08.md)
implements the five follow-up changes: mixed raster/native selection, source-pixel
tile-seam re-reading, bounded region grouping, structured-cell/context preservation,
and geotechnical-guided structural retrieval. The coding pass itself was untested,
as requested. The subsequent authorized
[Oaks-only validation](docs/instructions/oaks_improved_validation_2026_10_09.md)
uses frozen code and a user-selected 45-minute full-project cap. **Readiness gates
remain unmet:** 255 of 259 regression tests pass; controlled checks expose ambiguous
table-unit association and uncertain-preview targeting risks, and source-transcribed
Oaks compaction wording is still missed. Saved-observation evidence validation is
not new structural OCR validation. Earlier "tested" module statuses below are
historical, not approval of every new change. Do not claim improved accuracy,
speed, full Oaks completion or release readiness from these checks.
The capped attempt stopped while processing geotechnical page 96: 92 successful
page checkpoints, three partial pages, one interrupted page, and **zero structural
pages processed**. Peak observed process memory was about 8.01 GiB. Checkpoints are
preserved, but secondary OCR and fresh final evidence extraction were not reached.
The subsequent [selection hardening](docs/instructions/ocr_selection_hardening_2026_10_09.md)
prevents dispersed small images from collectively triggering whole-page OCR. Native
text stays usable; deferred raster content remains explicitly unresolved and the
page stays in review. Large unread regions and corrupt/text-free pages still request
OCR. Oaks geotechnical selection drops from 15 to 12 pages in selection-only checks;
this is **not** a measured full-run speed-up. The revised suite has 265/269 passing
tests, with the same four pre-existing failures. Old code-bound OCR checkpoints
cannot be resumed under this change; retain them and use a fresh output directory.
The new [20-crop Oaks diagnostic benchmark](benchmarks/diagnostic_crops/oaks_v1/README.md)
is prepared under `outputs/benchmarks/oaks_crops_v1/`. All 20 crops have now been
visually source-checked by the development agent, with 22 expected facts and six
scoped unresolved cases. References were frozen before inference; this is not an
independent professional review or a blind test. `src.evaluation.crop_benchmark` provides
source-only preparation, reference checking/freezing, timed local extraction,
integrity-bound resume and scoped accuracy/runtime reports. It never generates
reference answers from predictions or claims that supplied crops test localization.
The bounded runner is currently POSIX-only; table crops do not imply structured-table
model inference. See its guide before running, including CPU/model-loading costs.
The [first completed crop diagnostic](docs/instructions/oaks_crop_diagnostic_2026_10_09.md)
finished 20/20 cases in 726.32 seconds without timeouts/backend failures, recovering
5/22 expected facts and correctly leaving all six scoped negative cases unresolved.
The raw adapter also emitted two duplicate site-class facts. Its 22.73% recall and
71.43% precision are **not production accuracy**: full Module 9 deduplication,
continuation candidates and structured tables were not exercised. Six table facts
are missed under the adapter's deliberate review-only policy. The report documents
source-reference QA limitations and remaining structural wording/notation gaps;
no extraction-engine fix was made during this benchmark.
The [outputs cleanup record](docs/instructions/output_cleanup_2026_10_09.md)
lists 16 older runs moved to `.cache/output_archive_2026_10_09/` and three empty
directories removed. Model caches, current final results and checkpoints remain.

To prepare a fresh crop benchmark (the existing v1 is not overwritten):

```bash
projenv/bin/python -m src.evaluation.crop_benchmark prepare \
  --selection benchmarks/diagnostic_crops/oaks_v2/selection.json \
  --output outputs/benchmarks/oaks_crops_v2
```

For a fresh benchmark, check all source answers before freezing. Local v1 and v2 are
already prepared/frozen; do not repeat their prepare/freeze commands. On a new clone,
prepare the versioned v2 selection, source-check the references, then freeze once.
Run a fresh output directory, or use `--resume` only with the existing bound run:

```bash
projenv/bin/python -m src.evaluation.crop_benchmark freeze \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --references benchmarks/diagnostic_crops/oaks_v2/source_checked_references.json

projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --output outputs/benchmarks/oaks_v2_final \
  --per-case-seconds 120 --total-seconds 900 --allow-exposed-regression
```

Add `--resume` to the same run command to reuse only hash-bound successful crops.
Use `--native-only` with a separate output directory for a fast semantic check:
OCR cases remain `NOT_RUN_MODE_FILTER`, not correct abstentions. Old v1 results and
pre-hardening checkpoints cannot be resumed with current code; they remain historical.
The run refuses unfrozen references; failed/empty reads/timeouts are not successful
negative cases. These are diagnostic crop-scoped results, not full-project accuracy.

| Capability | Status |
| --- | --- |
| Direct two-report input | Implemented and tested |
| Project-folder document separation | Retained as fallback |
| Exact-pair resolution and pair manifest | Implemented and tested |
| Duplicate PDF detection | Implemented and tested |
| Native-PDF candidate extraction | Implemented and tested |
| Selective legacy Tesseract fallback | Available; not the final OCR engine |
| Cross-document comparison inventory | Implemented and tested |
| OCR Module 1: contracts and selection policy | Complete |
| OCR Module 2: reproducible OCR-quality benchmark | Complete; strict readiness gate passes |
| OCR Module 3: deterministic rendering/transforms | Complete and tested |
| OCR Module 4: optional PaddleOCR primary backend | Complete and tested on a development page |
| OCR Module 5: large-sheet tiling and overlap deduplication | Complete and tested |
| OCR Module 6: region-aware routing and structured tables | Complete; controlled table gate and real region smoke pass |
| OCR Module 7: secondary OCR and disagreement handling | Complete; controlled safety tests and real docTR region checks pass |
| OCR Module 8: integrated pair workflow and OCR artifacts | Complete; controlled integration gates and bounded real pair run pass |
| OCR Module 9: grounded evidence extraction | Implemented; explicit-text rules, common schema and literal-grounding gates pass |
| OCR Module 10: accuracy evaluation/calibration | Evaluation tools implemented; bounded measurements available; completion/release gates not met |

Module 10 is authorized and its evaluation tooling is available. Do not describe
the OCR engine as accuracy-validated: its Module 10 completion gates remain unmet.
Do not start VLM/spatial reasoning or subsequent milestones without authorization.
The 6 October aggressive testing campaign found citation-metadata validation and
warm-cache render-budget gaps, approximation/context risks, and missed readable
footing criteria. Full-project OCR completion and independent accuracy remain
unverified. See [system testing findings](docs/instructions/system_testing_findings_2026_10_06.md)
before treating an implementation or passing unit suite as readiness approval.
The first reliability fix (ST-001) now binds complete citation metadata and exact
character spans to authoritative source tokens. Saved San Gabriel/Oaks evidence
still validates; the previously accepted forged-version fixture is rejected.
ST-005 is also fixed: the current pixel budget is enforced before cache lookup,
rendering or OCR initialization. Valid cached images are retained for later use
with a sufficient budget. ST-002 is fixed for explicit compaction text: approximation
and bound qualifiers are cited, and laboratory/sample-preparation readings stay in
review rather than becoming construction comparison values. ST-003 now supports
explicit foundation embedment wording and narrowly verified two-block native footing
width continuations. ST-004 now preserves source-cited bearing applicability context,
but never resolves governing applicability automatically. ST-006 now checkpoints
completed pages and secondary regions and can resume them into a fresh output.
The reproduced docTR negative-stride crash is fixed at the array-layout boundary;
remaining accuracy/full-project validation still needs work. Follow the
[reliability fix log](docs/instructions/reliability_fix_log.md) for current progress.
The [8 October validation pass](docs/instructions/system_validation_2026_10_08.md)
now confirms bounded real OCR on both projects and successful real checkpoint
recovery/reuse. Fresh frozen native-control diagnostics still show reading errors.
The [full San Gabriel pair run](docs/instructions/san_gabriel_full_validation_2026_10_08.md)
now completes all 165 pages in approximately 14 minutes 31 seconds, with 6.805 GiB
peak observed process memory, zero failed pages and four review pages. Nine selected
source-value spot checks match, but these are not whole-project accuracy measurements.
Only three geotechnical pages needed OCR; all structural pages used native text.
The subsequent [forced structural OCR test](docs/instructions/structural_ocr_capability_2026_10_08.md)
now measures genuine structural sheet S0.01/page 49 at 300 DPI: about 79 minutes,
35 completed tiles, but final PARTIAL and zero accepted evidence on that sheet.
It exposes mixed raster/native bypass gaps, duplicate tile-seam text/numbers and
oversized cross-column secondary regions. Selected table readings are useful, but
structural evidence readiness remains unmet. This is one-sheet coverage, not all
89 structural pages. Oaks full-run completion and
independently measured evidence accuracy are still pending.
`test_data` remains untouched for a later explicitly authorized blind test.
Follow
[docs/instructions/ocr_development_plan.md](docs/instructions/ocr_development_plan.md).

## Complete OCR workflow diagram

View the [complete workflow poster](docs/diagrams/ocr_engine_workflow.svg),
[PNG image](docs/diagrams/ocr_engine_workflow.png), or
[printable PDF](docs/diagrams/ocr_engine_workflow.pdf).
It shows the two-report input, native-text bypass, Modules 1–10, uncertainty/review
paths, traceable evidence handoff, and the parallel accuracy-evaluation loop.
Green stages are implemented; amber Module 10 has evaluation tools but unresolved
accuracy/calibration gates.
See the [diagram guide and editable sources](docs/diagrams/README.md) for a plain-language
walkthrough and instructions to regenerate it. Keep this diagram synchronized when
the workflow or module status changes.

## Architecture and responsibility boundary

The conceptual input layer contains only:

1. one geotechnical report; and
2. one structural report or structural drawing set.

The direction of checking is:

```text
geotechnical recommendations
            |
            v
structural design provisions
            |
            v
traceable comparison inventory
            |
            v
working-professional review
```

Only overlapping concepts are compared. A structural report contains many items that
do not originate in the geotechnical report.

If a user mistakenly supplies an entire project folder, TRACE-C can classify and
separate its PDFs. This is an ingestion fallback, not the core input contract:

```text
project folder (optional fallback)
        |
        v
classify, hash, and separate PDFs
        |
        v
resolve exactly one geotechnical + one structural document
        |
        +---- ambiguous ----> stop and request explicit pair
        |
        v
confirmed two-report core pipeline
```

The pipeline never silently chooses among multiple report versions or addenda.

## Repository map

```text
TRACE-C/
├── README.md
├── requirements.txt
├── requirements-ocr.txt                # Optional, pinned Modules 4–6 runtime
├── requirements-ocr-secondary.txt      # Optional Module 7 docTR/PyTorch CPU runtime
├── data/                              # Original datasets; ignored by Git
├── outputs/                           # Generated runs; ignored by Git
├── benchmarks/
│   └── ocr/                           # Versioned Module 2 benchmark metadata
├── docs/
│   ├── diagrams/                       # Workflow poster, guide, and editable sources
│   └── instructions/
│       ├── project_context.md
│       ├── extraction_guidelines.md
│       └── ocr_development_plan.md
├── src/
│   ├── ingestion/
│   │   ├── separate_project_documents.py
│   │   └── document_pair.py
│   ├── extraction/
│   │   └── baseline_candidate_extractor.py
│   ├── comparison/
│   │   └── build_comparison_inventory.py
│   ├── ocr/
│   │   ├── models.py
│   │   ├── selection.py
│   │   ├── backend.py
│   │   ├── build_benchmark.py
│   │   ├── build_native_suggestions.py  # Optional diagnostic; not benchmark truth
│   │   ├── validate_benchmark.py
│   │   ├── rendering.py                  # Module 3 renderer and transforms
│   │   ├── render_pages.py               # Direct-PDF/benchmark render CLI
│   │   ├── paddle_backend.py             # Optional PaddleOCR adapter
│   │   ├── run_paddleocr.py              # Module 4 prediction CLI
│   │   ├── tiling.py                     # Module 5 tiling/deduplication
│   │   ├── run_tiled_paddleocr.py        # Module 5 large-sheet CLI
│   │   ├── regions.py                    # Module 6 region contracts/routing
│   │   ├── pp_structure_backend.py       # Selective table-structure adapter
│   │   ├── run_region_processing.py      # Module 6 CLI
│   │   ├── secondary_backend.py          # Verified crop/token contracts
│   │   ├── doctr_backend.py              # Optional lazy docTR backend
│   │   ├── tesseract_backend.py          # Optional TSV fallback/control
│   │   ├── disagreement.py               # Spatial alignment and review decisions
│   │   ├── run_secondary_ocr.py           # Module 7 CLI
│   │   ├── artifacts.py                   # Common token artifacts and cited rule candidates
│   │   └── integration.py                 # Module 8 confirmed-pair orchestrator
│   ├── evidence/
│   │   ├── rules.py                       # Explicit-text semantic rules; no spatial inference
│   │   ├── grounding.py                   # Source spans and independent literal checks
│   │   ├── continuations.py                # Narrow native footing sentence continuations
│   │   ├── applicability.py                # Literal bearing context; no governing-value choice
│   │   ├── schema.py                      # Shared geotechnical/structural record contract
│   │   ├── extract_evidence.py            # Module 9 CLI, integrity checks and review output
│   │   ├── validate_evidence.py           # Recheck grounding and artifact integrity
│   │   └── evaluate_evidence.py           # Module 10 independent-reference precision/recall
│   ├── evaluation/
│   │   ├── metrics.py                    # Text, polygon, critical-sequence and calibration metrics
│   │   └── run_evaluation.py             # Frozen development/holdout OCR comparison
│   └── pipeline/
│       └── run_pipeline.py
└── tests/                              # Mirrors the source responsibilities
    └── fixtures/ocr/                    # Artificial OCR unit-test inputs only
```

Keep source PDFs under `data/` and generated runs under `outputs/`. Both are ignored
by Git. OCR benchmark manifests and automatic references under `benchmarks/ocr/` are
small and versioned; source PDFs are referenced, not copied.

## 1. Environment setup

Run commands from the repository root. The repository is currently tested with Python
3.12.3.

```bash
python3 -m venv projenv
projenv/bin/python -m pip install --upgrade pip
projenv/bin/python -m pip install -r requirements.txt
projenv/bin/python -m unittest discover -s tests -v
```

Linux/macOS commands use `projenv/bin/python`. On Windows, use
`projenv\Scripts\python.exe`.

### Optional Tesseract

The legacy `--ocr` switch uses a selective Tesseract fallback through
PyMuPDF. Tesseract is a system dependency and is not installed by
`requirements.txt`.

```bash
tesseract --version
```

Missing Tesseract does not prevent separation, native-text extraction, comparison
inventory generation, or Module 2 benchmark validation.

### Optional PaddleOCR runtime

The primary Module 4 backend is intentionally separate from the baseline environment:

```bash
projenv/bin/python -m pip install -r requirements-ocr.txt
```

This installs the pinned CPU stack: PaddleOCR 3.7.0, PaddlePaddle 3.3.1, and
PaddleX 3.7.2. The first prediction run downloads the exact configured models to the
ignored `outputs/paddlex_cache/` directory. The baseline pipeline and tests do not
require these packages.

### Optional secondary OCR runtime

Module 7 uses docTR 1.1.0 with CPU PyTorch 2.8.0 and torchvision 0.23.0:

```bash
projenv/bin/python -m pip install -r requirements-ocr-secondary.txt
```

The requirements file selects Linux/Windows CPU wheels through the official PyTorch
index. On macOS, install `python-doctr==1.1.0`, `torch==2.8.0`, and
`torchvision==0.23.0` without the `+cpu` suffix. Python 3.11 or newer is required
by this docTR version. PaddleOCR and docTR remain optional and can coexist in `projenv`.
The verified combined environment passes `pip check`.

The first selected-region run downloads detector, recognizer, and crop/page orientation
weights into `outputs/doctr_cache/`. Tesseract TSV fallback/control requires the system
executable and language data; it adds no Python dependency. The old baseline
`--ocr` switch continues to use its existing PyMuPDF/Tesseract path.

## 2. Organize source data

A clean project can contain the two reports anywhere under its folder:

```text
data/my_project/
├── geotechnical_report.pdf
└── structural_report.pdf
```

A messy source folder may contain plans, specifications, addenda, administrative
files, duplicates, and report revisions. Preserve the received folder unchanged;
TRACE-C will classify it as a fallback.

Always quote paths containing spaces. The current Oaks dataset directory has a
trailing space, so use shell tab-completion or copy its path exactly:

```bash
"data/Oaks Stairway & Overlook Project "
```

## 3. Run the primary two-report pipeline

For the current structural-only development workflow, use:

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural "data/my_project/structural_report.pdf" \
  --project-id my_project \
  --output outputs/my_project_structural
```

Add `--page N` to force/bound OCR for a note or table page first. See the
[structural guide](docs/instructions/structural_only_extraction.md) for coverage,
raw/proposed/confirmed output meanings, table controls and resume options. The
command above has not been executed during this coding pass.

Explicit input is the recommended and authoritative mode:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/my_project/geotechnical_report.pdf" \
  --structural "data/my_project/structural_report.pdf" \
  --project-id my_project \
  --output "outputs/my_project"
```

Both report flags are required together. The files must be distinct PDFs and may not
be byte-identical.

Current development pair examples:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf" \
  --structural "data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf" \
  --project-id san_gabriel \
  --output outputs/san_gabriel_pair

projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/Oaks Stairway & Overlook Project /Specs/RMC22022_RFB_2026-01_Exhibit_D_Geotechnical_Reports.pdf" \
  --structural "data/Oaks Stairway & Overlook Project /Plans/Plans.pdf" \
  --project-id oaks_stairway_overlook_project \
  --output outputs/oaks_pair
```

These are development benchmark selections, not declarations about which construction
revision legally governs a project.

A nonempty output directory is rejected. Add `--overwrite` only for an intentional
rerun.

Useful options:

| Option | Meaning |
| --- | --- |
| `--geotechnical FILE` | Confirmed geotechnical PDF |
| `--structural FILE` | Confirmed structural PDF/drawing set |
| `--project-id ID` | Stable identifier for the explicit pair |
| `--separation-mode copy` | Copy pair files; safest default |
| `--separation-mode hardlink` | Save space on the same filesystem |
| `--native-text-threshold 80` | Mark low-native-text pages as OCR-required |
| `--max-candidates-per-side 20` | Limit references per comparison side |
| `--strict` | Stop on unreadable PDF/page failures |
| `--ocr` | Enable the current Tesseract fallback |
| `--ocr-engine paddle` | Run the integrated Modules 3–8 workflow (separate from legacy `--ocr`) |
| `--ocr-secondary doctr` | Selective secondary engine; `doctr` is the integrated default, with `tesseract` or `none` alternatives |
| `--ocr-tables` | Enable optional PP-StructureV3 table cells |
| `--ocr-full-structural` | Explicitly select the default unguided structural OCR behavior, subject to explicit page selectors |
| `--ocr-geotechnical-guided` | Opt into geotechnical-guided retrieval when processing a confirmed report pair |
| `--ocr-page ROLE:N` | Force and bound OCR to explicit 1-based pages; repeatable; omitted OCR-required pages go to review |
| `--ocr-cache PATH` | Render/tile/region cache; default `outputs/ocr_engine_cache` |
| `--ocr-resume-from PATH` | Reuse matching page/secondary checkpoints from a prior integrated run into a fresh output |
| `--ocr-paddle-cache PATH` | Primary/table models; default `outputs/paddlex_cache` |
| `--ocr-doctr-cache PATH` | Secondary models; default `outputs/doctr_cache` |
| `--ocr-language eng` | Tesseract language |
| `--ocr-dpi 300` | Tesseract render DPI |
| `--tessdata PATH` | Tesseract trained-data directory |
| `--overwrite` | Replace generated artifacts |

## 4. Use project-folder classification as fallback

When only a project folder is available:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  "data/my_project" \
  --output "outputs/my_project"
```

The existing separator scans nested PDFs, classifies them, detects byte-identical
duplicates, and writes its complete manifest. The core pipeline continues only if the
result contains exactly one geotechnical and one structural document.

If it finds zero or multiple candidates for either role, it stops with candidate
paths. Review:

```text
outputs/my_project/separated_documents/document_manifest.csv
```

Then rerun using explicit `--geotechnical` and `--structural` paths. This is the
preferred resolution for multiple versions because the software must not decide which
revision governs.

Classification-only operation remains available:

```bash
projenv/bin/python -m src.ingestion.separate_project_documents \
  "data/my_project" \
  --output "outputs/my_project/separated_documents"
```

Modes:

- `copy`: classify and copy files;
- `hardlink`: classify and hard-link files;
- `manifest`: write classification manifests without materializing PDFs.

For a known classification error, an override JSON maps paths relative to the project
folder:

```json
{
  "reports/geotechnical-final.pdf": "GEOTECHNICAL",
  "plans/structural-final.pdf": "STRUCTURAL_OR_DRAWING_SET",
  "administration/bid-form.pdf": "OTHER",
  "scans/unknown.pdf": "REVIEW_REQUIRED"
}
```

Valid values are `GEOTECHNICAL`, `STRUCTURAL_OR_DRAWING_SET`, `OTHER`, and
`REVIEW_REQUIRED`.

## 5. Pipeline outputs

```text
outputs/my_project/
├── separated_documents/
│   ├── confirmed_pair/
│   │   ├── geotechnical/
│   │   └── structural/
│   ├── selected/                     # Present in folder-fallback mode
│   ├── excluded/                     # Present in folder-fallback mode
│   ├── review_required/              # Present in folder-fallback mode
│   ├── document_pair_manifest.json
│   ├── document_manifest.csv
│   ├── document_manifest.jsonl
│   └── separation_summary.json
├── page_inventory.csv
├── evidence_candidates.jsonl
├── comparisons/
│   ├── comparison_inventory.csv
│   └── comparison_inventory.jsonl
└── pipeline_summary.json
```

`document_pair_manifest.json` is the authoritative input record. It stores:

- project identifier;
- selection method;
- one document per role;
- source path;
- SHA-256 hash;
- document ID; and
- materialized pair path.

Review outputs in this order:

1. `pipeline_summary.json`: input mode, errors, settings, counts.
2. `document_pair_manifest.json`: confirm the exact two PDFs and hashes.
3. `document_manifest.csv`: inspect fallback classification if used.
4. `page_inventory.csv`: inspect OCR need and page errors.
5. `evidence_candidates.jsonl`: inspect cited text, page, box, and value hints.
6. `comparison_inventory.csv`: inspect topics available for cross-checking.

## 6. Run individual processing stages

The full pipeline is recommended. Individual stages are useful for debugging.

### Baseline extraction

The extractor accepts a PDF, ZIP, or directory:

```bash
projenv/bin/python -m src.extraction.baseline_candidate_extractor \
  "outputs/my_project/separated_documents/confirmed_pair" \
  --output "outputs/my_project"
```

It writes `page_inventory.csv` and `evidence_candidates.jsonl`.

Optional current Tesseract fallback:

```bash
projenv/bin/python -m src.extraction.baseline_candidate_extractor \
  "outputs/my_project/separated_documents/confirmed_pair" \
  --output "outputs/my_project" \
  --ocr \
  --ocr-dpi 300
```

This fallback is not the robust OCR engine planned in Modules 3–8.

### Comparison inventory

```bash
projenv/bin/python -m src.comparison.build_comparison_inventory \
  --page-inventory "outputs/my_project/page_inventory.csv" \
  --candidates "outputs/my_project/evidence_candidates.jsonl" \
  --output "outputs/my_project/comparisons"
```

Current topics include bearing pressure, footing dimensions/embedment, compaction,
site class, seismic parameters, groundwater, settlement, expansive soil, lateral
pressure, foundation systems, and slab/subgrade coordination.

| Status | Meaning |
| --- | --- |
| `VALUE_CANDIDATES_ON_BOTH_SIDES` | Compatible value hints exist on both sides |
| `TEXT_CANDIDATES_ON_BOTH_SIDES` | Relevant text exists on both sides |
| `GEOTECHNICAL_ONLY` | Candidate found only in the geotechnical report |
| `DRAWING_ONLY` | Candidate found only in the structural report |
| `NOT_FOUND` | No candidate found on either side |

`comparison_possible: true` means a professional has material to compare. It does
not mean the values agree or the design complies.

## 7. OCR Module 2 benchmark

Module 2 evaluates OCR mechanics, not engineering correctness.

It contains two kinds of real-document test material:

1. `NATIVE_TEXT_CONTROL`: pages with automatic embedded-text and polygon references.
2. `OCR_REQUIRED`: difficult pages marked honestly as `UNSCORED_CHALLENGE`.

No government professional must label every production page. Image-only challenge
pages are not falsely marked empty and do not become fake truth.

Current verified corpus:

| Item | Count |
| --- | ---: |
| Confirmed projects | 2 |
| Source documents | 4 |
| Selected source pages | 14 |
| Automatic native controls | 4 |
| Unscored OCR challenges | 10 |
| Automatic reference blocks | 331 |
| Development project | San Gabriel |
| Holdout project | Oaks |

These are historical Module 2 split labels. Oaks has since been exposed and is
authorized for regression development; it must not be reported as a fresh blind test.
Do not change that frozen historical corpus to manufacture a new holdout result.

Rebuild after generating both pair outputs:

```bash
projenv/bin/python -m src.ocr.build_benchmark \
  --pipeline-output outputs/san_gabriel_pair \
  --pipeline-output outputs/oaks_pair \
  --holdout-project oaks_stairway_overlook_project \
  --output benchmarks/ocr \
  --overwrite
```

Run the strict readiness gate:

```bash
projenv/bin/python -m src.ocr.validate_benchmark \
  --benchmark benchmarks/ocr \
  --workspace . \
  --report benchmarks/ocr/validation_report.json \
  --require-ready
```

The expected exit status is `0`, with:

- `benchmark_ready: true`;
- `structurally_valid: true`;
- no errors or warnings;
- each project entirely in one split;
- exactly one geotechnical and one structural source per project;
- valid hashes, dimensions, rotations, references, and polygons.

Passing Module 2 means the real-document evaluation corpus is ready. It does not mean
OCR is already accurate. Module 3 renders the genuine source pages; Module 4 produces
OCR predictions; later evaluation will measure predictions against the known
references.

Controlled engineering notation exists separately under `tests/fixtures/ocr/`. Those records are artificial unit-test inputs only. They are not part of the benchmark, cannot enter evidence extraction or comparison outputs, and their future metrics must be reported separately from real-document performance.

See [benchmarks/ocr/README.md](benchmarks/ocr/README.md).

## 8. OCR Module 3 rendering

Module 3 converts PDF pages into deterministic, high-resolution RGB PNGs before an
OCR backend is introduced. It supports 300 and 400 DPI, rotated pages, exact
pixel-to-PDF transforms, content-addressed caching, source-hash checks, blank-page
flags, and a configurable pixel-count guard.

Render only the development benchmark at the recommended starting resolution:

```bash
projenv/bin/python -m src.ocr.render_pages \
  --benchmark-manifest benchmarks/ocr/benchmark_manifest.jsonl \
  --workspace . \
  --split DEVELOPMENT \
  --dpi 300 \
  --output outputs/ocr_renders/development_300
```

`DEVELOPMENT` is the default split. Rendering Oaks requires an explicit
`--split HOLDOUT`; do not use it for tuning. A repeated identical command reports
cache hits and verifies each cached PNG hash before reuse.

Render selected pages from one PDF:

```bash
projenv/bin/python -m src.ocr.render_pages \
  --pdf "data/my_project/structural_report.pdf" \
  --page 1 \
  --page 2 \
  --dpi 400 \
  --output outputs/ocr_renders/structural_400
```

Each output directory contains:

```text
render_manifest.jsonl             # Run-level records and benchmark provenance
cache/
├── render-<stable-key>.png        # OCR-ready page raster
└── render-<stable-key>.json       # Hashes, geometry, rotation, DPI, and checks
```

Coordinates use `ROTATED_PAGE_POINTS`: the displayed page's top-left is `(0, 0)`,
x increases rightward, and y increases downward. Metadata stores the actual raster
width and height so pixel/PDF transforms account for renderer rounding.

The default 160-million-pixel limit prevents unexpectedly large in-memory renders.
`--max-pixels` may be raised only when the machine has enough memory. Module 5 provides
overlapping tiled processing for very large sheets.
The limit applies equally to fresh, cached and `refresh` renders. An over-budget
request fails before cache lookup or raster allocation; it does not erase an existing
cached image. A sufficient later limit reuses the same content-addressed image.

## 9. OCR Module 4 PaddleOCR backend

Module 4 reads only Module 3 render artifacts. It emits contract-valid OCR tokens with
text, recognition confidence, separately measured detection confidence, quadrilateral
page polygons, text-line orientation, and exact model/configuration provenance.

Run the development renders:

```bash
projenv/bin/python -m src.ocr.run_paddleocr \
  --render-manifest outputs/ocr_renders/development_300/render_manifest.jsonl \
  --workspace . \
  --device cpu \
  --model-cache outputs/paddlex_cache \
  --output outputs/ocr_predictions/development_300
```

For a bounded smoke test, add `--render-id render-...`; repeat the flag to select
several pages. Oaks now requires an explicitly authorized exposed-regression run;
the historical manifest still protects its hashes by default.

Each output directory contains:

```text
paddleocr_page_results.jsonl      # Page status, warnings, and nested tokens
paddleocr_tokens.jsonl            # Flat token stream for later modules
paddleocr_run.json                # Config, package/model hashes, inputs, and counts
```

The frozen default uses `PP-OCRv6_medium_det`, `PP-OCRv6_medium_rec`, and
`PP-LCNet_x1_0_textline_ori`. PaddleOCR's combined result does not expose a detection
score in the tested runtime, so TRACE-C performs a second official text-detection pass
and matches its real scores to recognition polygons. It never invents a missing
confidence; an unmatched score creates a warning and a `PARTIAL` page result.

CPU oneDNN/MKLDNN is disabled by default because the pinned PaddlePaddle 3.3.1 runtime
can fail in that path. Use `--enable-mkldnn` only after verifying it on the exact
machine. Large structural sheets are slow and the whole-page detector is capped at a
4,000-pixel side. Use Module 5 tiling for large drawings and small annotations.

Module 4 passing means that prediction, provenance, failure isolation, and repeatability
work. It does not establish perfect transcription, evidence extraction, comparison
accuracy, or engineering compliance.

## 10. OCR Module 5 large-sheet tiling

Module 5 divides each verified Module 3 raster into deterministic overlapping tiles,
runs Module 4 on each nonblank tile, translates every polygon back to the original
page coordinates, and conservatively merges overlap duplicates. The default is
2048-by-2048 pixels with 256-pixel overlap in both directions.

Run tiled OCR on one or more development renders:

```bash
projenv/bin/python -m src.ocr.run_tiled_paddleocr \
  --render-manifest outputs/ocr_renders/development_300/render_manifest.jsonl \
  --render-id render-... \
  --workspace . \
  --device cpu \
  --model-cache outputs/paddlex_cache \
  --tile-cache outputs/ocr_tile_cache \
  --output outputs/ocr_predictions/tiled_development
```

Omit `--render-id` only when every page in the manifest should be processed. The CLI
prints each tile before inference so a long CPU run remains observable. Tile images
and metadata are content-addressed and hash-validated on reuse.

Each output directory contains:

```text
tiled_page_results.jsonl          # Merged page results and duplicate groups
tiled_tokens.jsonl                # Final unique page-coordinate tokens
tile_results.jsonl                # Per-tile status, bounds, hashes, and counts
tiled_run.json                    # Frozen tile/OCR settings and model provenance
```

Two detections are merged only when normalized text similarity and quadrilateral
overlap pass their configured thresholds. The higher-confidence source token is
retained with its `tile_id`; duplicate source IDs remain recorded for audit. Final
token IDs are regenerated deterministically and checked for uniqueness.

On the 12,600-by-9,000-pixel San Gabriel structural development sheet, Module 5
created 35 tiles and verified all 35 cache hashes. A real dense title-block tile
completed with 16 tokens; every token retained detection confidence, orientation,
page coordinates, and its source tile ID, with no warnings. An adjacent tile produced
17 tokens but contained no shared overlap detection, so no real duplicate-removal
claim is made from that pair. Controlled tests verify improved small-annotation recall
and exactly-once border retention.

CPU inference remains expensive because each tile uses recognition plus a separate
detection-confidence pass. The attempted full 35-tile verification was deliberately
stopped rather than reported as complete; on this machine one dense tile took roughly
90 seconds. This is an operational limitation, not an OCR-accuracy result.

## 11. OCR Module 6 region-aware processing

Module 6 consumes Module 4 or Module 5 page-result JSONL, groups tokens into
engineering-aware regions, and routes each region as one of:

- `GENERAL_NOTES` → normal PaddleOCR text;
- `TABLE_OR_SCHEDULE` → selective PP-StructureV3 table processing;
- `TITLE_OR_REVISION_BLOCK` → normal PaddleOCR text;
- `PLAN_DETAIL_SECTION` → tiled drawing text; or
- `OTHER_TEXT` → normal PaddleOCR text.

Run deterministic region detection without loading PP-StructureV3:

```bash
projenv/bin/python -m src.ocr.run_region_processing \
  --ocr-pages outputs/ocr_predictions/tiled_development/tiled_page_results.jsonl \
  --output outputs/ocr_regions/development
```

Enable table-cell extraction only when routed table/schedule regions exist:

```bash
projenv/bin/python -m src.ocr.run_region_processing \
  --ocr-pages outputs/ocr_predictions/tiled_development/tiled_page_results.jsonl \
  --render-manifest outputs/ocr_renders/development_300/render_manifest.jsonl \
  --workspace . \
  --enable-pp-structure \
  --model-cache outputs/paddlex_cache \
  --region-cache outputs/ocr_region_cache \
  --output outputs/ocr_regions/development_structured
```

PP-StructureV3 is lazy: it is not initialized if no table region is routed. Its
generic labels are preserved as `source_label`, but TRACE-C maps them into its own
engineering region types. Formula, chart, seal, document-unwarping, and unrelated
region models are disabled for the selective table path.

Each output directory contains:

```text
region_page_results.jsonl         # Per-page status, warnings, and counts
ocr_regions.jsonl                 # Region polygons, routes, source labels, token IDs
region_tokens.jsonl               # Tokens with region ID/type/polygon provenance
table_cells.jsonl                 # Cell text, row/column, spans, polygon, token IDs
region_run.json                   # Frozen settings, hashes, packages, and counts
```

Table rows and columns are derived from PP-StructureV3's HTML and matched to its real
cell boxes and OCR scores. Missing or misaligned scores never produce fabricated OCR
tokens; the page becomes `PARTIAL`. If table processing is not enabled, a routed table
also receives `TABLE_STRUCTURE_NOT_ENABLED` and cannot be reported as complete.

Real San Gabriel smoke checks classified all 16 title-area tokens with region polygons:
13 title/revision tokens and three general-note-heading tokens. A real geotechnical
page retained all 110 tokens as ordinary report text after structural-only `table` and
`plan` keyword false positives were removed. Structured table row/column preservation
is currently verified with controlled PP-StructureV3-schema tests; the large official
table model stack has not yet been run on a real structural schedule. This is not a
claim of table-extraction accuracy.

## 12. OCR Module 7 secondary readings and review decisions

Module 7 reads a Module 6 output directory together with its matching Module 3 render
manifest. It selectively rereads regions containing low-confidence text, critical
numbers/units/symbols, possible site/soil classification codes, engineering criteria,
or schedules. Ordinary confident prose stays `UNCHECKED`; the secondary engine is
not loaded when no region is selected.
This remains usable as a standalone OCR stage. Module 8 also invokes it from the
confirmed-pair pipeline when `--ocr-engine paddle` is enabled.

Run secondary OCR after Modules 4/5 and 6:

```bash
projenv/bin/python -m src.ocr.run_secondary_ocr \
  --regions outputs/ocr_regions/development \
  --render-manifest outputs/ocr_renders/development_300/render_manifest.jsonl \
  --workspace . \
  --backend doctr \
  --model-cache outputs/doctr_cache \
  --region-cache outputs/ocr_region_cache \
  --output outputs/ocr_secondary/development
```

For a bounded run, repeat `--region-id region-...` for IDs from `ocr_regions.jsonl`.
Explicit IDs also force rereading a normally skipped region. Omit the flag for normal
selective processing. `--low-confidence-only` disables proactive high-value checks,
but still selects critical tokens below the critical confidence threshold.

Add `--tesseract-fallback` to retry with Tesseract only when docTR fails or returns no
text. A successful conflicting docTR reading always remains a conflict. To run the
Tesseract control directly, replace `--backend doctr` with `--backend tesseract`.
Use `--language eng` and `--tessdata PATH` for nondefault language-data locations.

The alignment compares overlapping page polygons, including one primary line against
several secondary words. Case and whitespace are normalized; signs, commas, decimals,
feet/inch marks, units, and engineering punctuation remain significant. Identical text
at separate locations cannot establish agreement. Every secondary word retains its
crop-to-page polygon and actual engine recognition score.

| Review action | Meaning |
| --- | --- |
| `KEEP_PRIMARY` | Exact normalized agreement and both readings meet the applicable confidence threshold; retain original primary token IDs |
| `REVIEW` | Conflicting or unmatched readings, or low-confidence agreement; no token is chosen |
| `ABSTAIN` | Secondary processing failed or neither engine supplied confirmable text; no token is chosen |
| `UNCHECKED` | Region was skipped; no independent confirmation is claimed |

The default recognition-confidence thresholds are 0.90 for ordinary text and 0.95
for critical readings. These are conservative development settings, with calibration
reserved for Module 10. Detector scores are preserved separately when provided.
Higher confidence never wins a numerical conflict automatically. `KEEP_PRIMARY`
records an OCR agreement decision, not verified engineering evidence.

Each output directory contains:

```text
secondary_page_results.jsonl      # Upstream status and secondary check coverage
secondary_region_results.jsonl    # Selection reasons, attempts, errors, crop hashes
secondary_tokens.jsonl            # Secondary hypotheses with word/page provenance
ocr_comparisons.jsonl             # Both readings, token IDs, agreement, review action
primary_token_decisions.jsonl     # Decision for every primary token, including unchecked
secondary_run.json                # Input hashes, settings, versions, loaded-model hashes
```

Review the region attempts first, then `ocr_comparisons.jsonl` for `REVIEW`/`ABSTAIN`.
The input Module 6 artifacts remain unchanged. Module 6 table-cell structure remains
authoritative for provenance; secondary words do not invent new cell rows or columns.
Failures are isolated by region and recorded as partial page coverage. Existing
upstream failure/review states are preserved.

Holdout renders are skipped before crop creation or model initialization. Only the
final evaluation stage should use `--allow-holdout`. The default 16-million-pixel crop
guard stops oversized requests explicitly; use smaller upstream regions instead of
silently shrinking small drawing annotations.

Real San Gabriel checks used a geotechnical identifier region and the already produced
structural title-area tokens. The geotechnical check returned seven docTR words:
one extra-dash conflict and one exact identifier reading with low confidence both
went to review. The structural title region returned 28 secondary words, with three
primary-reading agreements retained and ten readings sent to review. The remaining
three general-note-heading tokens were unchecked by the selective policy. Two repeated
real identifier runs produced byte-identical artifacts. Local final-check examples are
under `outputs/module7_geotech_final/` and `outputs/module7_structural_final/` (ignored
generated artifacts). These are bounded runtime/provenance checks, not corpus-wide
OCR-accuracy scores. Tesseract TSV
conversion and fallback behavior are verified with controlled tests; its system
executable was unavailable for a real Tesseract run on this machine. Oaks was not used
for secondary inference.

## 13. OCR Module 8 integrated workflow

Module 8 joins reliable native text and Modules 3–7 for the confirmed report pair.
It reuses the baseline concept/value rules for candidate retrieval and the existing
comparison inventory. Module 9 is a separate opt-in stage described below; Module 8
alone does not perform semantic extraction, VLM reasoning, engineering validation
or Module 10 accuracy calibration.

First install the optional primary and secondary runtimes described in Section 1.
The recommended integrated command is:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/my_project/geotechnical_report.pdf" \
  --structural "data/my_project/structural_report.pdf" \
  --project-id my_project \
  --output outputs/my_project_ocr \
  --ocr-engine paddle
```

The folder-classification fallback accepts the same integrated flags once it resolves
exactly one document per role. Do not combine `--ocr-engine paddle` with legacy `--ocr`.
Omitting both retains the original native-only extraction behavior and baseline
CSV/candidate schema.

Processing order:

1. Confirm original source hashes and authoritative document roles.
2. Assess native text and uncovered raster regions per page using Module 1. Sufficient
   native title text no longer certifies unread raster notes. Reliable embedded text skips rendering
   and optional model initialization. Its tokens have `confidence: null`; an OCR
   confidence score cannot be invented for native text.
3. By default, extract each report independently. With `--ocr-geotechnical-guided`,
   process geotechnical pages first and save a provisional evidence/topic retrieval
   plan. Search OCR-required large structural sheets at 48 DPI for those concepts
   and synonyms, not exact geotechnical values. This preview is localization only:
   its tokens never become final evidence. Missing/failed/empty searches fall back
   to full-sheet OCR. Hits prioritize high-resolution tiles; deferred tiles remain
   unresolved, and targeted partial coverage cannot verify absence. Explicit page
   selectors disable guided tile targeting for a controlled full-page check.
4. Render selected unreliable pages at 300/400 DPI with Module 3. Sheets whose longest
   displayed side is at least 1,440 PDF points use Module 5 tiling; other pages use
   Module 4 whole-page OCR. Actual scores, engine/model identity and geometry survive.
   Overlapping, conflicting line fragments are re-read from original pixels in
   bounded crops. Unresolved seams remain review-only; digits are never guessed or
   chosen by highest confidence. Deduplication now requires normalized exact text.
5. Run bounded, column-aligned Module 6 region grouping, optional ruled-grid
   localization/table structure, and Module 7 independent readings. A prose reference
   to a table no longer turns a whole notes column into a table region. Table claims
   require explicit checked cells, unambiguous headers/units and row labels. Missing
   cells and ambiguous spanning headers are not filled. Applicability remains unresolved.
6. Export common observations and rule-based candidates with source token IDs; feed
   those candidates into the existing comparison inventory.

For a bounded real development check:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf" \
  --structural "data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf" \
  --project-id san_gabriel \
  --output outputs/module8_san_gabriel_check \
  --ocr-engine paddle \
  --ocr-page geotechnical:3
```

An explicit `--ocr-page` both forces that page (including a reliable native control)
and restricts expensive OCR to selected pages. Other reliable pages still use native
text; other OCR-required pages are `OCR_PAGE_NOT_SELECTED`, not successful OCR.
Repeat the flag for more pages. Omit it for automatic processing of every eligible
page. Full structural sheets can be very slow on CPU: one sheet can require dozens
of tiles and selective secondary regions. A bounded check is not a full-project run.

Optional settings:

- `--ocr-secondary none`: primary/region-only run; readings remain `UNCHECKED`,
  and low-confidence tokens still go to review.
- `--ocr-secondary tesseract`: use the installed Tesseract control instead of docTR.
- `--ocr-tesseract-fallback`: retry docTR failures/empty readings with Tesseract;
  never retry a successful conflict merely to find a preferred value.
- `--ocr-tables`: enable optional table processing. Default backend is PP-StructureV3
  (separate models/runtime needed; not tested in the new crop run).
- `--ocr-tables --ocr-table-backend ruled`: use visible closed grid cells and existing
  OCR readings, without downloading table models. Unclosed grids, crossing readings,
  missing/ambiguous units and unconfirmed headers remain unresolved. This is not
  PP-Structure validation or general-purpose unruled-table understanding. The standalone
  `src.ocr.run_region_processing` command provides `--enable-ruled-tables` instead;
  it requires `--render-manifest` and cannot be combined with `--enable-pp-structure`.
- `--ocr-full-structural`: explicitly select the default unguided behavior. This does not
  force OCR of every reliable native page or override explicit `--ocr-page` bounds.
  Use this for later full-coverage comparison against guided runs. It has not been
  executed for the new coding pass.
- `--ocr-max-pixels` / `--ocr-max-crop-pixels`: explicit allocation guards; no silent
  downscaling. Defaults are 160 million page pixels and 16 million crop pixels.
- `--ocr-allow-holdout`: explicit evaluation/exposed-regression authorization only. Known holdout source hashes are
  protected across the whole document before rendering or inference, even if the
  file is renamed. Protection uses the repository benchmark manifest; new projects
  are not automatically designated holdout. Do not use it without authorization,
  and do not call an exposed Oaks rerun blind validation.

Integrated output adds these files beside the compatible baseline outputs:

The new `ocr_stages/targeting/` directory records the geotechnical prepass,
retrieval plan, per-page search results and locator images. `ocr_page_inventory.csv`
adds uncovered raster fraction and structural-search coverage. Comparison JSONL/CSV
exposes `coverage_status` and `absence_verified: false`; candidate availability is
not a demonstrated absence or compliance decision. Module 9 preserves requirement
and table context with citations, but unresolved applicability is not comparison-ready.
Optional grid localization uses the installed OpenCV runtime; failure is logged and
does not trigger downloads. Structured table processing still requires `--ocr-tables`
and its optional models. New code/settings invalidate old inference checkpoints;
start a fresh run when testing is authorized rather than claiming old artifacts
validate the new behavior.

```text
ocr_page_inventory.csv          # Page selection, source hash, status and warnings
ocr_tokens.jsonl                # Native + primary + secondary observed hypotheses
ocr_review_queue.jsonl          # Page/token/reading failures and disagreements
ocr_run_summary.json            # Frozen settings, counts, models and artifact hashes
ocr_stages/
├── render_manifest.jsonl
├── primary_page_results.jsonl
├── page_runs/                  # Page results, tile results and duplicate audit
├── regions/                    # Module 6 regions, token and table-cell artifacts
└── secondary/                  # Module 7 artifacts, when enabled and applicable
```

Coordinates consistently use `ROTATED_PAGE_POINTS`, including native PDF blocks on
rotated sheets. Native glyph boxes can extend beyond a page edge: the visible polygon
is clipped to the page, `native_unclipped_polygon_pdf` preserves the original bounds,
and affected tokens request review rather than failing or losing the whole page.
Tokens retain original source paths, SHA-256, role, document/page,
engine/model, polygon, and available region/tile/table identity. `hypothesis_role`
distinguishes `PRIMARY`, `SECONDARY`, and unreliable `NATIVE_FALLBACK` fragments.
Fallback native fragments are inspectable but are not fed into value retrieval.
Secondary hypotheses do not replace primary text or invent table rows/columns.

Candidates remain `CANDIDATE` with `requires_semantic_validation: true`, including
`KEEP_PRIMARY` OCR agreement. `REVIEW`/`ABSTAIN` candidates retain text and citations
but expose no `extracted_values` to the comparison inventory. High-confidence
`UNCHECKED` readings may supply provisional rule value hints; this is not independent
confirmation. Unprocessed tables and low-confidence unchecked tokens cannot supply
value hints. Comparison JSON preserves token IDs, polygons and review actions.

Read `ocr_run_summary.json` first, then the review queue and page inventory. Inspect
Module 7 attempts and both readings before trusting numerical text. `needs_ocr` stays
true for failed, partial or review-required OCR pages; character count alone cannot
clear an unresolved failure. Successful files are atomically written even when other
pages/regions fail. `--strict` returns failure for failed pages after preserving
completed artifacts, comparisons and summaries. Review/partial status must still be
inspected separately. Completed pages and secondary-region attempts are saved
incrementally under `ocr_stages/checkpoints/`. To restart, keep exactly the same
pair/settings/cache and add `--ocr-resume-from outputs/previous_run` with a fresh
`--output outputs/restarted_run`. Do not overwrite the resume source. Original PDFs,
cached raster files and models must remain available. Input/config/code/runtime/
model changes invalidate checkpoints. Successful inference is reused even when
its OCR agreement requires review; failed/interrupted attempts are recorded but retried.
Native/skipped pages are also checkpointed. The final summary records reused pages.
An interrupted directory without the final summary is not a completed evidence run.
An incomplete current page's tile inference and optional table enrichment are not
yet independently resumable; they can run again. Forced process termination cannot
write a new failure record, but earlier atomic checkpoints survive. Use a fresh
output or intentional `--overwrite` for a full rerun, and a
fresh output when switching from integrated OCR back to the legacy/native path.

Verification: the full suite passes **259 tests**, including 28 controlled Module 8
tests. A real San Gabriel pair run under `outputs/module8_san_gabriel_final/` produced
165 page records, 14,774 observations and 581 rule candidates. One forced development
page supplied 110 primary tokens and 169 docTR words; 31 spatial reading groups
retained primary OCR and 66 requested review. Two other OCR-required pages were
explicitly skipped, and page-edge native labels remained reviewable without losing
their page. There were no failed pages. All token/candidate/review citations, visible
page bounds, original-source hashes and exported artifact hashes were checked.
The benchmark readiness gate also passes with no errors or warnings. These results
verify integration and traceability, not transcription/evidence accuracy or complete
structural-sheet OCR. Real structured-table and Tesseract accuracy remain unevaluated.

Detailed verification status and real-run limits are recorded in the OCR development plan.
Oaks was excluded from development tuning for the original Module 10 evaluation.
It is now exposed and authorized for regression development, not blind validation;
the original frozen results remain distinct from later fixes and full-project OCR.

## 14. OCR Module 9 grounded evidence extraction

Module 9 consumes a completed integrated Module 8 run, not legacy candidates alone.
It turns explicit statements into normalized, source-cited observations using local
rules. It uses only the base dependencies: no new models, paid API or VLM is called.
Both report roles share the same JSON record contract.

To use the existing development artifacts without rerunning expensive OCR:

```bash
projenv/bin/python -m src.evidence.extract_evidence \
  outputs/module8_san_gabriel_final \
  --output outputs/module9_san_gabriel

projenv/bin/python -m src.evidence.validate_evidence \
  outputs/module9_san_gabriel
```

These local output folders are ignored by Git and may not exist on another machine.
First run Section 13's bounded San Gabriel command to create your own Module 8
artifacts, then pass that output directory to this command. Run from the repo root
or supply `--workspace /absolute/path/to/TRACE-C` to resolve original source paths
and the benchmark manifest. Original PDFs must remain available and hash-identical.
Use a fresh destination or intentional `--overwrite` to rerun. Unrelated files,
symlinks, source PDFs and overlapping input/output directories are protected.

For a new end-to-end run, append `--extract-evidence` to the integrated command:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/my_project/geotechnical_report.pdf" \
  --structural "data/my_project/structural_report.pdf" \
  --project-id my_project \
  --output outputs/my_project_evidence \
  --ocr-engine paddle \
  --extract-evidence
```

The folder-classification fallback also accepts this flag. It requires
`--ocr-engine paddle` because legacy outputs lack the required token citations.
Oaks document hashes remain protected by default, even if files are renamed.
For explicitly authorized final evaluation only, standalone Module 9 accepts
`--allow-holdout`, and the integrated pipeline passes `--ocr-allow-holdout` through
to evidence extraction. The evidence summary records that authorization; its
validator can then recheck the same run. Never use either flag for tuning.
Disabling Module 9 on a rerun
requires a fresh destination so old evidence cannot appear current.

Standalone output, or `normalized_evidence/` inside an end-to-end pipeline output:

```text
normalized_evidence.jsonl          # FOUND, AMBIGUOUS and ABSTAIN records
evidence_review_queue.jsonl        # Exactly the unresolved records
evidence_extraction_summary.json   # Source pair, input/output hashes, counts and limits
```

Supported explicit-text families are bearing pressure, minimum footing width,
footing embedment, foundation elevation, compaction, site class, seismic parameters
(`Ss`, `S1`, `SDS`, `SD1` with explicit `g`), concrete strength, reinforcement bar size
and spacing, slab thickness, quoted slab/foundation instructions, and explicit
sheet/detail/section/revision references. Reference labels are also searched within
primary tokens because they often have no baseline candidate. Repeated section
references may identify standards or report sections, not necessarily drawing cuts;
their target/applicability is not inferred.

Each record preserves project/role, document/source SHA-256, page/sheet when known,
source candidate/token IDs, original context, a literal quote, raw value/unit and
qualifier, normalized value/unit, and token character-span/polygon citations. Span
offsets refer to each token after whitespace normalization, not the original PDF
byte stream. Polygons locate whole source tokens, not individual glyphs. Native
confidence remains `null`. Canonical numeric values are exact decimal strings:
feet become inches, ksi becomes psi, percentages use `%`, and `#` bar sizes use
`US_bar_number`. Other supported pressure units remain distinct; no kPa/psi
approximation is introduced. Source notation and precision remain in `raw_value`.

Status meanings:

- `FOUND`: explicit wording passed literal grounding and upstream reading checks.
  It does **not** mean verified engineering evidence or guaranteed correct OCR.
- `AMBIGUOUS`: competing values need context resolution. Normalized value/unit are
  `null`; cited raw proposals remain reviewable.
- `ABSTAIN`: missing/unsupported statements, units or provenance; conditional,
  negated or unsafe readings; or unsupported associations. Normalized value/unit
  are `null` with an explicit reason. Broad baseline topics outside Module 9's
  families also remain visible as unsupported abstentions.

Unresolved `REVIEW`/`ABSTAIN`/`UNCHECKED` OCR and secondary/native-fallback hypotheses
cannot become `FOUND`. Multi-token claims require an explicit common line or table
cell, except the narrowly supported native footing continuation described below;
nearby text alone is not sufficient. Header-only table text, unlabelled dimensions,
architectural feet/inch marks, fractions, mixed dimensions, signed elevations and
spatial footing/grid/detail associations currently abstain. An OCR region with no
reliable line/cell identity may therefore abstain even when its words look readable.
Quoted notes are text evidence, not quantities. `comparison_ready` identifies a
supported grounded value that can be considered for comparison; applicability still
requires engineering review. It never means documents match or comply. The existing
`comparisons/` inventory still consumes baseline retrieval candidates; it is not
silently replaced with normalized evidence or automatic PASS/FAIL decisions.

Verification: 53 controlled Module 9 tests cover all supported families, exact unit
conversion, tampered values/units/citations, competing values, unsafe hypotheses,
cross-line association, hash/source/holdout/overwrite guards, reproducibility and
pipeline integration. Artificial cases stay exclusively in tests. A real extraction
from the existing San Gabriel Module 8 artifacts produced **648 records: 81 FOUND
and 567 ABSTAIN**. The FOUND set contains 11 numeric/category observations, two
quoted foundation notes and 68 explicit references. It correctly retains the
structural page 14 concrete strength of 4500 psi separately from rebar yield
strength, and geotechnical bearing statements of 1500/2000 psf with their own
citations/context. Those different criteria are not automatically contradictory.
At initial Module 9 verification, all FOUND values/units/citations and artifact/source
hashes passed; repeated extraction was byte-reproducible. This is a grounding gate, not
evidence precision/recall or full structural-drawing accuracy. Module 10's evaluation
tools are described below; VLM/spatial reasoning remains unimplemented.

Citation hardening reconstructs the exact ordered citation list from the declared
source tokens and observation span. All copied fields (including null model/region/
table metadata), character offsets, polygons and document/page identities must
match. Altered metadata is rejected even when output hashes are recomputed.
This is provenance validation, not proof that OCR or engineering interpretation is
correct. Existing legitimate artifacts remain compatible; no OCR rerun is required
to recheck them with the validation command above.

Compaction hardening now preserves adjacent `approximately`, `approx.`, `about`,
`roughly`, minimum/maximum and lower-bound qualifiers in the literal quote/citations.
It never turns `maximum dry density` (the test basis) into a maximum requirement.
Explicit laboratory, direct-shear, remolded/remoulded-sample or specimen context
causes `ABSTAIN` with `NON_DESIGN_LABORATORY_CONTEXT`, null normalized value/unit,
`comparison_ready: false`, and
`applicability: LABORATORY_OBSERVATION_NOT_DESIGN_REQUIREMENT`. Raw values, qualifiers
and original context remain visible in the review queue. Mixed lab/design text within
one source passage conservatively goes to review; field density testing alone does
not exclude a construction requirement. This local rule is not complete semantic
context understanding, and missing context in another block is not inferred.

Regenerate Module 9 into a fresh destination from the same Module 8 observations
to apply these new rules; no OCR rerun is needed. Historical evidence that accepted
laboratory compaction as FOUND will now fail validation and must not be reused as
current evidence. Local regression outputs are
`outputs/system_testing/reliability_st002_san_gabriel/` (648 records, 80 FOUND /
568 ABSTAIN) and `outputs/system_testing/reliability_st002_oaks/` (677 records,
152 FOUND / 525 ABSTAIN). The four reported approximate lab cases move to review;
the Oaks page-17 backfill requirement is retained. Both runs pass integrity validation,
not independent accuracy evaluation. The baseline `comparisons/` inventory still
contains provisional retrieval candidates; this change does not turn it into a
normalized-evidence comparison engine.

Footing hardening recognizes explicit wording such as `foundations should be embedded`
and `isolated pad foundations should be a minimum ... in width`. It also retrieves
the specific compound sentence `foundations ... embedded ... below adjacent grade
... and be a minimum ... in width` when that sentence is split into two adjacent,
same-page geotechnical native-text blocks. The full explicit grammar must span the
boundary; page/source identity, aligned columns and a small vertical gap are required.
Both token IDs, character spans and original polygons remain cited; line IDs are not
invented. Tables, OCR hypotheses, uncertain readings, cross-page joins, intervening
blocks and unrelated/new paragraphs are excluded. This is not a general paragraph
stitcher: unsupported split layouts still abstain. The validator independently
reconstructs permitted continuation candidates from source tokens.

Fresh downstream regression runs at `outputs/system_testing/reliability_st003_san_gabriel/`
and `outputs/system_testing/reliability_st003_oaks/` retain the compaction fixes and pass
integrity validation. San Gabriel now yields 649 records (85 FOUND / 564 ABSTAIN),
including page-20 isolated-pad embedment of 12 inches and width of 24 inches, and
page-19 continuous-foundation embedment/width of 12 inches each. Oaks yields 677
records (154 FOUND / 523 ABSTAIN), recovering explicit embedment on pages 15 and 54.
Two San Gabriel continuation candidates were generated from real tokens; Oaks used
none. These are source-backed regression checks, not measured full-document recall.
No OCR inference or original-source/benchmark change was required.

Bearing records now include `applicability_context`: literal section labels,
same-page native header-date observations, foundation-type mentions in the design
clause, design clauses (including explicit dimensions/loading) and immediately
attached adjustment clauses. Every item has exact source-token/character/polygon
citations. New numbered subsections stop condition capture; nearby unrelated dates,
foundation labels and conditions are not inherited. Header dates are observations,
not a decision about the legally governing report. Missing, truncated, conflicting
or unsafe context has explicit unresolved reasons.

All bearing applicability remains `UNRESOLVED`, with `comparison_ready: false`,
even when the numeric reading is FOUND. No maximum/increment is applied, no latest
date wins automatically, and no project-wide bearing value is selected. Other
evidence families retain their existing readiness meaning. Regenerate historical
Module 9 outputs into a fresh folder: bearing records without this context no longer
pass the current validator. No OCR rerun is required.

The current `outputs/system_testing/reliability_st004_{san_gabriel,oaks}/` runs keep
the previous counts and pass integrity validation. Oaks page 14 retains 4,000 psf,
section 5.3.1.1, the October 11, 2016 header date, footing dimensions and adjustment
clauses; page 53 separately retains 3,000 psf, section 5.3.1.1 and September 11, 2019.
San Gabriel retains the March 31, 2022 header date and `a. Design Values:` labels,
but its split bearing passages do not explicitly contain foundation type or all
loading conditions. Those fields remain unresolved instead of borrowing neighboring
paragraphs. Professional applicability resolution and complete accuracy evaluation
remain future work.

## 15. OCR Module 10 evaluation, calibration and hardening

This stage measures what the available references actually support. It does not
turn unknown OCR output or Module 9 predictions into ground truth. The two-report
production input contract is unchanged; evaluation references are development QA
assets, not documents that government users must label during operation.

Run development first, then the holdout using its completed freeze:

```bash
projenv/bin/python -m src.evaluation.run_evaluation \
  --phase DEVELOPMENT \
  --output outputs/module10/development_final

projenv/bin/python -m src.evaluation.run_evaluation \
  --phase HOLDOUT \
  --frozen-policy outputs/module10/development_final/frozen_policy.json \
  --output outputs/module10/holdout_final
```

Use fresh directories if these local runs already exist. The optional primary and
secondary runtimes from Section 1 are needed for real inference; the evaluator
reports a missing backend rather than silently replacing it. No cloud service is
called and Tesseract is not automatically installed. `--benchmark` selects an
existing validated real-document corpus. `--controls-per-page` defaults to eight
annotations selected by annotation ID, not text or confidence. Use the same setting
in both phases. The current policy freezes 300-DPI rendering, four-point crop
padding, a four-million-pixel crop budget, model configurations, comparison
thresholds, source/reference hashes and OCR/evaluation code hashes. The completed
development freeze also binds actual backend versions and model-weight hashes.
Changing any of these invalidates the freeze; holdout results must not guide tuning.
The ST-005 renderer fix changes an OCR code hash, so previously saved development
freezes cannot authorize evaluation of the changed engine. Keep historical results;
create a new completed development freeze before another authorized regression
evaluation. Oaks is already exposed and cannot become a fresh blind test again.

Outputs:

```text
evaluation_policy.json        # Settings/hashes established before inference
evaluation_cases.jsonl        # Scores, references, predictions, failures and timings
evaluation_tokens.jsonl       # Original-coordinate OCR observations for each attempt
evaluation_report.json       # Coverage, backend metrics, limitations and release gate
frozen_policy.json            # Development only: completed report + model provenance
development_freeze.json       # Holdout only: copy of the required development freeze
renders/ and crops/           # Hash-checked real-source raster artifacts
```

The final report is written last. An interrupted directory without it is not a
completed evaluation and cannot freeze a policy. Completed attempts are preserved;
restart in a fresh directory. A render failure or over-budget crop remains visible
instead of crashing the entire corpus or silently reducing image resolution.

Metrics include weighted character/word error rates, literal ordered number,
unit, symbol and qualifier exact-match rates, convex-polygon IoU/localization,
confidence bins/Brier/ECE diagnostics, threshold/abstention trade-offs, timing and
memory grouped by document role (the report's `page_type` field). Rates have explicit
denominators and are conditional on scored crops; unavailable/failed/over-budget
attempts remain separate counts. Empty support is `null`, never 100%. Missing text
on a successfully attempted crop counts as an error. Confidence means the minimum
token score for a crop, not a calibrated probability of engineering correctness.
Memory is the cumulative process high-water RSS, not incremental page/model memory;
inference timing includes cold initialization on the first attempt.

The previously observed docTR negative-stride crash was separately reproduced on
the archived Oaks page-17 `SITE LOCATION` crop and fixed in TRACE-C's adapter.
NumPy can mark a negative-stride singleton-axis array contiguous, so
`ascontiguousarray` alone does not protect Torch. Scoped preprocessor guards copy
negative-stride/read-only arrays without changing pixels, shape, orientation,
geometry, model weights or confidence policy. Third-party installed code is not
modified. Two real post-fix attempts on that crop complete with identical tokens,
but the label remains fragmented and extra low-confidence marks are recognized.
This fixes a crash, not transcription accuracy; historical evaluation reports are
not replaced and new freezes/evaluations are required for changed OCR code.

These are **reference-localized native-control crops**, not whole-page detection
tests. Geometry compares the reference block with the enclosing polygon of returned
tokens. Nearby text in the padded crop may produce insertions, and TOC dot leaders
can dominate CER. Numbers may be dates, page numbers or labels rather than actual
engineering criteria. Do not present these diagnostics as full-document OCR or
critical engineering-evidence accuracy. The ten image/vector-text OCR challenges
remain explicitly unscored because their transcription references are absent.

Calibration scans 0.90/0.95/0.98/1.00 on development results only. It recommends no
threshold unless there are at least 299 error-free accepted critical samples.
That support corresponds to a one-sided 95% binomial lower bound above 99% under
independent-sample assumptions; these correlated crop samples are diagnostic only.
Neither calibration nor holdout evaluation changes production thresholds. All
current proposals are `null` because safe support is insufficient.

Independent evidence precision/recall is supported separately:

```bash
projenv/bin/python -m src.evidence.evaluate_evidence \
  --references benchmarks/evidence/reviewed_reference.json \
  --evidence-run outputs/module9_san_gabriel \
  --output outputs/module10/evidence_metrics.json
```

The reference file above does **not** exist yet; do not create it by copying
extractor predictions or inventing cases. Its JSON contract is:

- `schema_version: 1` and `reference_status: "INDEPENDENT_REVIEWED"`.
- `scopes`: unique objects with original `document_sha256`, `page_number`,
  `coverage: "EXHAUSTIVE_INCLUDED_KINDS"`, and `included_kinds`.
- `evidence`: independently checked objects with `reference_id`, document hash,
  page, role, kind, parameter, canonical value/unit, literal qualifier, actual
  `source_text` and four-point `polygon_pdf` in `ROTATED_PAGE_POINTS`.

Scopes must declare every reviewed occurrence of the included families on each
page; sparse positive examples cannot establish precision. Matching requires exact
family/value/unit/qualifier/role and overlapping source location, with maximum
one-to-one assignment. Duplicate predictions count as false positives; abstained or
missing known evidence counts as false negatives. Unscoped pages/families are not
scored. The prediction run must first pass Module 9 integrity/grounding validation.
Until genuine references exist, evidence precision and recall remain `null` in the
OCR report. The script trusts the independent-review declaration; it cannot itself
prove a reference was professionally reviewed.

Current results and failure cases are recorded in
[ocr_evaluation_findings.md](docs/instructions/ocr_evaluation_findings.md).
The completed local runs scored 11 controls per installed reader on San Gabriel;
Oaks scored 15 with PaddleOCR and 14 with docTR, plus one explicit docTR runtime
failure. Tesseract was unavailable. No production confidence threshold changed.
Oaks is now an exposed evaluation dataset, so future improvements require a new
untouched project for a fresh blind test; do not call a later Oaks rerun unseen.
The software/tests exist, but **Module 10's completion gate is not met**: whole-page
detection and OCR-only critical accuracy are unmeasured, evidence references are
missing, and no safe calibrated threshold has been justified. Do not relax the
original 100% critical/99% precision/98% recall targets to declare success.

## 16. Testing and verification

Before the next thorough real-document testing campaign, follow
[System testing plan](docs/instructions/system_testing_plan.md). It defines the
test order, independently source-checked QA references, bounded and full-project
runs, accuracy versus integrity checks, regression versus new blind testing, and
the separate decisions for Module 10 readiness and a limited VLM pilot. This plan
has now been executed in part. See
[6 October findings](docs/instructions/system_testing_findings_2026_10_06.md) for
completed checks, new failures, and interrupted/partial coverage. VLM development
has not started, and the system's readiness gates remain unmet.

The [8 October post-hardening validation](docs/instructions/system_validation_2026_10_08.md)
records current regression checks and new inference/recovery attempts on San Gabriel
and Oaks. The user-prepared `test_data` is reserved for a later explicitly authorized
blind test: do not inspect, classify, extract or tune against it during these checks.
Passing source/citation integrity is separate from measured OCR/evidence accuracy;
independently reviewed evidence references and Oaks full-project completion remain gates.
The [full San Gabriel follow-up](docs/instructions/san_gabriel_full_validation_2026_10_08.md)
records default-policy completion, resource measurements, source spot checks and
remaining reading/applicability gaps. Its 9/9 spot matches do not establish project
precision/recall or release readiness.

The [structural capability test](docs/instructions/structural_ocr_capability_2026_10_08.md)
then forces OCR on San Gabriel S0.01 (page 49), bypassing the native-text shortcut.
It reads 17/20 selected table cells exactly, but reconstructs only 1/4 checked phrases
exactly due to overlapping fragments. Two oversized secondary regions refuse
inference and all 25 page-specific evidence candidates abstain. Execution completion
is therefore not a structural-accuracy or evidence-readiness pass. No fixes were
implemented during this test; the report lists the next priorities.

Run all tests before and after every code change:

```bash
projenv/bin/python -m unittest discover -s tests -v
```

Run one area:

```bash
projenv/bin/python -m unittest discover -s tests/ingestion -v
projenv/bin/python -m unittest discover -s tests/extraction -v
projenv/bin/python -m unittest discover -s tests/comparison -v
projenv/bin/python -m unittest discover -s tests/ocr -v
projenv/bin/python -m unittest discover -s tests/evidence -v
projenv/bin/python -m unittest discover -s tests/evaluation -v
projenv/bin/python -m unittest discover -s tests/pipeline -v
```

For data-affecting changes, also inspect source paths, hashes, pages, rotations, and
coordinates in generated artifacts.

OCR reliability cannot be claimed from visual impression or general character
accuracy. Later evaluation must prioritize exact critical numbers, units, qualifiers,
page identity, polygon provenance, calibrated confidence, and safe abstention.

## 17. Common problems

### `ModuleNotFoundError: No module named 'src'`

Run from the repository root using the documented `python -m ...` commands.

### Both report flags were not supplied

`--geotechnical` and `--structural` are a pair. Supply both or use the folder
fallback.

### Folder fallback found multiple reports

This is deliberate protection against silently selecting a version. Review the
classification manifest and rerun with explicit report paths.

### Output directory is not empty

Use a new directory, or add `--overwrite` only after confirming generated artifacts
may be replaced.

### `needs_ocr: true` but `ocr_applied: false`

Expected without either OCR mode. In integrated mode, inspect `ocr_status`, warnings
and the review queue: the page may be skipped, protected, blank or failed. A partial
or disputed reading can retain `needs_ocr: true` even when OCR produced text.

### Module 2 validation fails on a polygon or rotation

Do not bypass validation. Regenerate the benchmark and investigate the source page's
coordinate system.

### A Module 3 render exceeds `max_pixel_count`

The renderer stopped before allocating the full raster. Use 300 DPI, render a smaller
page, or raise `--max-pixels` only after checking available memory. Do not downscale
silently because small structural annotations may be lost.

### PaddleOCR is not installed

Install `requirements-ocr.txt` into `projenv`. Do not add its packages to the baseline
requirements merely to make Module 4 available.

### PaddleOCR cannot write its model cache

Pass a writable repository-local location such as
`--model-cache outputs/paddlex_cache`. Model downloads and generated predictions stay
outside Git.

### PaddleOCR reports a oneDNN/MKLDNN `ConvertPirAttribute2RuntimeAttribute` error

Leave MKLDNN disabled, which is the Module 4 default. Remove `--enable-mkldnn` and
rerun the affected page; page-level failures are recorded without discarding other
page results.

### Tiled structural OCR is slow

Use `--render-id` to select one development sheet and keep the default tile cache.
Watch the per-tile progress messages. Do not reduce resolution or enlarge tiles merely
to make a run finish faster; doing so can erase the small annotations tiling exists to
preserve. Integrated runs can resume completed pages and secondary regions with
`--ocr-resume-from` into a fresh output. A page interrupted midway through its tiles
still repeats its tile inference; tile images are reused safely.

### A routed table has no rows or columns

Region detection alone does not run the table models. Rerun with
`--enable-pp-structure` and the matching Module 3 `--render-manifest`. The first table
run may download several large official models into `outputs/paddlex_cache`.

### Region processing rejects an OCR input file

Pass a page-result JSONL artifact such as `tiled_page_results.jsonl` or
`paddleocr_page_results.jsonl`, not the flat token file or a pretty-printed single JSON
object.

### Paths containing spaces fail

Quote the complete path. Use tab-completion for the Oaks directory because its name
ends with a space.

### docTR is missing or cannot download model weights

Install `requirements-ocr-secondary.txt` and pass a writable `--model-cache`.
The first run requires network access to the official docTR weight host. An unavailable
model produces explicit failed region attempts and abstention; rerun the same region
after installation/download succeeds. Add `--overwrite` only when replacing the
generated Module 7 artifacts intentionally.

### Two engines agree but the reading still goes to review

Critical agreement also requires each engine to meet the critical threshold. Inspect
both confidence scores and `reason_code`; do not lower thresholds to force acceptance.

### Secondary OCR checks fewer regions than expected

Inspect `selection_reasons` and `skip_reason` in `secondary_region_results.jsonl`.
Normally skipped regions stay `UNCHECKED`. Use explicit `--region-id` values for a
bounded diagnostic check. Holdout skip protection is deliberate.

## 18. Rules for contributors and coding agents

Before working:

1. Read this README completely.
2. Read `docs/instructions/project_context.md`.
3. Read the relevant stage guide or OCR plan.
4. Check `git status --short` and preserve unrelated work.
5. Run relevant tests to establish a baseline.

While working:

- preserve the exact two-report core contract;
- retain folder separation/classification as fallback functionality;
- never silently select among multiple report versions;
- keep source, hash, page, sheet, text, and coordinate provenance;
- do not promote candidates to verified engineering evidence automatically;
- Oaks is exposed: use only authorized regression scopes and never claim its reruns
  are unseen holdout results; keep `test_data` reserved until explicitly authorized;
- keep `data/` and `outputs/` out of Git;
- add tests for behavior changes;
- update this README whenever commands, architecture, outputs, dependencies, module
  status, or workflows change; and
- update the OCR plan when a module status or architecture changes.

Before handoff:

1. Run the full test suite.
2. Run relevant CLI and benchmark validation.
3. Run `git diff --check` and inspect `git status`.
4. Commit intended changes locally with a descriptive message.
5. Do not push; the repository owner reviews and pushes.

A major change is incomplete until this README documents its command, inputs, outputs,
limitations, status, verification, and troubleshooting.

## 19. Git policy

Use focused commits:

```bash
git status --short
projenv/bin/python -m unittest discover -s tests -v
git diff --check
git add <intended-files>
git commit -m "type(scope): concise description"
```

Examples:

- `feat(pipeline): enforce a confirmed document pair`
- `feat(ocr): add deterministic page renderer`
- `fix(extraction): preserve rotated-page coordinates`
- `test(ocr): reject project split leakage`
- `docs: update end-to-end workflow`

Never push from an agent session unless the repository owner explicitly requests it.

## 20. Reference documents

- [Project context and architecture clarification](docs/instructions/project_context.md)
- [Extraction guidelines](docs/instructions/extraction_guidelines.md)
- [OCR development plan](docs/instructions/ocr_development_plan.md)
- [System testing plan](docs/instructions/system_testing_plan.md)
- [System testing findings — 6 October 2026](docs/instructions/system_testing_findings_2026_10_06.md)
- [Post-hardening system validation — 8 October 2026](docs/instructions/system_validation_2026_10_08.md)
- [Full San Gabriel pair validation — 8 October 2026](docs/instructions/san_gabriel_full_validation_2026_10_08.md)
- [Structural OCR capability test — 8 October 2026](docs/instructions/structural_ocr_capability_2026_10_08.md)
- [Reliability fix log](docs/instructions/reliability_fix_log.md)
- [OCR benchmark guide](benchmarks/ocr/README.md)
- [Official PP-StructureV3 usage guide](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/PP-StructureV3.html)
- [docTR 1.1.0 predictor contract](https://github.com/mindee/doctr/blob/v1.1.0/doctr/models/zoo.py)
- [docTR 1.1.0 word geometry and confidence contract](https://github.com/mindee/doctr/blob/v1.1.0/doctr/io/elements.py)

If documentation and implementation disagree, stop, verify the code and tests, and
correct the documentation in the same commit as the implementation change.
