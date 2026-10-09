# Ordered benchmark hardening — 9 October 2026

## Scope and status

Engine commit: `f6f2c56`, local only. The ordered implementation and controlled
verification are complete. Fresh v2 inference completed **20/20 crops in 691.44
seconds (11 minutes 31 seconds)** with no timeouts or backend failures. It recovered
**13/22 facts**, missed nine, and emitted **zero extra scoped facts**. Native facts
are recovered; OCR-dependent positive facts remain unresolved. The benchmark runs
safely, but this does not mean the OCR evidence layer is accuracy-ready.
Only Oaks is used for project regression. San Gabriel and reserved `test_data`
remain untouched. No full-project run, VLM development, implicit table-model
download or confidence-threshold relaxation was performed.

## Changes, in order

1. **Benchmark validity.** The worker invokes the same `collect_evidence` function
   as production Module 9. It includes deduplication, guarded continuations,
   explicit references and the structured-cell consumer. v1 remains unchanged.
   Versioned v2 corrects two extra words in manual pipe transcriptions and replaces
   the framing crop incorrectly labeled as a slab callout with the actual callout.
   The same 22 literal facts remain; conditional bearing caps carry `MAXIMUM`.
   References and crops were frozen before fresh v2 inference. No expected answers
   enter inference jobs. `--native-only` leaves OCR explicitly untested.
2. **Explicit wording and notation.** Support normal-weight concrete strength
   clauses, footings bearing on soil/bedrock before extending below grade,
   explicit feet/inches, inch marks, slab-on-grade thickness and separate bar
   size/spacing. Reject invalid inches, mixed dimensions, ranges, irrelevant joint
   dimensions and note-reference-only callouts. All claims keep literal citations.
3. **Retrieval and context.** Compaction retrieval covers compacted/relative-density
   wording. Sentence-local guards stop an earlier drainage sentence from making a
   later normative requirement falsely conditional. Density bases remain distinct:
   `RELATIVE_COMPACTION`, `RELATIVE_DENSITY`, `MAXIMUM_DENSITY` and
   `MAXIMUM_DRY_DENSITY` are not declared equivalent. A conditional bearing cap
   binds only to an immediately preceding explicit, non-negated/non-example base
   sentence; no increment arithmetic or governing-report choice is made.
4. **OCR alignment and continuations.** Vertical-band checks prevent a tall
   secondary box from bridging neighboring primary lines. Exact punctuation,
   numbers and units still matter. Same-region, same-column wraps are limited to
   two or three independently accepted prose lines with explicit connecting
   grammar; tables, separate paragraphs, conflicts and unchecked lines cannot
   participate. Complete safe three-line wraps replace duplicate two-line versions.
5. **Tables.** A new optional `src.ocr.ruled_tables` backend detects actual closed
   grid cells and attaches their row/column/span coordinates to existing tokens.
   It does not generate OCR, split crossing tokens or invent invisible borders.
   The shared table consumer requires checked labels/headers/values, an explicit
   single unit and unambiguous associations. A bearing title must visibly span
   the table; numeric schedule alternatives are not promoted to project criteria.
   Literal increment instructions are retained, not applied. Ambiguous values,
   missing units/spans and unclosed cells remain unresolved. Structured-cell
   claims are rebuilt from authoritative observations during grounding validation.
   PP-Structure weights are not cached here and were not downloaded or tested.
6. **Retest.** Controlled regressions ran after the implementation stages. Final
   code passed **307 tests in 12.90 seconds** before real v2 inference. A prior
   native-only v2 diagnostic recovered all **13/13 native facts with zero extras**
   across ten crops in 13.01 seconds; ten OCR crops were explicitly untested.
   The final run is fresh, serial, capped at 120 seconds/crop and 900 seconds total,
   with policy-bound successful checkpoints and explicit failure statuses.
   A second full regression run also passed all 307 tests (15.33 seconds).

The original broad-suite baseline was 283 tests: 279 passing, three failures and
one error. The hardening pass fixes incomplete table-span handling and aligns stale
tests with the existing review-only applicability/exact-punctuation policy. It adds
negative assertions rather than removing safety checks. Synthetic test fixtures
are confined to controlled tests; they are not project evidence or benchmark truth.

## Commands and artifacts

```bash
projenv/bin/python -m unittest discover -s tests -t .

projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --output outputs/benchmarks/oaks_v2_final \
  --per-case-seconds 120 --total-seconds 900 --allow-exposed-regression
```

Local v2 is already prepared/frozen: do not prepare/freeze it again. Use a fresh
run output, or add `--resume` only with identical source/crop/reference/code/model/
runtime settings. Older code-bound checkpoints are preserved but incompatible.
The timer covers the scheduled inference loop; fingerprinting and preparation are
outside it. Fresh workers include model initialization, unlike a warm full pipeline.

Versioned selection/references: `benchmarks/diagnostic_crops/oaks_v2/`.
Local crops/freeze: `outputs/benchmarks/oaks_crops_v2/`.
Local predictions/checkpoints/logs: `outputs/benchmarks/oaks_v2_final/`.
Versioned, byte-identical report snapshot:
[`final_report.json`](../../benchmarks/diagnostic_crops/oaks_v2/final_report.json).

For the integrated pipeline, explicitly select the lightweight table option with
`--ocr-tables --ocr-table-backend ruled`; leaving the backend unset still selects
PP-Structure when tables are enabled. Standalone region processing uses
`--enable-ruled-tables --render-manifest ...`. OpenCV (`cv2`, present in this OCR
environment) is required; dependency/geometry/budget failures are recorded rather
than converted into successful cell claims. Secondary agreement and semantic
grounding are still required before numeric evidence is accepted.

