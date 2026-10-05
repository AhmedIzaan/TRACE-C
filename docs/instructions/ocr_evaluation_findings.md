# Module 10 evaluation findings — 5 October 2026

Evaluation tooling is implemented, but the module's full completion/calibration
gates have **not** passed. Do not describe this engine as production-validated.
No subsequent VLM/spatial or compliance milestone was implemented.

## Real runs and frozen protocol

Local, Git-ignored artifacts:

- `outputs/module10/development_final/`: San Gabriel development.
- `outputs/module10/holdout_final/`: Oaks holdout, using the completed development
  freeze before any holdout inference.
- `outputs/module10/development/`: an interrupted early attempt; no completed
  report/freeze. Its partial outputs were preserved, not counted as a final run.

Settings: eight annotations per control page, deterministic annotation-ID ordering,
300 DPI, four-point crop padding, four-million-pixel crop limit, default pinned
PaddleOCR/docTR models and existing comparison policy. Settings, source references,
OCR/evaluation code hashes, backend versions and model-weight hashes were frozen.
Development and holdout model provenance matches exactly. No model/threshold tuning
used holdout results. No cloud OCR or Tesseract installation was performed.

The 14-page benchmark has four automatic native-text controls and ten unscored
OCR-only challenges. This run deliberately OCRs **reference-localized native-control
crops**, not entire pages or the unknown challenges. The core native-text bypass
was not counted as OCR success. These controls are genuine source content, not
synthetic text or fabricated engineering examples.

## Measurements

Rates below are conditional on scored crops, not full-document accuracy. A
successful empty reading is scored as missing text; failed/unavailable/budget-limited
attempts are counted separately. Numeric support includes page numbers, dates and
labels as well as any quantities; it is not a verified engineering-evidence corpus.

| Project/phase | Reader | Scored / selected controls | Number-sequence exact match | CER | WER | Localized detection recall |
| --- | --- | --- | --- | --- | --- | --- |
| San Gabriel development | PaddleOCR | 11 / 12 | 7 / 8 | 78.67% | 25.82% | 9 / 11 |
| San Gabriel development | docTR | 11 / 12 | 4 / 8 | 79.09% | 19.67% | 4 / 11 |
| Oaks holdout | PaddleOCR | 15 / 15 | 7 / 12 | 72.20% | 24.39% | 14 / 15 |
| Oaks holdout | docTR | 14 / 15 | 6 / 12 | 72.36% | 22.94% | 13 / 14 |

Both readers matched the sole unit-bearing development control. On Oaks, PaddleOCR
matched both unit-bearing scored controls; docTR matched one of two. There is not
enough unit/symbol/qualifier support to justify an engineering-safety claim. CER is
particularly inflated by TOC dot leaders, which are present in the native reference
but often omitted by OCR. Padded crops can include neighboring text, creating
insertions against the target native block. These are crop-target mismatches, not
measured full-page transcription error or extraction precision.

Development took approximately 286 seconds; holdout took 380 seconds on this local
CPU environment. Development's peak process RSS was approximately 3.71 GB decimal.
RSS is a cumulative process high-water mark and includes both models, rendering,
and other allocations; it is not per-backend incremental memory. Per-attempt timing
includes cold initialization on the first attempt. Report grouping uses document
role (`page_type` in the JSON), not independently annotated page-layout categories.

## Documented failure cases

1. **High-confidence target mismatch.** San Gabriel structural page 3, reference
   `native-00a216d89ffa59da99a9`, contains target `R`; PaddleOCR returns `ARC` at
   confidence about 0.99997. Another target `A` returns `AR` at about 0.98876.
   Cropping context/adjacent glyphs matter: high confidence is not proof that the
   output is the intended source block. docTR returned no text on several tiny
   labels, and those empty readings were counted as errors.
2. **Large crop/runtime budget.** San Gabriel structural control
   `native-03d7d2f59fc5494a0a3c` exceeds the frozen four-million-pixel crop limit.
   The early attempt spent excessive time on this note block. The final run records
   `CROP_BUDGET_EXCEEDED`, without resizing it or pretending it was read. This is an
   explicit bounded-evaluation omission, not evidence of correct OCR.
3. **Confident numeric-sequence mismatch.** Oaks geotechnical controls
   `native-9408a9c26fe766b8ec78` and `native-9ce01bec1df4a1ce6b0b` have PaddleOCR
   target-sequence mismatches at about 0.9703 and 0.9930. TOC numbering/letter
   substitutions and omissions remain unsafe to treat as accepted critical values.
   These are standalone-reader diagnostics, not claims that Module 7 accepted them.
4. **docTR runtime failure.** Oaks structural page 17 control
   `native-18fdc686e0ea1eb81a74` (`SITE LOCATION`) raised a NumPy/PyTorch
   negative-stride error. The failed attempt is retained, and other controls still
   complete. It is not silently counted as exact text or reliable evidence. A
   generic runtime regression fix remains to be validated separately; no backend
   behavior was changed after inspecting holdout results.
5. **Unavailable backend.** Tesseract is not installed locally. Development records
   eleven unavailable attempts plus one budget omission; holdout records fifteen
   unavailable attempts. Its CER/WER/accuracy are `null`, not zero errors or 100%.
6. **Unscored OCR challenges.** The two San Gabriel and eight Oaks OCR-only challenge
   pages still lack source-verified transcriptions. They have no fabricated scores.
7. **Missing independent evidence truth.** No exhaustively reviewed engineering
   reference corpus exists. Evidence precision/recall remain `null`; the new
   evaluator can measure them once genuine QA references are available. Module 9
   predictions and OCR-engine agreement are not independent truth.

## Calibration decision

The development-only confidence grid is 0.90, 0.95, 0.98 and 1.00. PaddleOCR's
0.90 grid row accepts six critical-sequence controls with one error. At 0.95/0.98,
four controls have no critical-sequence errors, but four successes are far below
the required 299 accepted observations. docTR has no accepted critical controls at
these grid thresholds. All selected thresholds therefore remain `null` with
`INSUFFICIENT_SAFE_SUPPORT`. No production policy changed.

299 zero-error independent successes would give a one-sided 95% binomial lower
bound above 99%, but these correlated crops are not independent evidence of that
guarantee. Never tune thresholds on Oaks or lower the original safety gates to
make these results pass. Oaks is now an exposed evaluation dataset; future changes
need a new untouched project for a fresh blind generalization test.

## What is still required to complete Module 10

- Genuine source-verified transcription/location references for OCR-only challenge
  pages and a full-page detection evaluation, rather than prelocalized crops.
- Independent, exhaustively reviewed evidence QA scopes to measure evidence
  precision/recall and actual critical quantities/units/qualifiers.
- Enough development support for defensible confidence/abstention calibration.
- Generic runtime regression validation for the docTR failure and a real installed
  Tesseract comparison if that backend remains required.
- A new untouched project for final blind testing after improvements; Oaks results
  may be used as regression history but no longer as a fresh unseen test.

These are development evaluation assets, not a new production input layer or a
requirement that government users label their reports. Verified source documents
alone do not provide automatically known answers for OCR/evidence accuracy.
