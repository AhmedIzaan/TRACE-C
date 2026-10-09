# Adaptive OCR hardening

This is a bounded robustness improvement, not a claim that arbitrary drawings are
readable or that OCR confidence equals measured accuracy. Oaks remains an exposed
development dataset. Frozen v1/v2 references are not changed to fit predictions.

## Implemented behavior

1. docTR retries low-confidence detected words using two source-image variants:
   white padding and padded autocontrast. No expected answers or primary text are
   supplied to recognition. Critical readings are prioritized.
2. Both rereadings must reproduce the original literal text before the minimum of
   their scores can replace the original score. Original scores, source crop hash,
   pixel coordinates, variant outputs and failures remain in `retry_attempts` in
   secondary-region results/checkpoints. Different numbers/fractions are conflicts,
   never automatic spelling corrections. Same-model retries are not independent
   confirmation: primary/secondary agreement is still required.
3. Confidence checks use the actual recognizer token granularity: ordinary words
   require 0.90; numeric/unit readings and important qualifiers/negations require
   0.95. A primary line containing numbers still requires 0.95. Whole readings must
   still agree; unchecked sentence fragments are not promoted to evidence.
4. Checked prose continuations can include up to six adjacent lines. Existing
   same-region, same-column, paragraph/list boundary and no-table guards remain.
   Explicit wrapped standard references following a numeric requirement are kept.
5. Table headers can combine contiguous same-column label/unit cells in the first
   three header rows. All cells must pass grounding. Conflicting units, depth/width
   ambiguity, neighboring-column units and uncertain titles remain unresolved.
   Maximum-bearing increment instructions are collected from merged cells too;
   uncertain instructions prevent promotion of the associated maximum value.
6. The crop runner supports repeatable `--case-id` filters. Unselected cases are
   explicitly untested, not counted as successful negative controls. Selection is
   bound into resume policy, alongside code, models and references.

## Limits and operation

Defaults: 48 low-confidence words per region, 20-second retry scheduling budget,
16-million-pixel source crop, 200,000 pixels per pair of padded word variants.
The time budget is checked between inference calls; it cannot interrupt a stuck
model. Benchmark workers retain their hard process deadline. Retry failures retain
the original OCR result. Region checkpoints save completed retries with the region;
they do not checkpoint each in-flight word individually.

Standalone secondary OCR accepts `--no-adaptive-retries`,
`--adaptive-max-words`, and `--adaptive-max-seconds`. Programmatic integration uses
`IntegratedOCRConfig(doctr=DocTRConfig(adaptive=AdaptiveConfig(...)))`.
Use fresh output directories after a code/configuration change. Do not force reuse
of previous code-bound checkpoints.

Focused real-model smoke command:

```bash
projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --output outputs/benchmarks/oaks_adaptive_smoke \
  --case-id geo_05_compaction --case-id struct_06_trench_density \
  --case-id struct_09_soil_bearing_table \
  --per-case-seconds 120 --total-seconds 360 --allow-exposed-regression
```

## Remaining limits

These changes do not recover text that neither detector found. They do not provide
handwriting recognition, general diagram reasoning, arbitrary rotated-word
rectification, automatic table-title attachment, calibrated probabilities, or
automatic resolution of a genuine OCR disagreement. Missing rock/fill sentences,
unconfirmed table titles and ambiguous conditions still require further work.
Longer joins cannot rescue an unchecked line. No new model download, VLM stage,
San Gabriel run or reserved `test_data` evaluation is part of this pass.

## Verification

The pre-change suite passed 307 tests. The final revised suite passed **317 tests**,
including controlled retry conflicts, invalid scores, allocation limits, opt-out,
confidence granularity and multirow table-header provenance. Controlled fixtures
are software tests, not manufactured document benchmark answers.
The three-case real-model smoke completed in **195.12 seconds**, without failures
or timeouts (`outputs/benchmarks/oaks_adaptive_smoke`). It recovered **0 of the six
target facts in the three tested cases**, with one scoped false positive: a maximum
bearing value omitted its merged-cell increment condition. All other 17 cases were
explicitly untested. The report's overall 22-fact denominator includes those
unrun cases and must not be described as measured full-benchmark recall.

That run exposed the merged-cell context bug described above. The fix now retains
the uncertain condition and abstains. A regression covers both unchecked and checked
merged-cell instructions; replaying the saved table observations emits no FOUND
claim. The original smoke output remains unchanged as a diagnostic record.

The fresh post-fix table-only verification completed successfully in **70.98
seconds**, with **0 false positives and 0/4 target facts recovered**
(`outputs/benchmarks/oaks_adaptive_table_verification/report.json`). It confirms the
unsafe promotion is prevented, not that the table is now successfully extracted.
The other 19 cases were explicitly untested in this follow-up.

Word rereads improved several raw recognition scores but did **not** establish
positive evidence recovery. Further recognition/context work is still needed;
this pass must not be described as fixing every observed OCR miss or making the
engine universally reliable. No full-project performance claim is supported.
