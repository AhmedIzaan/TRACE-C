# Phase 3B: Explicit PNG coordinates and validation-failure diagnostics

Date: 2026-10-13. Branch: `refactor/phase-3b-live-gemini`. Starting HEAD: `d7845f75c6a51553b95ac63d953518e9457366dd`. No branch switch, commit or push.

## A. Root cause and uncertainty

The preceding `live_06_structured` request received an adapted response, then failed strict local validation with OUT_OF_CROP. The exact Gemini boxes, text, HTTP status and usage were discarded. **Those original values cannot be reconstructed reliably.** No claim that Gemini used normalized coordinates, reversed axes or PDF coordinates can be substantiated from that retained failure.

Two implementation issues are established:

1. The prompt stated local pixels and supplied the validated raster dimensions, but did not explicitly specify origin, axes, XYXY ordering or strict box inequalities. The schema named `bbox_px` without a coordinate description.
2. The local-validation handler discarded successful provider metadata and lacked failed-observation/bbox context. Thus a rejection could not distinguish ordering, size, boundaries or provider-coordinate convention, and actual status/usage were lost.

Google's image-understanding examples use YXYX boxes normalized to 0–1000. This documents an alternative convention, making confusion plausible; it does not prove that the earlier response followed it. [Official image-understanding guide](https://ai.google.dev/gemini-api/docs/image-understanding).

## B. Existing contract

The authoritative local schema accepts only `bbox_px: [x0,y0,x1,y1]`, finite absolute crop pixels, with:

`0 <= x0 < x1 <= pixel_width` and `0 <= y0 < y1 <= pixel_height`.

Coordinates are transformed through existing RenderMetadata into ROTATED_PAGE_POINTS and checked against original page bounds. A valid location is not proof of correct text. Source, token membership, citation intersection, literal quantity/unit/condition consistency and independent evidence rules remain mandatory. Any invalid observation rejects the entire response. No partial acceptance was introduced.

## C. Updated provider instructions

The new `png-pixel-xyxy-1` contract is a deterministic JSON object in the task prompt. Width/height come dynamically from the validated PNG render, not hardcoded sample dimensions. It states:

- Supplied PNG crop frame, absolute pixels, `bbox_px` field, XYXY order.
- Top-left origin; X right, Y down.
- Exact width/height and strict per-axis inequalities.
- No normalization and no original PDF coordinates.

The prompt additionally requires boxes enclosing visible text/annotations and omission of unsupported locations. It explicitly excludes normalized 0–1/0–1000 values, YXYX order and XYWH sizes. The provider schema adds a matching bbox description. The original local RESPONSE_SCHEMA is unchanged.

Transport binding advances from `generate-content-3b-3` to `generate-content-3b-4`; metadata records the coordinate-contract version. There is no model fallback or default-mode change.

## D. Normalization and validation decision

**Normalized coordinate formats are not adopted in this fix.** A versioned normalized adapter would add another representation without evidence that it would solve the historical failure. Keeping the existing pixel schema preserves compatibility and avoids inventing a convention from values. The official normalized example supports consideration in a future separately reviewed change, not an automatic switch.

Fractional coordinates are literal subpixel locations, never inferred to be normalized. A four-number list inside bounds may remain semantically wrong; a validator cannot discover a hidden alternate convention solely from its numbers. Explicit alternate convention fields fail the strict schema. No X/Y swap, clipping, rescaling, rounding or coordinate repair is performed.

Malformed, nonfinite, reversed, degenerate, negative and out-of-raster boxes remain rejected. Very large Python integers now reach safe bounds rejection without overflowing an implicit float conversion. Valid pixel corners are transformed using the existing immutable crop transform; page bounds and source/citation validation remain unchanged.

## E. Safe diagnostics

The validator's exception now carries bounded coordinate metadata: zero-based observation index, reported numeric box, expected width/height/order/units, contract version, a predefined rejection reason and flags for normalization/page-transform attempts. The local handler preserves this metadata through existing durable checkpoints and independent visual artifacts.

At most eight bbox entries are inspected. Finite numbers up to absolute magnitude 1e12 are retained exactly. Larger numbers, nonfinite values and nonnumeric entries become fixed NUMERIC_LIMIT, NONFINITE or NON_NUMERIC markers; `values_complete` explicitly records whether exact numeric values survived. No arbitrary coordinate string, observation text, prompt, image bytes, key, URL or SDK message is retained in rejection diagnostics.

