# Structural reliability: five-fix coding pass (8 October 2026)

Status: IMPLEMENTED, NOT TESTED. The user explicitly requested code changes only.
No tests, compilation/import checks, validators, OCR, benchmarks, or project runs
were performed for this pass. Earlier validation reports describe earlier code.
San Gabriel/Oaks PDFs and historical outputs were not changed; `test_data` remains
reserved for a later authorized blind evaluation. No VLM implementation is included.

## 1. Mixed raster/native page selection

`src/ocr/selection.py` samples image geometry against readable native text blocks.
Uncovered raster area above 10% forces OCR even when the title contains enough
embedded text. `src/ocr/integration.py` records the fraction/reason and conservatively
requests OCR if image-coverage inspection fails. This is a conservative heuristic,
not proof that every small raster or vector-text region is readable or covered.

## 2. Overlapping tile seams

`src/ocr/stitching.py` groups physically overlapping detections from different tiles
on the same line. It re-reads the original-pixel union crop, bounded to four million
pixels and 4,000 pixels wide. It requires a single successful line covering the
original horizontal extent. It does not concatenate guessed fragments/digits.
Unresolved originals retain `UNRESOLVED_TILE_SEAM` and source-token IDs and cannot
be accepted evidence. Repaired readings still need independent secondary approval.
`src/ocr/tiling.py` deduplicates only normalized exact text; conflicting numeric
readings cannot be discarded solely because their confidence is lower. Raw tile
results, crop images and repaired-token source IDs retain the audit trail.

## 3. Bounded region grouping and table localization

`src/ocr/regions.py` replaces transitive paragraph clustering with anchor alignment,
short vertical gaps and maximum combined bounds of 720 by 180 PDF points. Individual
oversized readings still face crop guards rather than silent downscaling. Mere prose
mentions of tables/schedules do not classify a whole notes column as a table.
`src/ocr/table_localization.py` optionally uses installed OpenCV for ruled grids
with multiple intersecting rows and columns, tagged as `TRACE_C_RULED_GRID`, not
model-derived layout. It does not recover borderless tables or interpret linework.
Optional PP-Structure table crops also honor the configured pixel budget before
cropping/inference. Secondary processing retains its existing allocation guard.
Candidate retrieval groups explicit OCR lines/cells, not entire multi-line regions;
sharing a paragraph region cannot authorize borrowing another line's value or unit.

## 4. Explicit structured-cell evidence and applicability

`src/evidence/tables.py` supports concrete-strength and compaction numeric cells
only with explicit unambiguous semantic headers/units, row labels and independently
checked source readings. Dashes, ranges, ambiguous headers and spanning cells are
not converted into invented values. Header/row/value citations are all retained;
the validator reconstructs table claims from authoritative input cells.
`src/evidence/context.py` preserves cited foundation/condition wording, source-passage
section labels and safe same-page header date observations. It does not select a
governing date, carry context across unrelated paragraphs, or decide applicability.
Table context retains row observations (including neighboring age/context cells).
All unresolved applicability remains `comparison_ready: false`, even when a literal
number is FOUND. This intentionally makes extraction distinct from engineering
comparison readiness. Existing ambiguous multiple-value clauses remain unresolved.
Actual structured-cell extraction requires optional `--ocr-tables`; missing models
or unresolved structure do not make ordinary OCR words accepted table evidence.

## 5. Geotechnical-first structural targeting

`src/ocr/targeting.py` runs a provisional geotechnical evidence/topic prepass before
structural processing. Native grounded values and uncertain OCR mentions drive
topic retrieval; provisional geotechnical OCR numbers are not final evidence.
Each OCR-required large structural sheet gets a separate 48-DPI whole-page locator
search. Locator tokens are search observations only, never Module 9 evidence.
Keyword/context hits select ordinary 300/400-DPI tiles, with padding for units,
headers and conditions. Search failure, no hits or unavailable topics falls back
to full-sheet OCR. Matching is by concept/synonym, never numeric agreement: differing
structural values must remain discoverable. Geotechnical OCR gets its independent
secondary checks during the final integrated stage, not before this prepass.

Guided targeting is the integrated default. `--ocr-full-structural` disables it;
explicit `--ocr-page ROLE:N` selectors also disable guided tile selection. Neither
option overrides page/source/holdout/render guards. Unselected tiles are explicitly
deferred, and the page stays PARTIAL (or FAILED if selected inference fails).
Search artifacts are saved under `ocr_stages/targeting/`. Page inventory carries
search coverage; comparison inventory carries unresolved coverage and never certifies
absence. Structural checkpoint keys include the retrieval-plan hash, in addition
to existing source/code/runtime/settings/model bindings.

## Verification still required (not run)

When the user authorizes testing: update/run regression checks for the deliberately
changed exact-deduplication and applicability contracts, mixed raster/native pages,
seam conflicts/failures, multi-column bounds, table cells/header ambiguity, locator
failure/no-hit fallback, coverage propagation and checkpoint reuse/invalidation.
Then run bounded source-checked structural tests, followed by guided and full-coverage
San Gabriel/Oaks runs. Measure runtime, memory, recall and precision with independent
source-checked references. Use the reserved new project only after those validations.
No speed-up, accuracy improvement or robust-all-projects claim is established yet.
