# Structural OCR capability test — 8 October 2026

Status: **TEST COMPLETE — structural reading/evidence readiness NOT MET**.

User requested actual structural OCR testing after San Gabriel's default full-pair
run bypassed OCR on all structural sheets. Scope is San Gabriel structural sheet
**S0.01, PDF page 49**: dense general/foundation/concrete notes and a strength table.
This is not civil sheet C0.01/page 14, and not an all-89-sheet performance test.
Only page 49 is forced with `--ocr-page structural:49`; the remaining pair pages
are inventoried/native-readable where reliable, and unselected OCR-required pages
remain unresolved. No bounded run is reported as complete project OCR coverage.

Artifacts: `outputs/system_testing/san_structural_ocr_2026_10_08/`. A durable local
supervisor records child exit status, wall time, process high-water memory and a
90-minute safety limit. If interrupted, incomplete page/tile work is reported,
not claimed successful. The existing page-level checkpoints do not save completed
tiles within an unfinished sheet.

Use normal **300 DPI** rendering, cached Paddle primary and docTR secondary,
default tiling, region guards and review thresholds, `--extract-evidence --strict`.
An initial 150-DPI idea was rejected before inference because production RenderConfig
supports only 300/400 DPI; no renderer/model/settings code was changed to permit it.
Tables remain disabled: reading table text can be audited, but normalized table
interpretation/header attribution is not implemented by this baseline.

Before inspecting predictions, visually inspect real source-only images and save
`source_audit/reading_checks.json`: report-reference date, both location-specific
compaction percentages/qualifier, fill lift thickness, embedment referral, and four
concrete-table rows with their distinct strengths, ages, ratios and aggregate sizes.
These are agent source spot checks, not independently reviewed or blind references.
No artificial cases or professional verification flags are added.

Measure whole-sheet OCR/tile completion, runtime/memory, primary versus secondary
readings, numeric/qualifier errors, location/context preservation and Module 9
acceptance/abstention/citations. Compare selected source regions with actual full-sheet
OCR outputs at the same 300 DPI; do not prelocalize OCR to reference regions and call
that whole-sheet detection. Record missing table semantics and whether foundation
notes omitted by native-text bypass become available. Validate final artifacts,
rerun regression checks, update README and commit documentation locally, never push.
Oaks and the reserved `test_data` stay untouched. No VLM/compliance/fix development.

