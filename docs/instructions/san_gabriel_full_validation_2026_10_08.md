# Full San Gabriel extraction test — 8 October 2026

Status: **FULL PAIR RUN COMPLETE — accuracy/readiness gates NOT MET**.

The user authorized a full San Gabriel pipeline run after the bounded validation
campaign. Only the established pair is in scope: the 76-page geotechnical PDF and
89-page structural drawing PDF. This is all 165 pages of the confirmed pair, not
all PDFs/versions in the original project folder. Oaks and `test_data` are untouched
in this campaign. No extraction code, models, thresholds or dependencies change.

## Configuration and reproducibility

- Repository starting commit: `6d37690`; OCR/evidence engine is unchanged from
  `8647a28`. The user-owned untracked VLM context file is not committed.
- Artifacts: `outputs/system_testing/san_full_2026_10_08/`.
- `baseline.json` records the exact CLI, package versions, source/model hashes and
  original worktree. `pipeline.log` is the live CLI log; `run_001/` contains outputs.
- 300 DPI, default Paddle CPU/tiling/region settings, selective docTR secondary,
  normal page/crop guards, `--extract-evidence --strict`, and **no `--ocr-page`**.
- Optional tables are disabled as in the existing baseline; no table models are
  installed or substituted. No historical/bounded checkpoints are reused with the
  changed automatic page-selection policy.
- Full controlled regression suite: 259 tests PASS, 10.185 seconds.
- A 90-minute safety ceiling protects an unexpectedly long/stalled run; reaching
  it means unfinished coverage, never a full-run success.

Automatic selection routes geotechnical pages 2/3/29 to OCR. Structural pages
currently meet the native-text quality policy and bypass OCR. Therefore this tests
the full pair workflow, but **not full-sheet structural OCR performance**, nor the
completeness of partially outlined text on a native-readable drawing.

The monitoring wrapper returned tool exit 143 while the actual pipeline child
continued using CPU. Its validated process identity is in `process_identity.json`.
No second pipeline or restart is launched over that live output. Read-only external
monitoring continues; the wrapper's exit must not be mistaken for the pipeline exit.
The original wrapper cannot capture the child's final exit status after it ends;
final summaries/log completion, resource samples and process disappearance will be
recorded explicitly rather than inventing an observed exit code.

## Accuracy audit design

`source_audit/reading_checks.json` records nine source-visible positive spot checks
before inspecting this full run's evidence: the two base bearing statements, two
embedments, two minimum widths, imported-fill compaction, structural concrete
strength and structural compaction. Source-only page/crop images support inspection.
Separate safety checks cover approximate laboratory density and unresolved bearing
applicability. Selection includes historically exposed regression cases; it is not
blind, exhaustive or independently reviewed. No artificial source cases are added.

On completion, compare values/units/qualifiers and source location, inspect known
misses and conflicts, and examine actual OCR pages 2/3/29. Validate artifacts and
review membership independently of the reading spot-audit. Report misses even if
the pipeline finishes, and do not mistake references/abstentions for useful numeric
evidence. Precision/recall across the project remains **NOT MEASURED** without the
independent exhaustive reference scopes required by Module 10. The fresh native-
control diagnostics in the previous campaign remain narrow diagnostic results.

## Full-run performance and coverage

- Approximate pipeline wall time: **871.125 seconds (14 minutes 31 seconds)**,
  including document separation, OCR, secondary checks, inventory and Module 9.
  Measured from `/proc` process start to the final completion-log modification time;
  the wrapper lost exit-status capture, so **no observed child exit code is claimed**.
  Final CLI completion, both final summaries, process disappearance and subsequent
  successful evidence validation establish completion. The 90-minute limit was not hit.
- Peak observed process high-water memory: **7,306,551,296 bytes (6.805 GiB)**.
  Sampled `/proc` VmHWM is a lower bound, not total machine memory or a final
  `resource.getrusage` measurement. The surviving child was never duplicated/restarted.
- All **165 unique pages**: 76 geotechnical + 89 structural; **161 SUCCEEDED,
  4 REVIEW_REQUIRED, zero FAILED and zero page processing errors**.
- Actual primary OCR: geotechnical **2/3/29**, all required pages processed.
  The other 162 pages used native PDF text. Review pages are 2/3/29 plus native
  page 36, whose edge-clipped tokens remain flagged. A completed review page does
  not mean its readings are correct or its text is complete.
- Primary OCR checkpoints completed approximately 243.149, 475.360 and 678.046
  seconds after start. These are cumulative completion markers, not pure inference
  timings; they include initialization/intervening work. All 165 page checkpoints
  and 40 secondary-region checkpoints are present; no old checkpoints were reused.
- 40 secondary regions: **21 selected/attempted**, 19 skipped only as NOT_SELECTED.
  The 21 docTR attempts produced 20 SUCCEEDED and 1 NO_TEXT, with no runtime crash.
  Final region status is 1 SUCCEEDED / 20 REVIEW_REQUIRED / 19 SKIPPED, because
  inference completion is separate from confidence/agreement. Primary decisions:
  36 KEEP_PRIMARY, 111 REVIEW, 33 UNCHECKED. No unconfirmed reading is promoted.
