# Oaks improved-engine validation — 9 October 2026

Status: **CAPPED PARTIAL RUN — readiness gates not met.**

## Scope and frozen setup

The user authorized testing the five changes in the
[8 October implementation record](structural_reliability_implementation_2026_10_08.md)
on **Oaks only**, with a **45-minute full-project cap**. When offered a switch to a
focused structural test, the user explicitly chose to retain the full attempt.
San Gabriel was not rerun and `test_data` was not inspected. Oaks is already exposed;
this is regression testing, not a fresh blind evaluation.

Engine revision: `2a3a5443a915b5bfc71d65038ca705ffad723dc1`. No engine code, tests,
thresholds, dependencies, model weights, benchmark references or source documents
were changed. Only local cached models were used; no model downloads or cloud OCR.
Generated artifacts are under `outputs/system_testing/oaks_improved_2026_10_09/`.

The exact input pair has 111 geotechnical pages and 44 structural pages. Their SHA256s:

- Geotechnical: `710d6a192f78903570e4aa638d2cf3e72406d5a056d35ec7465be22b4e166c7a`.
- Structural: `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af`.

The full attempt uses `src.pipeline.run_pipeline`, explicit paired paths, project ID
`oaks_stairway_overlook_project`, PaddleOCR, `--ocr-allow-holdout --extract-evidence
--strict`, and automatic page selection. No `--ocr-page` override was supplied:
that override disables the new guided tile selection. Defaults include 300 DPI,
160-million-pixel page and 16-million-pixel crop budgets, and docTR secondary OCR.
Structured-table model inference is **off**: the required PP-Structure model cache
is unavailable, and testing did not authorize installing or downloading it.

The CPU machine has four logical CPUs and approximately 15 GiB RAM. Runtime versions
and source/code/model/reference fingerprints are saved in `baseline_fingerprints.json`.
An isolated supervisor records elapsed time and sampled process VmHWM/RSS, signals
the pipeline at 2,700 seconds, and permits up to 30 seconds for interruption cleanup.
An additional 8 GiB process-RSS safety guard applies. Neither guard is an OCR tuning
threshold. Interrupted output is partial, never a successful full-project result.

## Regression suite

`projenv/bin/python -m unittest discover -s tests -v` ran 259 tests in 11.108 seconds:
**255 passed, three failed, one errored**. See `regression.log`.

- Unresolved bearing rejection still occurs, but one test expects the older
  `review-only` exception text.
- A construction requirement test expects `comparison_ready=True`; the new
  unresolved-applicability policy leaves it false.
- An overlap test expects ASCII/curly quotation variants to deduplicate; the new
  exact-text policy retains both. This needs an explicit safe policy decision.
- A thin table fixture lacks `table_row_span`, and context processing raises
  `KeyError`. Full OCR table identity requires that metadata. This is a fixture/API
  robustness issue, not an observed crash on an Oaks production table.

No expectations were edited simply to force the suite green. Passing counts are
mechanics tests, not document accuracy measurements.

## Additional safety and extraction checks

Controlled fixtures are temporary/artificial mechanics tests, **not fabricated
engineering evidence, reference answers or production input**.

| Check | Outcome and limitation |
| --- | --- |
| Same-line seam re-read, backend failure, crop budget, unrelated columns | Four controlled checks pass; no real structural seam accuracy measured |
| Explicit concrete-strength cell, literal grounding, tamper rejection, blank cell, unsafe seam | Controlled positive/safety checks pass; no real table-model inference |
| Ambiguous header `Concrete strength (psi/ksi)`, value `4000` | Fails safety probe: emits `FOUND 4000 psi`, although comparison-ready remains false; current table verifier accepts the same association |
| Mixed raster/native selection and bounded prose/column regions | Controlled checks pass; real selection has performance concerns below |
| Topic hit without numeric equality; no-hit, partial-result and empty-plan fallbacks | Four controlled targeting checks pass |
| Low-confidence keyword hit | Quality-risk probe fails: a 0.1-confidence hit can restrict tiles; omitted regions remain explicitly unresolved |

Authoritative artifacts: `seam_mechanics_002.json`, `additional_diagnostics_002.json`,
`single_header_unit_probe.json`, and `targeting_mechanics.json`. Earlier diagnostic
attempts are retained; a seam harness metadata error was corrected in the temporary
fixture, not in the engine. An initial assertion-stopped diagnostic did not produce
a complete report. Do not score these incomplete attempts as engine results.

Two literal, source-readable statements on structural page 20 produce **no compaction
observations even with perfect transcription**:

- “ALL FILL MATERIAL SHALL BE COMPACTED TO 90 PERCENT OF MAXIMUM DENSITY AS DETERMINED
  BY ASTM 1557, MODIFIED PROCTOR”.