Reproduce the inference configuration from the repository root with a **fresh**
output directory (this is expensive; the CLI below does not itself add the test
supervisor's 90-minute ceiling):

```bash
projenv/bin/python -u -m src.pipeline.run_pipeline \
  --geotechnical "data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf" \
  --structural "data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf" \
  --project-id san_gabriel \
  --output outputs/system_testing/san_structural_ocr_retest/run_001 \
  --ocr-engine paddle --ocr-page structural:49 --extract-evidence --strict
```

For this executed test, `baseline.json` records the exact output path and source/
model hashes; `process_identity.json`, `pipeline.log`, `memory_samples.jsonl` and
`performance.json` preserve supervision and resource results. Source spot checks
are in `source_audit/`; `final_findings.json` is the final machine-readable audit.

## Execution and performance

- Starting repository commit: `8a51b69`; extractor/model/threshold code unchanged.
- Actual pipeline exit **0**, captured by the durable supervisor; the 90-minute
  ceiling was not reached. No inference process remains running.
- Wall time **4,750.885 seconds (79 minutes 11 seconds)**, including pair ingestion,
  the forced sheet, secondary checks, inventory and evidence extraction. Primary
  sheet completion occurred at approximately **4,484.700 seconds (74 minutes 45
  seconds)**; the subsequent work took approximately 4 minutes 26 seconds.
- Peak observed process memory **4,871,331,840 bytes (4.537 GiB)**. This is sampled
  process VmHWM, a lower bound, not machine-wide RAM or final resource accounting.
- All **35 nonblank primary tiles SUCCEEDED** and yielded **1,104 tokens** and
  28,732 normalized text characters. Primary inference completion does not prove
  correct reconstructed text. The **final sheet status is PARTIAL**, with
  TABLE_STRUCTURE_NOT_ENABLED; the two secondary crop failures also remain recorded.
- 38 secondary regions: 30 selected, 28 actual docTR attempts, 8 NOT_SELECTED.
  Attempts: 15 SUCCEEDED / 13 NO_TEXT, **no docTR runtime crash**. Final region
  statuses: 28 REVIEW_REQUIRED / 2 FAILED / 8 SKIPPED. Both failures are explicit
  crop-budget refusals, not completed inference or successful coverage.
- Primary token decisions: 37 KEEP_PRIMARY / 120 REVIEW / **938 ABSTAIN** /
  9 UNCHECKED. The run has 1,996 OCR review entries; many are overlapping reasons
  for the same tokens, not 1,996 distinct text errors.
- The surrounding pair inventory is 165 pages: 160 SUCCEEDED, 4 REVIEW_REQUIRED,
  1 PARTIAL. Exactly one page receives OCR here. Geo 2/3/29 are deliberately
  unselected and unresolved; this is **not another complete-project OCR test**.

## What OCR reads, and what it gets wrong

Source-only spot checks were saved before inspecting predictions. The full-sheet
predictions are spatially filtered afterward to those real source boxes; no OCR
inference was prelocalized to reference crops and no source corrections were guessed.

| Checked source content | Actual primary reading result |
| --- | --- |
| Geotechnical reference date, 03/31/2022 | Exact phrase recovered |
| At least 95% under footings and 90% elsewhere | Correct values appear, but a tile-overlap fragment also adds **5%** and duplicated/cut-off wording |
| Fill placed in 6-inch layers | Dimension appears, but overlapping tiles duplicate part of the sentence |
| Referral for subgrade preparation/minimum embedment | Fragmented and duplicated across tile seams; not an exact phrase |
| Four concrete-table rows, 20 cells | **17/20 exact** after case/whitespace and double-quote normalization; three source dash entries are missing |

All **17 non-dash selected table cells** match, including row labels, 4,000/3,000 psi
strength entries, 28/56-day ages, 0.45 ratio and 3/4-inch versus 1-inch aggregate
entries. Missing dashes are unresolved absence, not zero or inferred values. Table
column/row checks are diagnostic source-localized readings, **not normalized table
evidence** or proof that all tables can be interpreted correctly.

Only **1/4 checked engineering phrases** matches exactly. This must not be converted
to an overall OCR accuracy percentage: the spot audit is small, development-agent
checked, nonblind and nonexhaustive. No independently reviewed structural evidence
precision/recall or whole-sheet transcription accuracy is established.

The compaction mismatch is specifically a **tile-stitching problem**: the source has
one continuous sentence, while separate overlapping tile detections retain
`THEN RE-COMPACT TO AT LEAST 95% UNDER F` and
`5% UNDER FOOTINGS AND 90% ELSEWHERE.`. The minimum confidence among audited
compaction tokens is **0.971535**, so high recognition confidence does not certify
correct reconstructed values/context. Raw token IDs, coordinates and readings are
preserved in `capability_audit.json`, `primary_reading_findings.json` and
`final_findings.json`; no phantom 5% source case is inserted into the references.

## Coverage and localization failures

**Automatic native-text bypass misses this sheet's engineering content.** The
source PDF has a large raster image (12,599 × 8,999 pixels) spanning most of the
sheet, alongside native title-block text. The normalized native pass retains 857
characters, all four checked engineering phrases are absent, and the earlier
default-policy run has **zero FOUND evidence on page 49**. Raw sorted native text
has substantial whitespace padding; its raw character count is not useful coverage.
Evidence is in `native_bypass_diagnostic.json` and `source_representation.json`.

**Region grouping is too broad on this layout.** The two failed regions are labeled
TABLE_OR_SCHEDULE, but encompass large areas across notes/columns, rather than
individual tables. Their PDF-point bounding boxes and primary token counts are:

- `region-1c5fe71ab026b9b0241b`: [133.04, 105.68, 2208.88, 2037.04], 677 tokens.
- `region-7e679034091bba1aa6ca`: [1466.48, 569.84, 2625.76, 2012.56], 261 tokens.

Both exceed the normal 16-million-pixel secondary crop budget at 300 DPI and refuse
inference before model initialization. The guard protects resources correctly, but
**677 + 261 = 938 primary tokens** remain unresolved. Do not hide this by increasing
the budget or pretending the entire grouped region is a meaningful table. All 938
also receive TABLE_STRUCTURE_UNRESOLVED in this tables-disabled configuration.

## Evidence safety versus evidence usefulness

Module 9 produces **665 records: 85 FOUND / 580 ABSTAIN** across the surrounding
pair. All 85 FOUND citations still use native text from other pages. On tested
**S0.01/page 49: 25 candidates, all ABSTAIN with UNRESOLVED_OCR_READING; zero FOUND**.
The current OCR/evidence pipeline therefore **does not yet yield usable accepted
engineering evidence from this structural challenge sheet**.

The audited compaction fragments all retain REVIEW and `value_hints_eligible=false`;
no invented 5% requirement is accepted. Neither a 6-inch lift nor the embedment
referral becomes a numeric footing embedment. This is correct uncertainty handling,
not evidence-extraction success. Exit 0 and primary SUCCEEDED coexist with final
PARTIAL/failed regions and unmet readiness gates.

Integrity validation passes for 665 records: source/input/output hashes, provenance,
literal grounding, bearing context and review membership. Its
`accuracy_measured=false` remains authoritative. A fresh Module 9 repeat is byte-
identical for evidence and review queues. All 259 regression tests pass (15.688 s),
source PDFs/model artifacts/benchmark manifest remain hash-identical, and no engine
or production settings are changed. Oaks and `test_data` remain untouched.

## What this means and next priorities

The engine can recover substantial structural text and selected table values that
native extraction misses, but **it is not yet robust for automatic structural
evidence extraction**. Priorities revealed by this test, not implemented here:

1. Detect mixed native/raster content instead of treating title-block text as full
   page coverage.
2. Correct overlapping partial-line/number stitching, preserving source geometry
   and never repairing values by guessing.
3. Split overly broad, cross-column regions into bounded meaningful regions before
   secondary OCR; keep the current resource guard.
4. Add trustworthy table-header/row/condition attribution and validate it before
   accepting concrete/compaction comparison values.
5. Reduce measured structural inference cost without silently cutting text coverage;
   then retest this sheet and additional structural notes/plans/details.

This test covers **one genuine structural note/table sheet**, not all 89 drawings,
foundation-plan dimension/entity associations, Oaks, or a fresh blind project.
Those require later tests. VLM/compliance development has not started.
