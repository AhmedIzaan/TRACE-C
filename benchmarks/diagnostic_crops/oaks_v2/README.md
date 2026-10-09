# Oaks exposed crop benchmark v2

v1 is preserved. v2 corrects two manually transcribed pipe paragraphs and replaces
the mislabeled framing crop with the actual `SLAB ON GRADE, SEE NOTE #3` callout.
That reference does not supply a local numeric thickness. References were frozen
before new inference and remain agent-source-checked, not independently reviewed.
The 22 facts/14 positive and six unresolved cases are unchanged; conditional
maximum bearing values explicitly carry parameter `MAXIMUM`.

The crop worker now invokes shared production evidence collection, including
deduplication, safe continuations, reference scans and the structured-cell consumer.
This still bypasses whole-page localization and full-project processing. Structured
table capabilities and missing model weights must be reported, never fabricated.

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
