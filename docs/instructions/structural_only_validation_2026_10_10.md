# Structural-only OCR validation — 10 October 2026

## Outcome

The independent workflow's controlled safeguards pass, but positive structural OCR
evidence recovery remains insufficient. Exposing proposals does not improve reading
accuracy or justify relaxing confirmation checks. No production fixes were made.

Engine tested: `bb41f1a`. Dataset: Oaks structural `Plans/Plans.pdf` only. No San
Gabriel or reserved `test_data` testing. Existing frozen crop references were not
changed. They are development-agent source-checked, not independent professional
ground truth or a fresh blind test.

## Controlled checks

The existing suite passes **326/326** in 12.620 seconds. Seven additional tests in
`tests/pipeline/test_structural_only.py` pass (five in 0.252 seconds, two stronger
tampering checks in 0.413 seconds):

- Standalone native extraction needs no geotechnical input and its layers validate.
- A structural-only input rejects geotechnical guidance and geotechnical selectors.
- A review-only reading can have an unverified proposal but no confirmed claim.
- Altered proposal files fail hash validation.
- Even rehashed alterations fail authoritative proposal reconstruction.
- Even rehashed confirmed exports must equal the exact canonical FOUND subset.

These are artificial mechanics fixtures, not real-document OCR accuracy cases.
Initial test setup omitted the required holdout manifest and used an incorrect
proposal field name; correcting those fixtures required no production change.
The native mechanics test runs the evidence validator against complete exports.

## Fresh structural crop benchmark

Output: `outputs/benchmarks/oaks_structural_validation_20261010/`.

The frozen v2 runner selected all twelve `struct_*` cases; eight geotechnical cases
were explicitly `NOT_RUN_CASE_FILTER`. Cached PaddleOCR and docTR models were used;
each crop had a 180-second cap and the invocation had a 900-second budget. All
**12/12 structural crops succeeded**, with no failures or timeouts, in **878.938
seconds (14m39s)**. Peak completed-worker memory was **3,152,560,128 bytes (2.94 GiB)**,
not combined system RAM usage.

| Selected scope | Expected facts | Matched | Missed | Scoped false positives |
| --- | ---: | ---: | ---: | ---: |
| Four native crops | 6 | 6 | 0 | 0 |
| Eight OCR crops | 6 | 0 | 6 | 0 |
| All structural crops | 12 | 6 | 6 | 0 |

Selected-fact recall is **50%**; accepted scoped precision is **100%**, entirely
from native positives. OCR-only precision is undefined because no target claims
were accepted. Five scoped OCR-negative crops remain correctly unresolved;
9/12 cases have correct scoped outcomes. Negative-crop success does not establish
that everything on the crop was transcribed or that the system understands it.

Important reporting caveat: `report.json` retains all twenty frozen rows and its
global false-negative total includes ten facts from the unrun geotechnical cases.
Its aggregate metrics are therefore **not structural-only accuracy**. The
`selected_structural_metrics` in `proposal_diagnostic.json` recomputes scores from
only the twelve selected rows; no skipped case is counted as a successful test.

All twelve successful checkpoint policy/result hashes were checked. Worker job
files contain no expected claims or reference transcripts. Automatic localization,
full-sheet routing and complete Module 9 exports are not exercised by crop workers.

## What the new proposal layer reveals

Post-inference diagnostics call the production candidate/continuation/proposal
builders on each crop's saved tokens and evidence. This is a crop-level adapter
check, **not** a completed standalone Module 9 export. All 89 resulting proposals
remain `PROPOSED_UNVERIFIED` and `comparison_ready: false`.

The fill, trench and bearing source crops were viewed again and agree with the
frozen source answers:

- Fill note: **90 percent of maximum density**, with ASTM 1557/Modified Proctor and
  lift conditions. Primary reading includes the percentage, but 7/8 tokens remain
  REVIEW. Its unverified proposal preserves the 90% interpretation; the complete
  checked requirement is not confirmed.
- Trench note: **relative density of 90%** for storm-drain trench backfill in
  drainage easements. All four primary tokens remain REVIEW. A proposal retains
  90% and the relative-density basis; neighboring subject text is context-only,
  not automatically joined into claim support.
- Bearing table: **3,000 psf basic**, **5,000 psf maximum**, **12-inch minimum depth**
  and **12-inch minimum width**, plus increment and wind/seismic conditions. There
  are 14 KEEP_PRIMARY and 9 REVIEW tokens. Label/unit/condition associations remain
  unresolved. Ten proposals expose raw table/review passages but invent no numeric
  engineering interpretations. The four target facts remain missed.

Primary confidence alone does not resolve disagreement with the second reader.
Neither displayed proposals nor all-kind FOUND reference records count as matched
numeric target facts.

## Real page-20 attempt and performance limits

The guide's real command was run with a fresh output:

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural "data/Oaks Stairway & Overlook Project /Plans/Plans.pdf" \
  --project-id oaks_structural --page 20 --allow-holdout \
  --output outputs/oaks_structural_page20_validation_20261010
```

A surrounding process timeout allowed at most fifteen minutes. Page 20 is an
image-only 36×24-inch sheet; at 300 DPI it routes through 24 tiles. The attempt was
manually stopped after about eleven minutes, while **entering tile 4/24**, to free
CPU for the accuracy benchmark. A progress line marks entry, not completion.
Exit 130 records interruption, not backend failure or successful extraction.

Only a page-run render manifest and the preserved log exist in that output. No
completed page checkpoint, tile-result export, raw-token export, structural summary
or normalized evidence was produced. In-flight tile results are not incrementally
saved by this path; restarting this page cannot reuse those completed in-memory
tile readings. This is a real recoverability gap for long sheets, despite existing
completed-page/secondary-region checkpoint support.

A supplementary real Oaks native-control attempt set `--max-pixels 1` to block
page rendering intentionally. It also did not finish promptly and was interrupted
(exit 130); its log is in `outputs/oaks_structural_native_control_20261010/`.
There is no completed real-source layer-validation result from that control.

The whole-sheet and crop jobs overlapped on CPU, with the supplementary control
also overlapping briefly. **Do not use these elapsed times as an uncontended speed
benchmark**, compare them directly with prior sequential runs, or extrapolate
full-project runtime. No full page-31 OCR attempt was made; its frozen table crop
was tested instead. Full Oaks OCR and full-project accuracy remain unverified.

## Next gates, not implemented here

1. Diagnose the two 90% notes through primary reading, secondary disagreement,
   complete subject/basis/condition assembly and evidence confirmation. Preserve
   the distinction between relative density and maximum density.
2. Recover checked bearing-table labels, units, increments and footnotes together;
   do not promote raw cell numbers or unverified proposals into claims.
3. Persist successful tile inference and record interruption before long-sheet
   retries. Completed-page checkpoints alone cannot recover an unfinished sheet.
4. Repeat the structural crops sequentially for comparable timing, then complete
   notes/table sheets before attempting a full project on faster hardware.

No OCR threshold, parser, checkpoint implementation or comparison behavior was
changed in this testing pass. Tests and documentation are committed locally; no push.
