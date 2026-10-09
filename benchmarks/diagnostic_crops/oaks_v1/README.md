# Oaks: 20 real-source diagnostic crops

This directory versions the selection and source-checked references, **not extractor-generated answers**.
`selection.json` selects eight geotechnical and twelve structural crops from the
confirmed Oaks pair. The coordinates are displayed/rotated-page PDF points.
Selection used original PDF text and source previews, not predictions/confidence.
Oaks is exposed; this is not blind validation. Some known failures are deliberately
included alongside previously untested passages.

Categories include native notes, forced OCR of native controls, outlined/scanned
notes, three real tables, difficult context/details and possible negative cases.
There are six geotechnical native cases and two forced OCR cases; four structural native cases
and eight structural OCR cases. A forced OCR/native control is not falsely labelled
as an image-only source. No source images or table values are invented.

On 9 October, all 20 crops were prepared at 300 DPI under
`outputs/benchmarks/oaks_crops_v1/`, visually source-checked by the development agent,
and frozen **before inference**. The versioned answers are in
[`source_checked_references.json`](source_checked_references.json): 22 literal facts
across 14 positive crops and six scoped unresolved cases. This is not independent
professional review. Preparation alone did not measure accuracy.

Review found that `struct_12_slab_callout` actually contains a W6X12 framing label,
not the slab callout anticipated by its selection rationale. Its reference records
that discrepancy: it is a negative mixed-content case, **not** a callout-resolution
test. Partial context and unprinted seismic units are explicitly documented.
Revision requires a new prepared benchmark, not changing frozen images or answers.

The first run completed **20/20 cases in 726.32 seconds**, with no timeouts/backend
failures: **5/22 facts recovered**, all **six scoped negative cases** unresolved,
and two duplicate site-class outputs. See
[`run_001_report.json`](run_001_report.json) and the
[findings/limitations report](../../../docs/instructions/oaks_crop_diagnostic_2026_10_09.md).
The raw adapter skips production deduplication, continuations and structured tables;
its percentages are not production accuracy. The findings report also documents
two minor manual-transcript errors discovered after freezing; v1 is unchanged.

## Prepare

From the repository root:

```bash
projenv/bin/python -m src.evaluation.crop_benchmark prepare \
  --selection benchmarks/diagnostic_crops/oaks_v1/selection.json \
  --output outputs/benchmarks/oaks_crops_v1
```

The already prepared directory is not overwritten. Choose `oaks_crops_v2` if revising.
New preparations include `source_review.md`, a source-only gallery with case names,
page numbers and crop images. No model answers are displayed alongside the source.
The script checks PDF hashes, page/bbox bounds and a four-million-pixel crop budget
**before allocating the raster**. It renders only the selected clip, not the enormous
whole drawing. Source/crop hashes, actual raster origin and rotation are recorded.

## Check answers against the PDFs, not predictions

Edit the prepared `reference_template.json` after examining the original crop/page:

- Set top-level `reference_status` to `SOURCE_CHECKED_DIAGNOSTIC`.
- For every case set `review_status: SOURCE_CHECKED`, a truthful `reviewer` identity,
  `source_transcript` and `exhaustive_included_kinds: true` only after checking every
  statement of the specified kinds **within that crop**.
- Set `expected_outcome` to `FOUND` with explicit source claims, or `UNRESOLVED` with
  an empty list. A genuinely unsupported statement is not an invented negative.
- Each expected claim needs `kind`, normalized string `value`, explicit `unit`
  (null only for a categorical observation), `source_quote`, and optional literal
  `conditions`. Optional `parameter` and `qualifier` enforce exact matching.
  Make `source_quote` the complete relevant clause/sentence: predicted citations
  must occur inside that specific quote, not just somewhere else in the crop.
- Keep source-specific density bases, material/foundation conditions and report
  applicability unresolved where appropriate. Do not derive a footing depth from
  a pipe size, a project concrete strength from a schedule's alternative header, or
  a governing report from its date.
- Set `full_crop_transcript: true` only if the transcript covers **all** visible text
  in the crop. Otherwise transcription CER/WER is deliberately not calculated.

