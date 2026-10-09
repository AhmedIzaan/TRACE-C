# Ordered benchmark hardening

Scope: authorized Oaks exposed-development regression only. San Gabriel and reserved
`test_data` are not tested or used for tuning. Local commits only; no push.
Historical v1 references/results are immutable. No confidence threshold is lowered.

1. Version v2 references/crop correction; use shared production evidence collection
   (deduplication, continuations, reference scans and structured-cell extraction).
   Freeze expected answers before inference. Declare table capabilities explicitly.
2. Add exact native wording/architectural notation support with literal citations;
   keep signed, mixed, range and unsupported associations in review.
3. Improve retrieval and sentence-local condition handling; preserve distinct density
   bases and separate base bearing pressure from conditional maximum limits.
4. Improve spatial OCR alignment and strictly bounded same-column continuations.
   Numerical conflicts, missing context and low confidence remain unresolved.
5. Verify structured tables independently; reject ambiguous/missing units, cells,
   spanning associations and generic schedule alternatives as project requirements.
   Cached PP-Structure models are absent: do not download implicitly or pretend they
   were tested. A generic detected ruled-grid path may use existing checked OCR.
6. Run regressions after each stage, then fresh v2 Oaks crops under 120 seconds/case
   and 900 seconds total; preserve results, failures and resumable checkpoints.
   Report coverage/reading/semantic extraction/safety/runtime separately. A crop
   diagnostic is not full-project or blind accuracy.

Baseline: 283 tests, 279 passing, three failures and one error already recorded.
Known failures: unresolved-applicability assertions, exact punctuation deduplication
expectation, and missing table-span handling. Preserve safety policy when resolving
stale expectations; add explicit negative assertions rather than deleting guards.

Execution record (2026-10-09): all six stages completed. Engine commit `f6f2c56`,
307/307 passing controlled tests. Fresh v2: 20/20 crops in 691.44 seconds, 13/22
target matches, zero extras, all six scoped negatives correct. Native targets:
13/13; OCR targets: 0/9, still unresolved. PP-Structure was not run. Full details
and remaining accuracy gates: `benchmark_hardening_results_2026_10_09.md`.
