# OCR reliability coding-pass validation — 9 October 2026

The six-part coding pass at commit `822a7e9defb428b08fb8bc432f04bf48193a2215`
passes the software regressions, but **does not improve accepted OCR evidence
recovery on the frozen Oaks v2 benchmark**. No extractor/OCR code was changed during
this validation. Oaks remains an exposed development dataset; San Gabriel and the
reserved `test_data` were not accessed.

## Completed checks

- Full regression suite: **326/326 passed**, in 12.352 seconds.
- Fresh inference: **20/20 crops completed**, with zero failed/empty cases or timeouts.
- Runtime: **729.41 seconds (12 minutes 9 seconds)**, including separate model
  initialization for each OCR crop. Hard caps: 120 seconds/crop, 900 seconds/run.
- Maximum completed-worker peak RSS: **3,155,070,976 bytes (2.94 GiB)**.
- Saved scores reproduced from the frozen references and raw result files.
- All **20 result/checkpoint hashes** match their policy and result files.
- Frozen manifest/reference hashes match the policy. The runner also completed its
  source, code and model integrity checks; worker jobs contain no expected answers.

## Evidence results

| Scope | Matched target facts | Missed target facts | Scoped false positives |
| --- | ---: | ---: | ---: |
| Native text, 10 crops | 13/13 | 0 | 0 |
| OCR, 10 crops | 0/9 | 9 | 0 |
| All 20 crops | 13/22 | 9 | 0 |

Overall scoped recall is **59.09%** and precision is **100%**, based entirely on the
13 accepted native target facts. OCR precision is undefined because no OCR target
fact was accepted. **15/20 cases** are correct, including all **six scoped negative
cases**. This is the same target-fact result as `outputs/benchmarks/oaks_v2_final/`.
The earlier full run took 691.44 seconds; the new run took about 38 seconds longer.
That single comparison does not establish steady-state processing speed.

There are 18 all-kind FOUND records: 13 scored target facts plus five out-of-scope
foundation-note/reference records. Zero scoped false positives does not establish
precision for every unscored evidence family or document page.

## Remaining misses

| Crop | Missed facts | Observed blocker |
| --- | ---: | --- |
| `geo_05_compaction` | 1 | All seven primary lines remain REVIEW. Secondary scores for minimum/90% remain insufficient; source readings also conflict. |
| `geo_07_foundation_table` | 2 | Detected cells do not supply fully checked label/unit/value associations. |
| `struct_05_fill_density` | 1 | The completeness audit rejects an omitted continuation; other readings remain unresolved and the primary transcript still misses text. |
| `struct_06_trench_density` | 1 | The trench subject and density lines remain REVIEW despite high primary scores; the complete independently checked requirement is unavailable. |
| `struct_09_soil_bearing_table` | 4 | Numbers alone pass some checks, but units, merged increment context and the wrapped starred footnote remain unresolved. |

The three previously highlighted crops still recover **0/6 target facts**. The new
table review records correctly retain unresolved values instead of silently losing
them, and the fill-density audit prevents an incomplete requirement from becoming
FOUND. These are useful diagnostics/safeguards, not positive extraction recovery.

## What adaptive preprocessing actually did

Across all OCR crops, retries recorded **156 STABLE_REREADING**, **38 CONFLICT** and
**62 UNRESOLVED** outcomes. Operations recorded: 160 small-text upscales, 27
source-polygon rotations and three low-contrast adjustments. These counts overlap;
multiple operations can apply to one retry. A stable rereading means the same text
received a higher raw score; it is not independent proof that the text is correct.

Primary OCR decisions improved from the earlier full run's 62 KEEP_PRIMARY / 99
REVIEW to **78 KEEP_PRIMARY / 83 REVIEW**, but accepted target facts did not improve.
For example, geotechnical 90% still has secondary confidence about 0.873, below the
critical threshold. On one standard-letter retry, padding reads `D` while the
quality-adjusted variant reads `a`; the conflict is preserved rather than promoted.

The four eligible full OCR transcripts have **140/2,259 character errors (6.20%)**
and **27/360 word errors (7.50%)**, with critical sequences exact in **2/4** crops.
These primary-text measurements are unchanged from the earlier full run. Word
preparation changes secondary rereads; it does not repair the primary detector's
missing text. Closed-grid processing detected **94 cells** in three table crops,
but recovered none of the six positive table target facts. PP-Structure was not run.

Warnings: three unassigned-table-text warnings and one discarded invalid/empty
docTR word. None caused a backend failure or a crop timeout.

## Localization scope

The accuracy benchmark supplies source-selected crops and bypasses production
page localization, routing and integrated checkpoints. It cannot validate the
geotechnical-first targeting feature's recall or whole-project speed.

A separate bounded geometry/path diagnostic used Oaks structural page 31 and topics
from completed geotechnical results. It found 22 native matching blocks, selected no
bounded native-first regions, and fell back to the locator path. That path was
checked with a backend stub, without real localization OCR inference. The fallback
remains explicit; this check does not demonstrate a faster native shortcut or
automatic localization accuracy. The full regression suite includes controlled
localization tests.

## Artifacts and reproduction

Generated output: `outputs/benchmarks/oaks_reliability_validation_2026_10_09/`.
Inspect `report.json`, `policy.json`, individual `*.result.json`, worker logs,
checkpoints and `regression.log`. Generated outputs are ignored by Git.

```bash
projenv/bin/python -m unittest discover -s tests -t .
projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --output outputs/benchmarks/oaks_reliability_validation_2026_10_09 \
  --per-case-seconds 120 --total-seconds 900 --allow-exposed-regression
```

Use a fresh output name to repeat inference; the recorded directory already exists.
The frozen input hashes are:

- Manifest: `948eecfe9390bb98defc6bf82028c6017abb147745b9614055531f875a5ee61a`.
- References: `e1ccbdf1969e3e9cfb668f9b2f3b05ab213b6fad92839d0aa807ff4f69b7eb10`.

The references are development-agent source-checked, not independently professionally
reviewed. Full-project accuracy/performance, real localization recall, calibrated
acceptance and untouched-project blind validation remain unverified. The next
accuracy task is to recover complete note/standard/condition readings and explicit
table associations while preserving independently checked source citations.