Live transport retains **actually observed** HTTP status, STOP finish reason, contract version, reported token counts and measured provider-call duration. The local handler preserves these safe fields on a subsequent validation failure and separately measures local validation duration. Unknown HTTP status remains null, including fake clients without a response hook. Whole-operation elapsed time remains separately available in failure diagnostics. Successful provider metadata is validated before local response processing, and validated again at export boundaries.

No complete rejected raw response is persisted by default and no rejected-text review artifact was added. Successful, strictly validated bounded observation JSON remains governed by the existing checkpoint/revalidation contract; full SDK response envelopes are not persisted. For real samples, these diagnostics remain content-free metadata; separate local-output consent is still necessary for any future rejected-text retention.

## F. Exact changes for this task

Created:

- `src/structural/visual/coordinates.py`: versioned contract, finite-number handling, bounded coordinate-failure builder/validator.
- `tests/structural/test_visual_coordinates.py`: 23 offline regressions, with additional cases exercised as subtests.
- `docs/refactor/PHASE_3B_COORDINATE_FIX_REPORT.md`: this report.

Modified:

- `src/structural/visual/gemini.py`: explicit dynamic contract, bbox description, version 4 binding, observed status/finish reason, separate provider-call duration.
- `src/structural/visual/validation.py`: diagnostic exception context and safe huge-integer rejection; unchanged response fields, acceptance bounds and whole-response semantics.
- `src/structural/visual/failure_diagnostics.py`: additive coordinate and local-timing fields; strict safe-field validation; historical diagnostic compatibility.
- `src/structural/visual/run_visual.py`: validated additive provider metadata survives local failure, timing separation, checkpoint/export validation.

Earlier uncommitted debug changes and reports remain preserved. Application changes against HEAD are confined to structural/visual. No OCR, context, structural evidence verifier, geotechnical/comparison, benchmark or reserved-data code changed. No dependency installation or `.env` modification.

## G. Automated verification

Baseline full suite: **605 passed in 154.995 seconds**, measured wall 156.48 seconds, peak RSS 414,736 KiB. Baseline source was held fixed throughout the run.

Initial focused existing HTTP/diagnostic tests: **23 passed in 19.613 seconds**. New coordinate suite: **23 passed in 21.912 seconds**, before adding the huge-integer subcase.

Final focused suites: **134 passed in 105.221 seconds**, wall 106.28 seconds, peak RSS 120,896 KiB. Final complete suite: **628 passed in 188.226 seconds**, wall 189.81 seconds, peak RSS 413,556 KiB. No failures or skips; the 605 existing tests plus 23 new tests pass. Application source remained fixed throughout final verification. Runs overlapped, so timing is descriptive, not an optimization claim.

Commands:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest tests.structural.test_visual_provider tests.structural.test_visual_live tests.structural.test_visual_diagnostics tests.structural.test_visual_http400 tests.structural.test_visual_coordinates -q
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

Coverage includes valid pixel/subpixel/full-raster boxes; explicit alternate conventions; reversed/zero/negative/oversized/wrong-axis boxes; nonfinite JSON; missing/malformed coordinate fields; one invalid observation among valid ones; all four rotations and round trips; dynamic dimensions; fake citations; privacy/redaction; actual installed SDK with MockTransport; observed versus unknown HTTP status; usage/finish/timing preservation; export integrity; historical diagnostic shapes and incompatible coordinate checkpoints. Existing suites additionally cover interruption/resume, no repeated compatible inference, source/model/policy corruption, credential gates, legacy canonical-output snapshots and no evidence promotion. Tests use synthetic PDFs, fake credentials and network-blocked/mocked transports. No live inference occurs in automated tests.

## H. Historical compatibility and preservation

A SHA-256 preservation snapshot covers 123 existing files across synthetic/pilot artifacts and owner files, including `.env`, plan and the untracked Phase 2C report. All 123 hashes were verified unchanged after execution. Earlier live outputs, draft/approved authorization records and consumed admissions were not reset or rewritten.

Old safe diagnostic/provider-metadata shapes remain readable as historical data. Existing code, source, model, configuration, SDK and transport bindings make old-version checkpoint/export reuse **explicitly incompatible** under the changed rules. Old artifacts are not silently relabeled current or reprocessed. The local schema and proposal-only acceptance state remain unchanged.

## I. Limitations

The original coordinate error remains unknown. Stronger instructions do not guarantee model compliance or accurate localization. In-range boxes may still cite the wrong visible content; REVIEW_REQUIRED and independent source review remain essential. No normalized adapter, partial acceptance, OCR replacement or engineering inference was added. Diagnostic content bounds can intentionally replace extreme values with markers. Malformed JSON cannot reliably produce an observation index.

