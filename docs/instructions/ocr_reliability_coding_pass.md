# Six-part OCR reliability coding pass

> Subsequent validation on 9 October 2026 is now complete: 326 regression tests
> pass; the full 20-crop Oaks benchmark recovers 13/13 native facts and 0/9 OCR
> facts, with zero scoped false positives. See
> [the validation report](ocr_reliability_validation_2026_10_09.md). The original
> no-testing implementation history below is retained; it is no longer the current
> validation status.

Implemented on 9 October 2026. At the user's request, **no tests, compilation
checks, benchmark runs, OCR inference or dataset evaluation were executed** for
this pass. Earlier 317-test and Oaks results describe earlier code, not this code.
New regression cases are provided for later execution; they are controlled
software fixtures, not synthetic project reference answers.

## Changes by improvement

1. **Targeted reading:** structural retrieval searches embedded text before
   allocating the low-resolution OCR locator. Topic synonyms come from the
   geotechnical plan, never matching numeric values. OCR locator seeds require
   confidence >= 0.85. Note-sized windows use source text height and preserve
   neighboring context. Dense/overflow selection falls back to the full tiled
   reader. Unselected areas remain explicitly unresolved.
2. **Adaptive preparation:** word retries inspect source-polygon angle, text
   dimensions and intensity contrast. A source-padded variant is compared with a
   geometry-rotated, small-text-upscaled and/or contrast-adjusted variant. All
   allocations remain pixel-budgeted; operations and measurements are recorded.
   Interpolation does not recover missing source detail. No guessed text is fed
   back to recognition, and actual text conflicts cannot be corrected by choosing
   the most convenient variant. This is word preparation, not arbitrary full-page
   orientation detection or higher-DPI PDF rerendering.
3. **Complete requirements:** prose claims carry a reproducible requirement audit
   with full-context citations. Supported numeric requirements need an explicit
   subject and unit. Truncated standards, trailing conditional connectors and
   nearby omitted continuations block acceptance. Independent literal validation
   rebuilds the audit. Missing context is not borrowed from another paragraph.
4. **Tables:** label/unit/value grounding retains merged increment instructions.
   Explicit footnote markers require a checked complete note associated with one
   table in the same region. Geometry only proposes the association; it never
   overrides OCR agreement. Wrapped or ambiguous footnotes remain unresolved.
   Numeric cells without a safe association now produce explicit table review
   records instead of disappearing silently.
5. **Measurement:** benchmark reports separate completed-case precision/recall,
   coverage, not-run facts, failures and abstention reasons. Legacy top-level
   accuracy is null for partial runs. Completed-only metrics must always be shown
   with coverage, since excluding failures can make them optimistic. Frozen
   source-checked references remain unchanged; none are generated from predictions.
6. **Honest abstention:** incomplete requirements cannot become FOUND evidence.
   Table reviews contain null normalized values. OCR comparison records include
   unresolved token IDs, low-confidence secondary token IDs and a next-action
   category (backend retry, missing-text localization, conflict review or
   low-confidence-context review). An unresolved result is not a compliance failure
   or proof that the other report lacks the requirement.

## Where to inspect the outputs after running

- Secondary region `retry_attempts`: source hash, original score, variant readings,
  preprocessing measurements and budget limits.
- Secondary comparisons: `next_action`, `unconfirmed_primary_token_ids`, and
  `low_confidence_secondary_token_ids`.
- Normalized evidence: `requirement_audit`, full-context citations and reason codes.
- Evidence review queue: unresolved numeric table cells and incomplete requirements.
- Benchmark report: `coverage_and_accuracy`, including completed-case metrics and
  explicit coverage/failure accounting.

## Later verification commands — not run during this pass

First run the controlled suite:

```bash
projenv/bin/python -m unittest discover -s tests -t .
```

Then use a **fresh output directory** for the six facts in the three exposed Oaks
crops. Do not overwrite older runs or force old code-bound checkpoints to resume:

```bash
projenv/bin/python -m src.evaluation.crop_benchmark run \
  --benchmark outputs/benchmarks/oaks_crops_v2 \
  --output outputs/benchmarks/oaks_reliability_coding_pass \
  --case-id geo_05_compaction --case-id struct_06_trench_density \
  --case-id struct_09_soil_bearing_table \
  --per-case-seconds 120 --total-seconds 360 --allow-exposed-regression
```

Review every proposed positive against the source crop, especially full conditions,
then run the complete frozen 20-case benchmark in another fresh directory. Do not
rewrite the frozen expected answers to make predictions pass. Independent source
review, full-project performance and a separately authorized untouched-project blind
evaluation remain necessary. Reserved `test_data` and San Gabriel were not accessed.

## Limits

This implementation does not promise recovery of all six missed facts, calibration
of model scores, handwriting recognition, arbitrary diagrams or reliable extraction
from every document. Confidence thresholds have not been lowered to force acceptance.
Conservative completeness checks may reduce recall until missing context is recovered.
The word scheduling deadline still needs an outer worker timeout for a hung model.
Table annotations split over several uncertain lines deliberately stay unresolved.
Native-first localization can defer unseen raster-only regions; coverage must not be
described as full-page when this path is used. No VLM integration was added.