- 15,238 token observations, 586 candidates, 120 OCR review entries. The latter
  include 31 critical-reading conflicts and three PAGE_INCOMPLETE entries; these
  are genuine accuracy/coverage warnings, not execution failures.

Machine-readable results: `final_performance.json`, `checkpoint_timings.json`,
`external_memory_samples.jsonl` and `external_progress.json` in the artifact root.
Only this default-policy pair is timed: **this is not a timing estimate for scanned
structural sheets**, forced OCR on all pages, enabled tables, other hardware or Oaks.

## Evidence and source-reading results

Module 9 produced **654 records: 85 FOUND and 569 ABSTAIN**. Only **12 FOUND
records are numeric**: bearing 2, compaction 4, concrete strength 1, footing embedment
3 and width 2. The other 73 are references, notes or site class. All FOUND citations
use native text in this run: the OCR-only pages supplied no accepted engineering
evidence. Neither the total record count nor FOUND fraction is precision/recall.

The nine preselected real-source positive spot checks all matched values, units,
qualifiers, page/role and nonempty citations:

| Source PDF page | Statement checked | Normalized result |
| --- | --- | --- |
| Geo 19 | Allowable net bearing | 1,500 psf; applicability unresolved |
| Geo 19 | Continuous footing minimum embedment | 12 in |
| Geo 19 | Continuous footing minimum width | 12 in |
| Geo 20 | Allowable net bearing | 2,000 psf; applicability unresolved |
| Geo 20 | Isolated-pad minimum embedment | 12 in |
| Geo 20 | Isolated-pad minimum width | 24 in, converted from 2 ft |
| Geo 17 | Imported-fill compaction | At least 90% |
| Structural 14 | Concrete compressive strength | 4,500 psi, not adjacent 60,000 psi rebar |
| Structural 14 | Disturbed-soil recompaction | 95% relative compaction |

This is **9/9 selected spot checks, not 100% project accuracy**: source inspection
was by the development agent, cases are historically exposed, and the selection
is not an exhaustive independently reviewed corpus or blind test.

Safety checks pass: geotechnical page 8's approximate laboratory-specimen density
remains ABSTAIN with NON_DESIGN_LABORATORY_CONTEXT. Both bearing values retain
UNRESOLVED applicability and `comparison_ready=false`. Their source dates and
design labels survive, but foundation types and adjustment clauses are absent
from the narrow cited passage; SOURCE_PASSAGE_MAY_BE_TRUNCATED is correctly
retained. **Capturing complete bearing conditions is still a coverage gap**, even
though the system safely refuses to decide governing applicability.

Other known gaps remain: page 17's exterior-flatwork compaction wording is not
accepted as a supported density-basis statement. Native-readable structural sheets
can contain outlined/raster text that page-level quality checks cannot prove complete.
Inventory's VALUE_CANDIDATES_ON_BOTH_SIDES topic is an availability signal, not a
finding that 90% fill and 95% disturbed-soil criteria govern the same construction.

The actual full-page primary OCR on geotechnical page 3 was compared with four
existing AUTO_VERIFIED_NATIVE reference blocks, using geometric row ordering:
**CER 0.78296, WER 0.30802; exact page text does not match**. The compared number
sequence matches, but these are mostly contents/header identifiers, not engineering
quantities. Dot leaders dominate character errors; ordering can affect these scores.
This one native-derived control cannot establish full OCR accuracy or image-only
ground truth. Details/texts are in `full_page3_reading_diagnostic.json`.

Source-image inspection of OCR-only page 29 confirms correct date/file/project
identifiers and GE3170, but also fragmented seal text and a misread signature token
(`RenefMoules`). Its REVIEW_REQUIRED status is warranted. No independently checked
full transcriptions exist for image-only pages 2/29; no accuracy percentage is invented.

## Integrity, reproducibility and next gate

- `src.evidence.validate_evidence` passes: 654 records, source/input/output hashes,
  literal grounding, schema, provenance, bearing context and exact review membership.
  Its `accuracy_measured=false` remains authoritative.
- A fresh Module 9 repeat, without OCR, produces byte-identical normalized evidence
  and review queues. Original PDFs, all 17 recorded cached model/config artifacts
  and the OCR benchmark manifest retain their original hashes.
- Initial and final regressions: 259 tests pass on each run. Final log is
  `unittest_final.log`. No extractor/model/threshold code was changed.
- README and the testing plan are updated; documentation is committed locally only.
  The user-owned VLM context file is left untouched. Oaks and `test_data` are untouched.

San Gabriel default-policy **full-run completion/performance is now measured**.
Remaining gates: Oaks full-project completion/performance, better reading/coverage,
independently source-reviewed evidence precision/recall, and a later explicitly
authorized fresh blind project. Do not start VLM/compliance work or claim release
readiness from this test.