The coordinate fix does not recover real engineering facts, improve reader verification, resolve table topology or establish production accuracy. Text/image-only success and test counts are not evidence of generalized visual accuracy.

## J. Authorized next pilot

Fresh preparation: `outputs/evaluations/phase3b_synthetic_20261011_02/coordinate_preparation_01/`. Pilot: `synthetic-note-coordinate-contract-20261013`. Output: `live_07_coordinate_contract/`. Model: `gemini-3.5-flash-lite`; SDK 2.29.0; transport version 4; png-pixel-xyxy-1.

Same synthetic document SHA-256 `ad6640db45649ae503c58a2a85b7d1ef24dd80da21091938932cd0d4935817fe`, page 1, crop `[4,4,96,52]` ROTATED_PAGE_POINTS. PNG SHA-256 `00ff63834dd46e43c693f0699c3bdf16ae7223ebc18fd39fb7de5a4934284825`; 384 × 201 pixels, 6,042 bytes. No expected answer, OCR text, full PDF or real drawing is provider input.

Limits: one request maximum, one concurrent call, zero retries/fallback, 30-second timeout, 60-second total allowance, 1,024 output tokens, 16,384 response bytes, 512 MiB worker cap. Source/crop validation and network preflight precede admission. The current owner instruction explicitly authorizes executing this one synthetic pilot after offline tests pass without another confirmation. The new consent record will reflect that instruction; earlier budgets remain consumed.

The owner authorized this new single synthetic request in the current task, carrying the previously accepted applicable free-tier terms for the same synthetic crop. A separate approved record was created after passing offline tests and source/network preflight. No automatic next request or real-dataset transmission is permitted.

## K. Single authorized live result

**HTTP 200 was actually observed; finish reason STOP; provider response received.** The normal adapter returned structured JSON, but local validation rejected observation 0 with OUT_OF_CROP / OUTSIDE_PIXEL_LIMITS. Exact retained box:

```json
[296,296,648,424]
```

Expected raster: 384 × 201. x1=648 exceeds 384; y0=296 and y1=424 exceed 201. The values were not changed or guessed to be normalized. No page transform was attempted for the invalid box. Whole-response rejection remained in force. This new result establishes actual noncompliance with requested pixel bounds; it cannot explain the discarded historical boxes or prove which alternative convention the model intended.

Provider-call duration: **1.793215 seconds**. Local validation: **0.000333 seconds**. Tracked operation: **3.902695 seconds**. Wrapper wall: **6.94 seconds**; peak RSS: **107,400 KiB**. Reported usage: **1,496 input, 220 output, 1,716 total tokens**; thinking count unavailable; monetary cost unknown. HTTP/finish/usage, index, exact finite coordinates, rejection and separate timing survived checkpoints/export. Diagnostic improvement is therefore verified against the real provider.

Zero proposals and zero confirmed evidence. No REVIEW_REQUIRED proposal exists because strict validation failed; the result is PROVIDER_ERROR/INCOMPLETE. Rejected text and complete raw response were deliberately not persisted, so transcription/source comparison remains NOT VERIFIED. Independent saved-artifact validation passed. Admission `visual-admission-92be6c6af8048afea86cbaae` remains consumed. One request only, zero retries, no fallback, no real dataset.

Output and exact command: `outputs/evaluations/phase3b_synthetic_20261011_02/live_07_coordinate_contract/LIVE_PILOT_RESULT.md`. Rejected box and metadata: `visual_requests.jsonl`; proposal file is empty. No older artifact was overwritten. The original `.env` remains unchanged; actual key absence from changed/untracked review files was checked without printing it. Nothing staged, committed or pushed.

## L. Final readiness and recommendation

**NO-GO for claiming coordinate compliance is fixed, a fully valid structured proposal is established, or real-dataset cloud evaluation is ready.** The explicit contract is implemented and tested, and useful failure diagnostics now work, but this live model still violated its bounds. No success claim is based on test counts or HTTP 200.

Recommended next work: design and test an explicitly versioned provider-normalized contract with deterministic conversion into the unchanged pixel validator, then seek authorization for a fresh bounded evaluation. Do not infer normalization from this box, retrofit a conversion to this consumed pilot, or automatically resubmit. Alternatively review stronger provider-localization capabilities before choosing another contract. Neither approach is implemented in this task. Source review and independent evidence safeguards remain required even when a future box passes.

Stop here. No additional inference, Oaks processing, Phase 4, push or merge.
