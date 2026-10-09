# Oaks source-crop diagnostic — 9 October 2026

## Outcome

All **20/20 crops completed** under the 120-second per-case / 900-second total
scheduling policy. The inference loop took **726.32 seconds (12 minutes 6 seconds)**,
plus preparation, source review and input fingerprinting outside that timer.
No timeout, backend failure, empty reading or not-run case occurred.
All ten OCR crops completed primary PaddleOCR plus secondary docTR processing;
there were no secondary-failure warnings. This does **not** establish that every
OCR token is correct.

Against 22 frozen literal target facts, the crop adapter recovered **5**, missed
**17**, and emitted **two duplicate site-class observations**. Raw harness
precision is **71.43%**, recall **22.73%**, and exact scoped case correctness is
**8/20 (40%)**. All **six scoped negative cases** were correctly unresolved.
These are diagnostic adapter scores, **not full-project accuracy or release readiness**.

## Correct answers first, measured performance second

We do not assign an expected accuracy percentage. We first inspect the original
PDF-rendered crops, record the answers and applicable literal conditions, freeze
those references, and only then compare extractor output against them.
No expected answer is supplied to an inference worker.

The references contain 22 facts in 14 positive crops and six scoped unresolved
crops. Only the listed evidence kinds inside each crop are assessed. All are
real Oaks source material; no synthetic document evidence was introduced.
The reviewer was the development agent, not an independent engineer. This exposed,
purposeful selection includes known hard cases; its percentages do not estimate
the frequency of errors in new projects.

The recorded references distinguish base bearing capacities from dimension-dependent
maximums, retaining-wall requirements from pipe dimensions, and different compaction
density bases. A conditional recommendation is a literal report fact, not proof
that it governs this project's design. Units not printed in the seismic crop
are not supplied from engineering assumptions.

## Run and artifacts

Engine/evaluator code: local commit `2145d35`; no engine, model, threshold or
scoring-code changes were made during this test. References were frozen before
the first inference. Source PDFs and reserved `test_data` were not modified;
San Gabriel was not tested.

- Selection and source references: `benchmarks/diagnostic_crops/oaks_v1/`.
- Crops, original blank template, gallery and frozen bindings:
  `outputs/benchmarks/oaks_crops_v1/`.
- Full results, token/evidence observations, worker logs, progress and checksums:
  `outputs/benchmarks/oaks_crops_run_001/`.
- Versioned report snapshot:
  [run_001_report.json](../../benchmarks/diagnostic_crops/oaks_v1/run_001_report.json).

Successful outputs were saved after each crop. A subsequent read-only integrity
check verified all 20 successful checkpoint/result bindings, frozen references,
crop hashes and original PDF hashes. No successful inference was repeated.
This validates persisted integrity, not a new real-data resume run.

```bash
projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v1 \
  --output outputs/benchmarks/oaks_crops_run_001 \
  --per-case-seconds 120 --total-seconds 900 --allow-exposed-regression --resume
```

Use this only if code, models, references and settings still match. A resume
overwrites the current invocation's report timing; the versioned snapshot preserves
the original measurement. Use a fresh version/output after engine changes.

Bindings for audit:

```text
manifest       52987b5f71de8af61ea556f3a8263496ea164abf2f71dfab653b8bf3623d7aad
references     734df14021451e80336358ec39f70688ddade801efac76c8d340264f9f735bdd
freeze         93f47b7bbd050f1f28efab93836cc05eab8244c64b67dfe958eb7e5fe1140ff6
policy         2ddceca65515a772ae797907445d86ff03070b4ff30b062cd2dc03103925ac0a
original report 829b6f52e1c2b8ea0096f5109b408f1e2222ddbd4f62b306d68875f205bba527
```

## Coverage and performance

