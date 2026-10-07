# Post-hardening system validation — 8 October 2026

Status: **CAMPAIGN COMPLETED WITH BOUNDED COVERAGE; full accuracy/release readiness NOT MET**.

This is validation, not authorization for new OCR features, VLM development or
compliance decisions. Original PDFs, model settings, confidence thresholds and
versioned benchmark references are preserved. The user has prepared `test_data`;
do not inspect, ingest or tune against it until validation on San Gabriel and Oaks
is complete and its blind test is explicitly authorized.

## Reproducible starting point

- Engine commit: `8647a28` (docTR array-layout hardening).
- Worktree initially contains only the user-owned untracked
  `TRACE-C_VLM_Integration_Context.md`; it is not included in this work.
- Artifacts/logs: `outputs/system_testing/validation_2026_10_08/` (Git-ignored).
- `baseline.json` records Python/package versions, cached model/configuration
  hashes, the four original PDF hashes, benchmark hashes and page selection.
- Python 3.12.3; pinned PaddleOCR/docTR CPU stack; Tesseract is unavailable.
- Sources match the four benchmark hashes. No dependencies/models are installed.

## Checks completed before new inference

| Check | Result | Scope |
| --- | --- | --- |
| Full controlled suite | PASS: 259 tests, 9.655 seconds | Mechanics, not real-document accuracy |
| Strict benchmark validation | PASS; no errors/warnings | 14 pages, 331 native annotations, ten unscored challenges |
| San Gabriel folder fallback | PASS: ambiguous pair rejected | Four geo / three structural candidates; no automatic version choice |
| Oaks folder fallback | PASS: ambiguous pair rejected | One geo / two structural candidates; one duplicate suppressed |
| Fresh Module 9 extraction from saved San artifacts | PASS: 649 records; 85 FOUND / 564 ABSTAIN | Historical Module 8 observations, not new OCR |
| Fresh Module 9 extraction from saved Oaks artifacts | PASS: 677 records; 154 FOUND / 523 ABSTAIN | Historical bounded/budget-guard observations, not new OCR |
| Repeat extraction | PASS: identical normalized JSONL on both projects | Same source observations; not OCR repeatability |
| Citation attack checks | PASS: five altered citation fields rejected per project | In-memory test-only mutations, never exported as evidence |

The evidence validator reports `accuracy_measured: false`. FOUND is not engineering
verification. The independent evidence reference file is still absent.

## Direct source spot-audit

Source-only diagnostic page images are saved in `source_views/`. The agent visually
checked San Gabriel PDF page 19 and Oaks pages 14/53 against the original PDF.
These checks are not independently reviewed, exhaustive QA references.

- San page 19 explicitly specifies 1,500 psf and continuous-foundation embedment
  and minimum width of 12 inches. The split bearing observation retains its
  March 31, 2022 header and marks missing type/loading context unresolved; it does
  not borrow the other paragraph's applicability automatically.
- Oaks page 14 explicitly specifies 4,000 psf, October 11, 2016, continuous/perimeter
  footings 12 inches deep/wide, and pad footings 24 inches square/12 inches deep.
- Oaks page 53 separately specifies 3,000 psf, September 11, 2019, and pad footings
  12 inches square/12 inches deep. Both statements retain their literal adjustment
  clauses. No latest-date/governing-value choice or pressure adjustment is applied.
- Structural source crops confirm San PDF page 14's 4,500 psi concrete strength
  is distinct from the adjacent 60,000 psi rebar yield statement, and Oaks page 6
  contains the literal `#4 BAR` callout. These are spot-audits selected from existing
  observations, not unbiased precision/recall samples or spatial association checks.

## Bounded inference and recovery campaign

Selection recorded before inference: San geotechnical PDF page 2 and Oaks
geotechnical PDF page 3. These cover scanned prose and a difficult contents page;
they do not validate full structural sheets, engineering quantities or tables.
Other reliable pages use native text; unselected OCR-required pages stay in review.
Settings are the normal 300 DPI, Paddle primary and docTR secondary defaults;
tables remain disabled because their local model stack is unavailable.

The first San attempt (`san_interrupted/`) was terminated with tool exit 143 while
reading its first OCR page, before the monitor could send the intended SIGINT.
It retained one completed native-page checkpoint and no completed OCR page/secondary
region. There is no final summary or evidence output. The termination cause is
not established; do not call this an OCR exception, intentional restart success,
completed run or measured accuracy. Its log and partial artifacts are preserved.