- “TRENCH BACKFILL FOR ALL STORM DRAINS CONSTRUCTED IN DRAINAGE EASEMENTS SHALL BE
  MECHANICALLY COMPACTED TO A RELATIVE DENSITY OF 90%.”

This is wording/rule coverage, not an OCR reading failure. Preserve the source's
`ASTM 1557` spelling; do not invent a `D`. Do not equate relative density with
maximum-dry-density compaction automatically or strip drainage-easement conditions.

## Saved-observation evidence regression

Separately, the new evidence code was run twice on **archived Oaks observations**
from `outputs/system_testing/validation_2026_10_08/oaks_resumed`. These are not the
new full run's structural OCR results. Each extraction emits 682 records:
154 `FOUND`, 528 `ABSTAIN`. Integrity validation passes with `accuracy_measured=false`.
Normalized evidence and review-queue files are byte-identical across repetitions.

Four selected, source-checked native values match: page 14 bearing 4,000 psf;
page 53 bearing 3,000 psf; pages 15 and 54 retaining-wall minimum embedment 12 inches.
The bearing contexts retain October 11, 2016 and September 11, 2019, respectively;
all four remain not comparison-ready. Separate embedded reports need unresolved
governing applicability, not automatic selection of either bearing pressure.

These sparse agent source checks are neither exhaustive nor independently reviewed
engineering references. They cannot justify precision/recall or whole-project
accuracy claims. See `source_spot_checks.json`, `saved_evidence_validation.json`,
and `saved_observation_evidence/`.

## Full-project performance and selection

The supervisor stopped the pipeline for `TIME_BUDGET`, not memory exhaustion.
It exited on SIGINT (`-2`) after **2,706.24 seconds: 45 minutes 6 seconds**, including
polling and interruption cleanup. Peak observed process VmHWM was **8,599,547,904
bytes (approximately 8.01 GiB)**. This is sampled single-process high-water memory,
not total system memory; the safety guard uses current RSS rather than VmHWM.

| Final coverage | Result |
| --- | --- |
| Geotechnical processing completed | Pages 1–95 of 111; not all successful |
| Successful/reusable page checkpoints | 92: 83 native-bypass pages and nine successful primary OCR pages |
| Primary OCR partial pages | 25, 65 and 66; empty primary results, not reusable |
| Interrupted page | Geotechnical 96; saved `FAILED`, `INTERRUPTED:KeyboardInterrupt`, not reusable |
| Structural processing | **0 of 44 pages** |
| Checkpoint payload integrity | All 96 saved page checkpoints have valid checksums |
| Secondary OCR and final Module 9 extraction | **Not reached** |
| Full-project completion / guided structural accuracy | **Not demonstrated / not measured** |

Twelve primary page result files survive: nine `SUCCEEDED`, three `PARTIAL`.
There are no fresh final evidence or comparison outputs from this attempt. Do not
substitute the separately regenerated archived-observation evidence for these missing
outputs. Checkpoints are preserved under `guided_run_001/ocr_stages/checkpoints/`;
no post-cap inference or resume was launched. Checksum integrity and reusable flags
do not themselves prove a real restart of this revised engine.

`performance.json`, `pipeline.log` and `final_findings.json` record the outcome.
Post-stop fingerprint checks confirm both PDFs, all 42 frozen source-code files,
17 cached model/config artifacts, and six benchmark-reference files are unchanged.
The final report and README are documentation changes only.

Selection preflight identifies 15 geotechnical and 13 structural OCR-required pages,
versus the old text-only detector's two and eight. Image geometry adds 13 and five,
respectively. It detects mixed pages but also covers images containing whitespace,
logos, seals and illustrations; area alone does not establish missing engineering
text. Visual inspection of geotechnical page 2 shows readable native letter text
with header/logo and seal/signature images, yet the 12.2% uncovered-image estimate
triggers expensive whole-page OCR. Do not call the increased selection measured
evidence recall, or claim guided structural retrieval solves geotechnical overhead.

The saved `selection_preflight.json` uses unsorted native text for a diagnostic
inventory; the real pipeline uses sorted text. Actual run/checkpoint rows, not that
diagnostic, determine completed coverage. Primary page `SUCCEEDED` is not final
secondary-confirmed evidence. Module 9 output is written only after the complete
integrated OCR stage; missing final artifacts must not be represented as empty
evidence or a successful extraction.

## Next authorized decisions

The current test does **not** authorize fixes or VLM development. Before claiming
reliability, obtain direction to address ambiguous unit association, the missed
compaction wording, conservative preview-quality/coverage gating, selection cost,
and regression-contract failures. Then rerun the suite and schedule a bounded real
Oaks structural test, with explicit incomplete-coverage reporting. Full Oaks
completion, real guided-retrieval recall/runtime, structured-table inference,
independent source-checked accuracy and a separately authorized fresh blind project
remain release gates. `test_data` stays reserved and untouched.