| Scope | Completed crops | Matched facts | Missed facts | Extra outputs |
| --- | ---: | ---: | ---: | ---: |
| Geotechnical | 8 | 4 | 6 | 0 |
| Structural | 12 | 1 | 11 | 2 duplicates |
| Native text | 10 | 5 | 8 | 2 duplicates |
| Forced OCR | 10 | 0 | 9 | 0 |
| Table-shaped subset | 3 | 0 | 6 | 0 |

OCR workers took **36.80–105.88 seconds**, median **73.48 seconds**, mean
**71.27 seconds**, including cold model initialization per crop. Maximum
completed-worker peak RAM was **3,179,220,992 bytes (2.96 GiB)**.
This is process peak memory, not total machine RAM usage. Supplied small crops
and serial workers explain why this is not comparable to large full-page renders
from the earlier 45-minute attempt. Do not extrapolate a full-project duration
or claim a measured pipeline speed-up from these crop times.

## Per-crop results

Every status below is `SUCCEEDED`: the worker finished, not necessarily that
it extracted correct evidence. TP/FP/FN count matches, extras and misses.

| Crop | Mode | Seconds | TP / FP / FN | Observation |
| --- | --- | ---: | --- | --- |
| geo_01_bearing_2016 | native | 0.42 | 1 / 0 / 1 | Base 4,000 psf found; conditional 5,000 psf upper limit missed. |
| geo_02_bearing_2019 | native | 0.52 | 1 / 0 / 1 | Base 3,000 psf found; conditional 5,000 psf upper limit missed; passive pressure not promoted. |
| geo_03_embedment | native | 0.52 | 1 / 0 / 0 | 12-inch retaining-wall minimum with material/setback context found. |
| geo_04_conditional_wall | native | 0.47 | 1 / 0 / 0 | 12-inch recommendation with conditional context found; governing applicability remains unresolved. |
| geo_05_compaction | ocr | 79.30 | 0 / 0 / 1 | Primary reads 90%; OCR review gate blocks acceptance; split context not assembled by adapter. |
| geo_06_backfill_2019 | native | 0.57 | 0 / 0 / 1 | Native 90% read; CONDITIONAL_CONTEXT abstention despite a literal backfill requirement. |
| geo_07_foundation_table | ocr | 87.18 | 0 / 0 / 2 | Depth/width read; no structured-cell adapter path (two expected facts missed). |
| geo_08_pipe_not_footing | native | 0.47 | 0 / 0 / 0 | Pipe/rock dimensions correctly not classified as footing embedment. |
| struct_01_concrete_note | native | 0.87 | 0 / 0 / 1 | Readable 3,000 psi concrete clause; NO_EXPLICIT_SUPPORTED_STATEMENT. |
| struct_02_seismic | native | 0.72 | 1 / 2 / 0 | Site class B found three times; two adapter duplicates penalized. No implied g units. |
| struct_03_footing_conditions | native | 0.87 | 0 / 0 / 1 | Literal note retained; 1'-0" not normalized as 12-inch embedment. |
| struct_04_slab_note | native | 0.77 | 0 / 0 / 3 | Readable 4-inch slab, #4 bars, 18-inch OC; all three numeric facts missed. |
| struct_05_fill_density | ocr | 67.65 | 0 / 0 / 1 | 90 percent read; critical context/text errors and OCR review block acceptance. |
| struct_06_trench_density | ocr | 47.57 | 0 / 0 / 1 | Both engines read relative density of 90%; candidate stage emits no compaction evidence. |
| struct_07_grading_context | ocr | 57.27 | 0 / 0 / 0 | Administrative note correctly unresolved for scoped numeric kinds. |
| struct_08_erosion_not_foundation | ocr | 87.37 | 0 / 0 / 0 | Erosion/trash note correctly unresolved for scoped numeric kinds. |
| struct_09_soil_bearing_table | ocr | 63.99 | 0 / 0 / 4 | 3,000/5,000 and 12-inch cells read; all four facts missed without cell reconstruction. |
| struct_10_rebar_table | ocr | 105.88 | 0 / 0 / 0 | Generic schedule alternatives not promoted to selected project design values. |
| struct_11_footing_detail | ocr | 79.65 | 0 / 0 / 0 | SEE PLAN dimensions unresolved; joint/bar dimensions not borrowed as footing width/depth. |
| struct_12_slab_callout | ocr | 36.80 | 0 / 0 / 0 | Actual crop is W6X12 framing, not the anticipated slab callout; no thickness invented. |

