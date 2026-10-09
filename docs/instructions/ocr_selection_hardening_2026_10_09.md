# OCR selection hardening — 9 October 2026

Implemented after the [capped Oaks validation](oaks_improved_validation_2026_10_09.md).
Scope: avoid unnecessary whole-page OCR selection; no table-unit, compaction-rule,
targeting-confidence, model, frontend or VLM changes.

## Changed behavior

Previously, uncovered image areas were added across the entire page. Several logos,
seals and signatures could jointly exceed the existing 10% threshold, invalidating
readable native text and invoking expensive whole-page recognition.

`src/ocr/selection.py` now measures both total uncovered area and the largest group
of touching/overlapping raster images. Whole-page OCR uses the **largest group's**
uncovered area, with the existing 10% threshold unchanged. Touching scan tiles merge;
splitting a large raster into adjacent image objects cannot make it a small region.
Text coverage uses individual native line bounds rather than broad paragraph bounds,
so whitespace between a title and footer cannot certify scanned notes as covered.
No-image pages avoid repeated text extraction and grid analysis. Grid checks only
inspect text coverage where raster content occurs and use simple coordinate bounds.

This is geometric triage, **not a classifier proving that an image is decorative**.
Small disconnected rasters are deferred, including possible small scanned notes or
table cells. Their original-page boxes are recorded in the inventory and review
queue with `SMALL_RASTER_REGIONS_DEFERRED`, `RASTER_COVERAGE` and `UNRESOLVED`.
They do not initialize whole-page OCR or its secondary backend. The page remains
`REVIEW_REQUIRED` / `needs_ocr=True`; comparison inventory keeps unresolved coverage
and `absence_verified=False`. Readable native observations retain normal grounding
eligibility rather than being demoted to low-quality `NATIVE_FALLBACK` observations.
Thus `native_text_reliable=True` means the native text is usable, **not** that every
raster region has been read. Small images on previously native-only pages can now
produce additional coverage-review entries. That is an explicit safety tradeoff.

Low/absent native text, corruption, extraction/geometry failures and a large unread
raster region still trigger OCR. Explicit force selectors retain their behavior.
Aggregate-only `NativeTextSignals` callers remain conservative: if component data
is unavailable, the original total-area rule applies.

New inventory fields: `largest_uncovered_image_fraction` and
`unresolved_image_boxes`; the total `uncovered_image_fraction` remains available.
Geometry sampling is still approximate; neither sampling nor a native text layer
certifies exhaustive reading. Large chart/log scan pages can remain expensive and
produce empty recognition. This fix does not guarantee full Oaks completion within
45 minutes, reduced peak model RAM, or improved evidence accuracy.

## Verification

Focused selection/integration tests cover disconnected images, touching scan tiles,
large raster content, rotation, aggregate-only compatibility, small-image review,
invalid measurements, native-only lazy processing and paragraph whitespace. An
integrated fixture confirms native evidence is retained, no OCR backend loads for
small rasters, and comparison coverage remains unresolved.

The full suite runs **269 tests: 265 pass, three failures and one error**. The four
non-passing tests are unchanged from the capped-run baseline: bearing exception text,
the unresolved applicability expectation, exact ASCII/curly-quote deduplication,
and a thin table fixture missing `table_row_span`. None were weakened or repaired
under this selection-only task. These failures remain separate reliability work.

Read-only Oaks selection checks confirm pages **2, 41 and 94** no longer request
whole-page OCR; they retain unresolved image coverage. Large scanned pages 23, 25,
65, 66 and 96 still request OCR. A bounded automatic-selection diagnostic completes
the 111-page geotechnical inventory and requests 12 pages:
`3, 23, 24, 25, 26, 42, 64, 65, 66, 96, 97, 111`, versus 15 in the prior preflight.
That diagnostic uses unsorted native text, not the pipeline's sorted text path.
It was capped at 60 seconds and did not finish the structural inventory; do not
claim new full structural coverage or whole-pipeline runtime from it. An earlier
uncapped, pre-optimization selection diagnostic was interrupted rather than left
running. Neither diagnostic loaded OCR models or produced production evidence.

No full-project OCR rerun was launched. San Gabriel and `test_data` were not read.
Models, dependency versions and benchmarks were not changed. Source PDFs were
read-only. Test fixtures are artificial mechanics checks, not engineering evidence.

## Running and recovery

Normal integrated pipeline commands in the root README automatically use this
policy; no additional flag or model is required. Native-text reliability and page
coverage must be shown separately in any future progress UI. Deferred raster
regions need focused OCR/source review before declaring complete coverage.

Existing checkpoints are bound to OCR code and policy. **Old pre-fix checkpoints
cannot be resumed directly into this changed implementation.** Keep them intact;
run into a fresh output directory. A revised recovery strategy requires its own
explicit implementation and validation, not disabling checkpoint integrity checks.
Next verification should measure bounded real structural OCR, then a separately
budgeted full Oaks run; neither independent accuracy nor real speed-up is established
by these selection mechanics checks.