Source-checking is development QA, not an extra production input. A developer may
record clearly identified source checks; they must not claim professional engineering
review or independence from the development team. A second source reviewer is useful
before making public accuracy claims. Existing extractor outputs are never references.

## Freeze references before inference

```bash
projenv/bin/python -m src.evaluation.crop_benchmark freeze \
  --benchmark outputs/benchmarks/oaks_crops_v1 \
  --references benchmarks/diagnostic_crops/oaks_v1/source_checked_references.json
```

This refuses unchecked/missing cases, fabricated quotes/conditions, changed images,
and overwrites. It creates immutable-by-policy, hash-bound `references.json` and
`freeze.json`. Do not alter reference answers after observing predictions; version
the benchmark and disclose the change instead.
The local v1 is already frozen; do not repeat freeze on that directory. For a new
preparation, review its own template and hashes rather than reusing these bindings.

## Run with practical limits

```bash
projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v1 \
  --output outputs/benchmarks/oaks_crops_run_001 \
  --per-case-seconds 120 --total-seconds 900 \
  --allow-exposed-regression
```

The current bounded runner requires Linux/macOS (POSIX process-group cleanup). It
uses existing cached PaddleOCR and docTR models, CPU settings unchanged; it refuses
missing cached weights rather than silently downloading. Native cases use native
observations; OCR cases force primary recognition plus secondary comparison and
literal grounding. Raw readings are never promoted merely to make a score pass.

Each crop has its own worker process. Its limit includes model initialization and
recognition; total scheduling budget is 15 minutes plus small fingerprint/report
overhead. Timeouts kill the owned process group and preserve earlier results. A slow
case cannot silently run for hours. Partial/no-text/backend-failure cases do not earn
credit as correct safe abstentions. Scores may therefore reveal substantial timeouts;
the cap is not a promise that all 20 cases finish.

## Resume without repeating successes

Repeat the same command/output with `--resume`. Keep the same per-case budget.
Successfully completed cases are reused only if result hashes, code, runtime,
references, settings and cached model fingerprints still agree. Failures/timeouts
are retried. Each invocation receives the stated total scheduling budget. This
mechanism belongs to the crop harness; it does not make old pipeline checkpoints
compatible with changed OCR code.

## Interpret the report honestly

`report.json` records scoped TP/FP/FN, precision/recall, correct/complete cases,
statuses, per-case wall time and completed-worker peak RAM. `progress.json` and
individual result/log/checkpoint files survive interruption. Reference claims and
inference jobs are separate: no expected answer is supplied to the worker.

Exact kind/value/unit, optional qualifier/parameter, source identity, literal quote,
conditions and one-to-one matching are required. Duplicate outputs cannot inflate
recall. Timeouts remain missed known evidence, not silent exclusions. Transcription
metrics are available only for explicitly complete crop transcripts.

Important boundaries:

- Crops bypass automatic localization, page selection and tiling: test finding them
  on their parent pages separately. These are not full Module 8/9 production runs.
- The table-shaped crops test transcription and safe abstention only. This harness
  does **not** reconstruct structured cells or run PP-Structure. Positive table
  evidence may remain missed; do not interpret that as a measured PP-Structure result.
- Source context is checked literally, not as resolved engineering applicability.
- Small exposed samples establish diagnostic standing, not confidence bounds,
  whole-project recall, independent blind accuracy or release readiness.
- `test_data`, San Gabriel, existing OCR references and inference policies are untouched.

Fourteen controlled benchmark-tool tests pass, including real subprocess native
extraction/resume on a temporary fixture, owned-worker timeout cleanup, reference
freeze/tamper rejection, duplicate scoring, original-coordinate mapping and rotation.
Artificial fixtures remain test-only; they are not any of these real-source cases.
The broader suite runs 283 tests: 279 pass, with the same three failures and one
error already present before this work (bearing exception text, applicability
expectation, quote-variant deduplication and thin table metadata). The benchmark
tool did not weaken those tests or fix unrelated extraction behavior.