## Measured extraction and safety

| Scope | Cases completed | Matched facts | Missed facts | Extra scoped facts |
| --- | ---: | ---: | ---: | ---: |
| Geotechnical | 8 | 7 | 3 | 0 |
| Structural | 12 | 6 | 6 | 0 |
| Native text | 10 | 13 | 0 | 0 |
| Forced OCR | 10 | 0 | 9 | 0 |
| Table subset (included above) | 3 | 0 | 6 | 0 |

Scoped precision is **100% (13/13 emitted target facts)**, recall **59.09% (13/22)**,
and exact scoped case correctness **15/20 (75%)**. All six scoped negatives remain
correctly unresolved. This is not an assertion that every output of any kind is
correct: only the frozen, exhaustively checked included kinds are scored. Eighteen
all-kind `FOUND` observations passed literal grounding in the integrity audit;
five are outside the numeric target scope, including explicit references.

The old v1 diagnostic recovered 5/22 facts and emitted two duplicate site-class
facts. v2 now recovers both native conditional bearing caps, native backfill
compaction, concrete strength, feet-inch embedment, and distinct slab/bar/spacing
facts. The native semantic path improved from 5/13 to 13/13 target matches.
This comparison is diagnostic: v1 used a narrower adapter, two imperfect manual
transcriptions and a mislabeled negative crop. It is not a blind accuracy gain or
a controlled whole-pipeline speed comparison.

### Reading is separate from accepted evidence

On the **four OCR crops marked with full manual transcripts**, primary draft
character error rate is **140/2,259 = 6.20%**, word error rate
**27/360 = 7.50%**, and whole-crop critical-sequence exactness **2/4**. These are
development-agent transcript diagnostics, not independently certified reading
accuracy. Table, partial-symbol and clipped/reference-only crops are not given a
full-transcript score. The seven eligible native transcripts have zero character
and word errors. Full-transcript metrics use case/whitespace normalization only.
Most OCR transcript error here is in the fill-density crop: a later rock/fill
sentence is missed and rendered as fragmentary text. It is not just a number/unit
normalization problem.

Across the ten OCR crops, **62 primary tokens are `KEEP_PRIMARY`, 99 `REVIEW`**.
Confirmed isolated numbers or fragments do not establish a complete requirement.
The 90% compaction line on geotechnical page 17 agrees exactly between engines,
but minimum docTR confidence is approximately **0.538**, below the unchanged
critical threshold of **0.95**. Neighboring context also has reading conflicts.
The guarded continuation therefore cannot use those lines. Fill/trench notes have
additional conflicts or low-confidence readings. They remain unresolved, not guessed.

The grid path detected **6 foundation-table cells, 14 soil-bearing-table cells and
74 rebar-schedule cells**. This is detected topology, not measured cell-localization
accuracy. Headers/units/context are not all independently accepted; the soil-bearing
title is not safely supplied as a full-width checked cell. None of the six target
table facts is promoted. Numeric schedule alternatives remain non-project-specific.
Warnings include three `UNASSIGNED_TABLE_TEXT_REMAINS_REVIEW_ONLY` entries and one
discarded empty docTR word (`INVALID_DOCTR_WORD`); no whole backend failed.

### Runtime and recoverability

OCR workers take **27.45–102.23 seconds**, median **67.34 seconds**, mean **67.71
seconds**, including fresh model initialization per crop. Peak completed-worker
process memory is **3,144,044,544 bytes (2.93 GiB)**, not total system RAM usage.
These small supplied crops are not full-page throughput. Measurements are not a
controlled hardware/load comparison; a regression rerun overlapped the final crop.

All **20 checkpoint/result/policy bindings** were read-only verified after inference,
all scored rows reproduced, all accepted claims re-grounded, and original PDF/crop/
reference hashes rechecked. No successful inference was repeated. Resume mechanics
are also covered by controlled tests; this audit is not another real-data resume run.

```text
manifest   948eecfe9390bb98defc6bf82028c6017abb147745b9614055531f875a5ee61a
references e1ccbdf1969e3e9cfb668f9b2f3b05ab213b6fad92839d0aa807ff4f69b7eb10
freeze     fe19dd1a6bb077d792b8438c009edfac99ba74356bd576bbec97d6bdaaa9b758
policy     baa3e0f2fcf258d67da4a28d814e2a638b636f20a8d436dc402a9a488bb6d779
report     e331fd69e1e770ce91db724cdfac8b426606ec769b886c3666f61107dbdd5d17
```

## Remaining gate before more expensive validation

The five implementation stages and this bounded regression are finished; the
outstanding gate is **positive OCR evidence recovery**, not benchmark execution.
Further work must investigate target-span readings, confidence calibration and
complete condition/header confirmation against independently checked source answers.
Do not lower thresholds merely to make these cases pass or replace missing OCR facts
with native answers in the forced-OCR branch. PP-Structure/general unruled tables,
whole-sheet localization/targeting recall, full Oaks throughput and a new untouched
project remain unverified. Keep reserved `test_data` unopened until authorization.

## Interpretation limits

These deliberately chosen, source-localized crops bypass page localization and
geotechnical-guided whole-sheet search. The worker shares production semantic
collection, not the entire full-project routing pipeline. Structural notes on a
drawing-set page do not establish generalization to every kind of structural report.
Source references were development-agent checked, not independently professionally
reviewed. Oaks was already exposed. No figure from this test is fresh blind accuracy,
engineering approval, full-project completion, or a release-readiness result.
`FOUND` means a literal grounded observation; applicability remains unresolved.
Table structure testing here covers closed ruled grids only, not PP-Structure or
general unruled-table interpretation. A readable draft and accepted engineering
evidence are different outcomes and must be reported separately.