## What needs attention

1. **Explicit wording and notation.** The native structural text is readable, but
   concrete-strength wording, `1'-0"` embedment, `4"` slab thickness and
   `#4 AT 18" OC` are not recovered as normalized numeric facts. Reading quality
   and semantic extraction are separate problems.
2. **Retrieval vocabulary and conditions.** Both engines read the trench's
   `RELATIVE DENSITY OF 90%`, but no compaction candidate is produced. The native
   backfill's 90% statement is blocked by conditional-context handling. Supporting
   these phrases must preserve their distinct density bases, not equate them.
3. **OCR agreement and local context.** The geotechnical OCR control reads 90%,
   yet review actions prevent acceptance. The fill crop has missing/incorrect
   surrounding text; docTR reads an eight-inch limit as O. Keep safe review gates,
   and investigate alignment/continuations without borrowing unrelated columns.
4. **Maximum-bearing limits.** The two native base capacities are found, but both
   explicitly printed 5,000-psf conditional upper limits are missed. They must
   remain distinct from base capacities and increases.
5. **Production-faithful evaluation.** Before claiming a pipeline score, exercise
   production deduplication, continuation candidates, structured tables and
   automatic localization on a bounded source-checked subset. These omissions
   currently contribute to measured duplicates and missed table facts.

These are findings and next-test/fix priorities, not changes to engine behavior.

## Important benchmark limitations and QA findings

- The adapter calls candidate extraction directly. It does **not** execute the
  full Module 9 `extract` workflow: evidence-ID deduplication, continuation candidates,
  structured table extraction and separate reference-label scans are omitted.
  The two counted extras are identical `SITE CLASS: B` facts; production already
  merges matching evidence IDs. They are not two invented engineering values.
  Do not present raw adapter precision as production precision. The scorer was
  **not changed after seeing this duplication**.
- All table-category tokens are deliberately review-only. Six expected positive
  table facts therefore cannot be accepted through this adapter. The overall
  22.73% recall includes these misses; it is not a PP-Structure accuracy measure.
  Excluding those six facts descriptively gives **5/16 (31.25%) non-table recovery**,
  still a weak, non-independent crop diagnostic, not a replacement benchmark score.
- Supplied crops bypass finding evidence on full pages. No whole-project selection,
  localization, comparison inventory or engineering compliance decision was tested.
- `struct_12_slab_callout` does not contain the anticipated callout; it actually
  contains W6X12 framing and linework. It is scored as a genuine negative crop.
  A new version must select a real callout before testing cross-reference resolution.
- Post-run source/transcript audit identified an extra word `an` in the collector-pipe
  parenthesis in the manually entered `geo_06_backfill_2019` and
  `geo_08_pipe_not_footing` transcripts. This does not affect any expected target
  quote or normalized evidence score, but their one-word transcript differences
  must **not** be blamed on extraction. Mathematical symbol/spacing conventions
  also affect seismic text scores. Frozen v1 was left unchanged; correct these
  only in a disclosed new reference version. Do not publish the raw CER/WER as
  independently checked OCR accuracy.
- A second source reviewer and a fresh project are still required for stronger
  accuracy claims. These results give a reproducible development starting point,
  not a reliable professional verification product.

## Verification performed

After inference, the focused harness suite passed **14/14** tests
(`projenv/bin/python -m unittest tests.evaluation.test_crop_benchmark -v`,
0.815 seconds). Controlled fixtures test mechanics only and never enter real
project references. No extraction code changed in this turn, so the broad suite
was not rerun; the last recorded broader suite remains 279/283 with four known
pre-existing failures. Frozen references and all successful artifacts passed the
post-run checksum check.