A bounded retry uses the same settings/cache and resumes into
`san_interrupted_retry/`, through an approved longer-running execution path.
The diagnostic monitor sends SIGINT after a successful real secondary-region
checkpoint, or after 20 minutes if it cannot reach that point. A further fresh
restart must finish and demonstrate unchanged reused results before real inference
recovery can be marked PASS.

The retry reached the intended interruption after 293.121 seconds (exit -2 from
SIGINT): all 165 page checkpoints were reusable, including the completed real
Paddle OCR page. Of 13 derived regions, one successful real docTR attempt was saved
with `REVIEW_REQUIRED`, one skipped region was saved, and the next attempt was
saved as nonreusable with `INTERRUPTED:KeyboardInterrupt`. Agreement requiring
review remains reviewable; successful inference is not rerun to obtain a preferred
reading. The original output still has no final summary. `san_resumed/` is now
complete using these checkpoints and unchanged settings.

The fresh restart completed in 78.034 seconds, exit 0, peak process RSS
1,504,792,576 bytes. `real_restart_checks.json` verifies all 165 reused page payloads
and both reusable secondary payloads are unchanged. No Paddle initialization/page
inference or already-successful region inference repeats; the interrupted region
is explicitly retried. The 13 region records include eight successful docTR
attempts that all request review, and five skipped regions. There are two
`KEEP_PRIMARY` and 30 `REVIEW` reading groups; no numerical confidence override.

The completed bounded run accounts for 165 pages: 161 SUCCEEDED / four
REVIEW_REQUIRED, zero FAILED, one OCR-applied page and 14,833 observed hypotheses.
The review count is 36. Its normalized evidence passes validation: 643 records,
85 FOUND / 558 ABSTAIN. These counts differ from the historical forced-page-3
run because the selected OCR page is different; they are not an accuracy trend.
Unselected OCR-required pages and native-edge warnings remain visible. Completion
and real checkpoint reuse **PASS within this bounded scope**, not full-project OCR.

Oaks completed the preselected page-3 check in `oaks_bounded/`, with explicit
holdout authorization, defaults unchanged, and a 20-minute safety limit. Exit 0,
296.063 seconds, peak process RSS 7,238,533,120 bytes (approximately 6.74 GiB).
Original Oaks results are not overwritten and this rerun is not used for tuning.

Its completed bounded output accounts for 155 pages: 145 SUCCEEDED / ten
REVIEW_REQUIRED, zero FAILED, one OCR-applied page, 4,896 observed hypotheses,
and 82 review records. Four docTR region attempts succeed but require review;
three regions are skipped. There are 20 `KEEP_PRIMARY` and 72 `REVIEW` reading
groups. The new normalized output passes validation: 682 records, 154 FOUND /
528 ABSTAIN. This is not complete reading of the eight OCR-only drawing sheets.

The fresh `oaks_resumed/` run completes with all 155 page results and seven region
payloads reused unchanged, no backend initialization or inference messages, and
byte-identical normalized evidence/review JSONL. `oaks_reuse_checks.json` records
this complete-run reuse check; it is separate from San's interrupted-inference test.

After the bounded pair checks, the existing Module 10 CLI repeats its
default eight-controls-per-page diagnostic: DEVELOPMENT into
`development_controls/`, then HOLDOUT into `oaks_controls/` using the new completed
development freeze. Each phase has a 20-minute cap. Settings/references are not
changed, and no historical freeze is reused. This measures reference-localized
native-control crops only, not full-page/OCR-only engineering evidence accuracy.

DEVELOPMENT completed in 288.074 seconds (exit 0), producing the new completed
freeze. Both installed readers score 11 controls; one crop exceeds the unchanged
four-million-pixel limit. Paddle exact whole-crop text is 5/11 and number sequences
7/8; docTR exact text is 1/11 and number sequences 4/8. All seven scored structural
docTR controls return no text; those empty readings are scored as errors rather
than removed. The Paddle number miss is in the contents-page crop, where page
numbers are dropped, not an independently evaluated foundation quantity.
Character/word errors are diagnostic and contents dot leaders affect CER heavily.
Calibration remains `INSUFFICIENT_SAFE_SUPPORT`, no threshold selected or changed.
HOLDOUT completed under the new freeze in 383.073 seconds (exit 0), scoring 15
controls per installed reader. The former docTR crash crop is now scored rather
than failed, but its reference `SITE LOCATION` is read as
`SITE LC - - OCATION I - - -`, confidence 0.302; exact text is false. The historical
report's failed case is not deleted or retrospectively marked correct.

