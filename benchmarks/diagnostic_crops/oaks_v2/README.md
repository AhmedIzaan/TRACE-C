# Oaks exposed crop benchmark v2

v1 is preserved. v2 corrects two manually transcribed pipe paragraphs and replaces
the mislabeled framing crop with the actual `SLAB ON GRADE, SEE NOTE #3` callout.
That reference does not supply a local numeric thickness. References were frozen
before new inference and remain agent-source-checked, not independently reviewed.
The 22 facts/14 positive and six unresolved cases are unchanged; conditional
maximum bearing values explicitly carry parameter `MAXIMUM`.

Completed result: **20/20 crops**, **691.44 seconds**, **13 matches / 0 extras /
9 misses**, **13/13 native target facts**, **0/9 OCR target facts**, all six scoped
negatives correct. See [`final_report.json`](final_report.json) and
[`benchmark_hardening_results_2026_10_09.md`](../../../docs/instructions/benchmark_hardening_results_2026_10_09.md).
This establishes safe bounded execution, not OCR evidence readiness.

The crop worker now invokes shared production evidence collection, including
deduplication, safe continuations, reference scans and the structured-cell consumer.
This still bypasses whole-page localization and full-project processing. Structured
table capabilities and missing model weights must be reported, never fabricated.
The new run uses detected closed ruled cells plus existing PaddleOCR readings,
independently checked by docTR. Unclosed/ambiguous grids remain unresolved.
`pp_structure_tested` is false: missing PP-Structure models were not downloaded.
Structured-cell scoring matches each independently grounded cited cell against
the manual transcript; prose still requires a contiguous literal quote.
Reference notes describing the old adapter's table limitation are historical,
not edits to the now-frozen expected answers.

Run from the repository root (local v2 is already prepared/frozen):

```bash
projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --output outputs/benchmarks/oaks_v2_final \
  --per-case-seconds 120 --total-seconds 900 --allow-exposed-regression
```

Use a fresh output, or `--resume` only with identical code/model/reference/runtime
bindings. Reference answers never enter worker jobs. Error/timeout/empty cases
cannot count as correct abstentions. See the ordered hardening plan under
`docs/instructions/benchmark_hardening_plan.md`.