| Project / reader | Scored crops | Exact whole-crop text | Exact number sequence | Exact units | Exact qualifiers |
| --- | ---: | ---: | ---: | ---: | ---: |
| San / Paddle | 11 | 5/11 | 7/8 | 1/1 | Not measured: 0 eligible |
| San / docTR | 11 | 1/11 | 4/8 | 1/1 | Not measured: 0 eligible |
| Oaks / Paddle | 15 | 7/15 | 7/12 | 2/2 | 4/5 |
| Oaks / docTR | 15 | 3/15 | 6/12 | 1/2 | 4/5 |

Paddle CER/WER: San 0.786698/0.258197, Oaks 0.722039/0.243902.
docTR CER/WER: San 0.790874/0.196721, Oaks 0.724083/0.246120.
These are weighted localized-crop diagnostics, not entire-report error rates.
Numbers include contents-page numbering and labels; the table must not be presented
as engineering-evidence precision, recall or acceptance accuracy. The changed Oaks
docTR denominator includes the formerly failed crop, so do not claim a reading
improvement from incomparable historical denominators.

No installed-reader runtime failures occur in the completed diagnostic phases.
San has one guarded crop omission per reader; Tesseract has eleven unavailable
attempts plus that omission. Oaks has fifteen unavailable Tesseract attempts.
Optional real table extraction is not attempted. Both evaluation reports retain
`release_ready: false` and `completion_gate: NOT_MET`. The development freeze
binds actual code/reference/settings/backend/model hashes; thresholds remain unchanged.

## Gate decisions and next actions

| Gate | Decision |
| --- | --- |
| Controlled mechanics and benchmark/source integrity | PASS |
| Citation attacks, deterministic evidence and review integrity | PASS within the tested scopes |
| Real interrupted inference recovery | PASS on bounded San run |
| Completed-run inference reuse | PASS on bounded Oaks run |
| Full automatic processing of both report pairs | NOT RUN in this campaign; runtime budget not confirmed |
| Exact critical engineering holdout evidence | NOT ESTABLISHED; localized reading diagnostics show errors |
| 99% evidence precision / 98% critical recall | NOT MEASURED; independent scoped references absent |
| Calibrated acceptance confidence | NOT MET; insufficient safe support |
| Real table/Tesseract validation | NOT MEASURED; local optional runtime/models unavailable |
| Fresh blind testing | NOT STARTED intentionally |

The hardening has demonstrated safer provenance and real restart behavior. It has
not made the OCR perfectly reliable. In particular, empty/incorrect structural
readings and missing numeric/qualifier sequences need continued investigation.
Do not replace a conflicting reading using confidence alone or lower thresholds
to make these diagnostics pass. No code/model/threshold fix is implemented here.

Next: agree a practical CPU/runtime budget, then run both explicit pairs with the
same defaults into fresh `san_full/` and `oaks_full/` destinations, omitting
`--ocr-page` and retaining Oaks' explicit `--ocr-allow-holdout`. Record actual full
completion or unfinished page/tile/region coverage. Bounded checkpoints cannot be
reused after changing the page-selection policy. Use full-run checkpoints for a
restart with exactly matching settings. Separately prepare source-derived reading
and exhaustive supported-evidence scopes, independently check them against the
original source, and score accuracy; never derive truth from predictions.

The user-prepared `test_data` stays untouched until the two-project work is completed
and its blind test is authorized. VLM, frontend and compliance work remain out of
scope. Final preservation/freeze checks pass; the final controlled suite again
passes 259 tests in 9.558 seconds. No long-running inference jobs remain after
these completed checks. Only documentation is changed; the tested engine remains
commit `8647a28`.

Observed peak resident memory during the retry was at least 7,146,736 KiB
(approximately 6.82 GiB). This is a sampled process high-water observation, not a
certified final peak. It explains why large runs are serialized on this machine.

## Remaining gates

- San bounded OCR and real inference restart: PASS within the stated scope.
- Oaks bounded OCR and complete-run reuse: PASS within the stated scope.
- Full-project automatic OCR on both pairs: pending; runtime budget requested but
  not yet confirmed, so expensive automatic runs were not launched.
- Independently source-checked evidence precision/recall: NOT MEASURED.
- OCR-only transcription/detection accuracy: NOT MEASURED; references absent.
- Real table/Tesseract validation and adequate confidence calibration: pending.
- Fresh blind validation: NOT STARTED; `test_data` stays untouched.

Keep the original 100% accepted critical value/unit/qualifier, 99% precision and
98% critical recall targets. Missing coverage is not a passed gate. An unfinished
page can repeat its tile inference; optional table inference is not checkpointed.
