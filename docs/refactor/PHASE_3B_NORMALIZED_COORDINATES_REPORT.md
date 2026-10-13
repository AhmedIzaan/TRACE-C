# Phase 3B — Explicit Gemini normalized coordinate compatibility

Date: 2026-10-13. Branch: `refactor/phase-3b-live-gemini`. Starting and current HEAD: `d7845f75c6a51553b95ac63d953518e9457366dd`. This is bounded Phase 3B debugging, not a new extraction phase.

## Contract design and findings

The previous authorized pixel-contract request returned HTTP 200 but observation 0 reported `[296,296,648,424]` for a 384 × 201 PNG. Those values violate the explicitly requested absolute pixel XYXY contract. They do **not** prove the model intended normalized coordinates, YXYX ordering or any other convention. All historical admissions, checkpoints and reports remain immutable. The earlier `live_06_structured` coordinates were discarded and cannot be reconstructed reliably; the subsequently retained `live_07_coordinate_contract` values are a separate observation.

Google's current [official image-understanding documentation](https://ai.google.dev/gemini-api/docs/image-understanding#object-detection) describes normalized bounding boxes in YXYX order on a 0–1000 scale. This motivates a new explicit protocol, not a heuristic interpretation of past responses. The documentation's latest examples use a different API/model; this change retains the installed supported `google-genai==2.29.0` `models.generate_content` transport and the owner-selected `gemini-3.5-flash-lite`. No automatic model switching or metadata API call occurred.

The provider contract is **`gemini-normalized-yxyx-1000-v1`**. Its response has exactly `coordinate_contract` and `observations`. Each observation replaces the provider-facing `bbox_px` field with **`bbox_yxyx_1000`**, ordered `[ymin,xmin,ymax,xmax]`. Other observation fields retain their existing semantics. The root version must match exactly. The PNG's authoritative width and height are supplied dynamically in a machine-readable task contract. The origin is top-left, Y increases downward and X increases rightward. Coordinates refer only to the supplied crop; outside content is unknown. Pixel, PDF, XYWH and ambiguous conventions are rejected rather than inferred.

The existing **`png-pixel-xyxy-1`** path remains the default for older callers. Normalized behavior requires an explicit source/crop authorization with `coordinate_contract_version` set to the new version. LIVE request manifests and request IDs bind this choice. DISABLED/MOCK behavior and canonical local schemas remain unchanged.

## Conversion and validation

For a validated PNG of width W and height H:

```text
x0 = xmin / 1000 * W
y0 = ymin / 1000 * H
x1 = xmax / 1000 * W
y1 = ymax / 1000 * H
bbox_px = [x0,y0,x1,y1]
```

The converter first requires four finite numbers, rejects booleans and strings, and requires `0 <= ymin < ymax <= 1000` and `0 <= xmin < xmax <= 1000`. It uses floating point without rounding, axis guessing, clamping, clipping or repairing boxes. Subpixel locations survive. The resulting canonical JSON is passed through the **unchanged strict `validate_response`** for pixel limits, original-page `ROTATED_PAGE_POINTS` transformations, source citations, explicit quantities/units/conditions and all existing schema constraints. Entire responses fail if any observation fails; partial acceptance was not introduced. All accepted proposals remain **REVIEW_REQUIRED**, `engineering_verified=false`, `comparison_ready=false` and `VISUAL_PROPOSAL_ONLY`.

As a pure offline arithmetic illustration, treating `[296,296,648,424]` as explicitly declared normalized YXYX would yield approximately `[113.664,59.496,162.816,130.248]` pixels. This is **not** a reinterpretation or validation of the old response and is not used for evidence or modifying its artifacts.

Provider-side JSON decoding uses a small shape/type schema, including a version enum. Array length, finite/order/range limits, extra-field rejection and the full engineering/provenance contract are enforced locally. Provider acceptance of JSON does not establish correct transcription or spatial localization.

## Changes in this iteration

| File | Change |
|---|---|
| `src/structural/visual/normalized_coordinates.py` | New versioned contract, deterministic adapter and bounded coordinate-record validation. |
| `src/structural/visual/review_overlay.py` | New offline, source-revalidated SVG review overlay; never evidence. |
| `src/structural/visual/gemini.py` | Explicit provider schema/prompt selection, coherent normalized system instructions, selected-version authorization guard and transport version `generate-content-3b-5`. |
| `src/structural/visual/authorization.py` | Source/crop consent binds an explicit supported coordinate version; old absent-version records default to pixels. |
| `src/structural/visual/requests.py` | LIVE manifest and deterministic request ID bind the provider coordinate version. |
| `src/structural/visual/run_visual.py` | Adapt normalized responses before canonical validation; preserve success/failure coordinate metadata and revalidate cached conversions. |
| `src/structural/visual/run_sample.py` | Authorization-template `--coordinate-contract` option and explicit offline `overlay` subcommand. |
| `tests/structural/test_visual_normalized.py` | 30 new blocked-network regression tests. |
| `tests/structural/test_visual_coordinates.py` | Transport migration expectation advances from version 4 to version 5; prior pixel rejection expectations are preserved. |
| `docs/refactor/PHASE_3B_NORMALIZED_COORDINATES_REPORT.md` | This report. |
| `docs/refactor/PHASE_3B_REPORT.md` | Additive follow-up linking the new result; historical findings preserved. |

The checkout already contained authorized uncommitted Phase 3B diagnostic work and owner reports. It was preserved. This iteration does not change canonical OCR, confidence, independent-reader agreement, structural engineering verification, geotechnical comparison, frozen references, dependencies or `.env`. No branch switch, commit, push or merge occurred.

## Diagnostic provenance and persistence

`visual_requests.jsonl` contains content-free provider metadata: selected contract, actually observed HTTP status where available, finish reason, reported token usage, provider duration and coordinate records. Each bounded coordinate record retains observation index, original normalized numbers (or predefined nonnumeric/nonfinite markers), actual raster dimensions, converted pixel XYXY when valid, conversion status and a local rejection classification. Arbitrary model text, exception messages, prompts, image bytes, keys and URLs are not put in these ordinary diagnostics. Accepted proposal text is stored in the separate proposal artifact; invalid whole responses remain rejected. Successful bounded provider JSON is retained in existing durable result checkpoints for strict replay; rejected raw responses are not persisted.

Authorization, provider transport/SDK/model, coordinate version, local rules, source, crop hash/geometry and observations bind checkpoints. Compatible completed outputs reconstruct the same proposals without another inference. Changing the contract rejects reuse; cached conversions are recomputed and compared. Prior diagnostic structures remain readable, but old exported bundles/checkpoints bound to older code are explicitly incompatible with current rule hashes. They are preserved for historical inspection rather than silently migrated or reinterpreted. Consumed admissions are never reset.

## Spatial review method

The optional `overlay` command independently reloads and rerenders the registered PDF clip, checks its hash and validates the saved proposal artifacts. It writes a fresh SVG embedding that same PNG and draws **converted canonical boxes**, indexed numerically without injecting model text into SVG markup. Original images/PDFs remain untouched. The file is permission mode 0600, kept under ignored local evaluation outputs and labelled human review only. An existing destination is rejected.

Review must compare the transcribed wording with the visible crop and determine whether each box encloses its intended words without connecting unrelated content. PDF native word geometry provides an independent source comparison, but font line rectangles include whitespace beyond visible glyphs. A range-valid box can still be spatially wrong. Actual raster inspection is therefore required. Four-rotation synthetic tests verify crop-local pixels to original rotated-page points and inverse transforms.

## Offline verification

Baseline command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -v -o /tmp/trace_c_norm_baseline.time projenv/bin/python -m unittest discover -s tests -q > /tmp/trace_c_norm_baseline.log 2>&1
```

Baseline **628 tests passed**, 175.651 seconds unittest time, 177.13 seconds wrapper wall and 413,116 KiB peak RSS. The initial new-test run exposed a malformed mixed-field test fixture: its helper removed the pixel field before validation. The fixture was corrected to actually submit both coordinate fields; the safety expectation remained rejection. No implementation check was relaxed.

The first provider run passed **161 tests** in 111.999 seconds. The final new-coordinate run passed **30 tests** in 21.547 seconds. It adds three overlay/request-identity tests after the initial provider run. Mocked HTTP transport uses the actual installed SDK, inspects exact endpoint/schema/image bytes and verifies one PNG, bounded timeout and one attempt (zero retries). Socket connections are blocked. Tests cover sizes/aspect ratios, 384 × 201 conversion, fractional values, four rotations and inverse transforms, negative/excessive/reversed/degenerate/nonfinite inputs, explicit version/field/order rules, fabricated citations, missing visible units/conditions, malformed JSON and duplicate keys, whole-response rejection, safe diagnostics, metadata tampering, source/crop integrity, consent mismatch before client initialization, deterministic checkpoint replay, changed-contract rejection and local overlay preservation.

Final full-suite and live results are recorded below after execution.

Final complete command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -v -o /tmp/trace_c_norm_full.time projenv/bin/python -m unittest discover -s tests -q > /tmp/trace_c_norm_full.log 2>&1
```

**658 tests passed**, including all 30 new tests and all 628 prior tests. Unittest time 195.575 seconds; wrapper wall 197.03 seconds; peak RSS 413,748 KiB. The separate 30-test run ran concurrently for part of this suite, so these are measured local resource values, not an isolated performance benchmark. No automated test made a live Gemini request. No tests were skipped in these runs. Compatibility tests and the unchanged strict local validator preserve canonical evidence/abstention behavior.

## Single authorized live evaluation

The owner explicitly authorized carrying out this one new synthetic normalized-contract test in the current instruction. That scope covers the same synthetic PNG, one inference, no retries, no real engineering data and previously accepted applicable free-tier terms for that same synthetic content. A fresh source-specific authorization was created; old approvals and consumed admissions were not reused. DNS/TCP/TLS connectivity passed before the new admission. No metadata API check was performed.

- Model: `gemini-3.5-flash-lite`; SDK 2.29.0; `v1beta/models/gemini-3.5-flash-lite:generateContent`; transport `generate-content-3b-5`.
- Fresh pilot: `synthetic-note-normalized-20261013`; admission `visual-admission-87f435b45b88146df4c39d31`, consumed and retained.
- Source: synthetic `synthetic_note.pdf`, document `ad6640db45649ae5`, SHA-256 `ad6640db45649ae503c58a2a85b7d1ef24dd80da21091938932cd0d4935817fe`; page 1, 200 × 120 points, rotation 0.
- Crop: `[4,4,96,52]` ROTATED_PAGE_POINTS, selection `visual-selection-c9c2fc95423a5ecbc568fc60`, raster 384 × 201 = 77,184 pixels, 6,042 bytes.
- PNG SHA-256: `00ff63834dd46e43c693f0699c3bdf16ae7223ebc18fd39fb7de5a4934284825`.
- Transmission: one bounded synthetic PNG plus task/system/schema/coordinate instructions. No source PDF, human reference/expected answer, existing OCR text or real drawing was transmitted.
- Limits: one request per run/document/page/region/minute; concurrency 1; zero retries; 30-second request timeout; 60-second total budget; image limits 1,000,000 pixels / 2,000,000 bytes; input text-byte proxy 4,096; output 1,024 tokens; response 16,384 bytes; 32 observations; worker memory 512 MiB. No paid fallback or automatic next request.
- **HTTP 200 actually observed**, provider response received, finish reason STOP. Normal adapter JSON parsing, explicit normalized version, conversion and strict local validation all passed.
- Two **REVIEW_REQUIRED** proposals; selected-request status `COMPLETE_FOR_SELECTED_LIVE_REQUESTS`. This means completion of this bounded proposal request only, not OCR verification, engineering completeness or document understanding. Confirmed evidence added: **zero**.
- Provider-call latency **9.287342 seconds**. Durable tracked execution **11.809256 seconds**. Wrapper wall **14.58 seconds**, peak RSS **107,460 KiB**; recorded peak worker RSS **109,797,376 bytes**.
- Provider-reported usage: **1,522 input / 259 output / 1,781 total tokens**. Thinking tokens unavailable. Monetary cost unknown; no cost or speed improvement is claimed.
- Independent saved-artifact validation passed after the live request, without another API call. `GEMINI_API_KEY detected: YES`; key value was never printed or persisted.

### Actual proposals and source comparison

Display values below are rounded for readability; artifacts preserve original floating point.

| Proposal | Visible and proposed text | Reported normalized YXYX | Converted pixel XYXY | Original-page XYXY | Source review |
|---|---|---|---|---|---|
| `visual-proposal-b50c122e9676afce3676dce6` | `Minimum 12 in` | `[297,93,433,651]` | `[35.712,59.697,249.984,87.033]` | `[12.41088,18.16728,63.83616,24.72792]` | PASS: exact text, explicit quantity `12` and unit `in`; minimum qualifier retained; box encloses intended line. |
| `visual-proposal-3242102cd92ccba9799839f2` | `Unless noted.` | `[577,93,713,625]` | `[35.712,115.977,240,143.313]` | `[12.41088,31.67448,61.44,38.23512]` | PASS: exact exception wording; box encloses intended line separately. |

I independently viewed the original source-bound PNG and the offline overlay. The boxes correspond to their intended lines and do not connect unrelated areas. A separate source-PNG dark-ink check within visually selected synthetic line bands found first-line ink bounds `[36,60,248,85]` (1,433 dark pixels) and second-line `[37,118,235,143]` (1,451 dark pixels), with **zero dark pixel centers outside each respective proposed box**. The threshold was all RGB channels below 128. This is a bounded corroborating enclosure check, not an engineering-accuracy score or validation of faint antialiasing. Native PDF word locations/transcriptions were also independently exported for comparison; their font rectangles include extra whitespace, so they were not mistaken for exact visible glyph bounds.

Provider `uncertain=false` did not change the required REVIEW_REQUIRED status. No authoritative OCR token citations were supplied or fabricated: source grounding is through independently validated document/page/crop/raster identity and transformed proposal geometry. The two source strings were preserved, but the model did **not** establish a formal condition/applicability relationship between them (`conditions=[]`). This test therefore validates transcription and localization on this synthetic sample, not engineering note-scope assembly or table interpretation.

### Local output locations and exact commands

Base: `outputs/evaluations/phase3b_synthetic_20261011_02/` (ignored).

Preparation: `normalized_preparation_01/{readiness.json,authorization_draft.json,authorization_approved.json,pilot_limits.json,execution_network_preflight.json}`.

Result: `live_08_normalized/`:

- `validated_provider_response.json`: approved synthetic normalized provider JSON, separately exported from the accepted checkpoint after artifact validation, permission 0600.
- `visual_proposals.jsonl`: strict canonical pixel proposals and original-page polygons.
- `visual_requests.jsonl`: source-bound request and numeric coordinate/status/usage metadata.
- `visual_diagnostics.json`, `visual_summary.json`, `checkpoints/`: durable counts, rules/config/source bindings and accepted response replay.
- `coordinate_review.svg`, `coordinate_review.png`: local review overlay; permission 0600; not evidence.
- `independent_source_words.json`, `spatial_review.json`: independent PDF-word comparison and bounded raster enclosure measurements.
- `LIVE_PILOT_RESULT.md`: local pilot summary.

Preparation command:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/mnt/data2/Documents/FYP/TRACE-C projenv/bin/python /tmp/trace_c_prepare_normalized_pilot.py
```

Executed exactly once in network-enabled execution:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/mnt/data2/Documents/FYP/TRACE-C /usr/bin/time -v -o /tmp/trace_c_live08.time /mnt/data2/Documents/FYP/TRACE-C/projenv/bin/python /tmp/trace_c_run_normalized_pilot.py
```

The wrapper verifies test results/source/schema/preservation, performs a credential-free network preflight, writes fresh owner-approved consent, then invokes the normal CLI with:

```bash
projenv/bin/python -m src.structural.visual.run_sample run \
  --workspace /mnt/data2/Documents/FYP/TRACE-C \
  --sample outputs/evaluations/phase3b_synthetic_20261011_02/registered/sample.json \
  --output outputs/evaluations/phase3b_synthetic_20261011_02/live_08_normalized \
  --mode LIVE --model gemini-3.5-flash-lite \
  --limits outputs/evaluations/phase3b_synthetic_20261011_02/normalized_preparation_01/pilot_limits.json \
  --authorization outputs/evaluations/phase3b_synthetic_20261011_02/normalized_preparation_01/authorization_approved.json \
  --confirm-live
```

This is an execution record, **not an instruction to rerun consumed consent**. The durable pilot prevents another admission.

Reusable offline review command, with a fresh destination:

```bash
projenv/bin/python -m src.structural.visual.run_sample overlay \
  --sample outputs/evaluations/phase3b_synthetic_20261011_02/registered/sample.json \
  --output outputs/evaluations/phase3b_synthetic_20261011_02/live_08_normalized \
  --destination outputs/evaluations/phase3b_synthetic_20261011_02/live_08_normalized/additional_review.svg
```

For future separately approved pilots, `authorization-template --coordinate-contract gemini-normalized-yxyx-1000-v1` makes the convention explicit without changing defaults. Template generation itself grants no consent.

## Compatibility, limitations and readiness

**GO for the normalized adapter on this tested synthetic sample; CONDITIONAL GO for preparing a separately authorized bounded real-sample evaluation.** The one live result establishes structured-response compatibility, exact transcription and spatial enclosure for two simple note lines. It does not establish general localization accuracy, table/header/footnote scope, performance improvement, engineering verification or production readiness. Responses can still report wrong-but-in-range coordinates, text or relationships; independent review remains required. Normalized values never make cached observations more trustworthy.

No Oaks crops were opened or transmitted during this task. No further inference is authorized by this result. Real engineering transmission requires a new exact source/crop/provider authorization and explicit applicable free-tier data-use acceptance. Existing optional-after-verification scheduling remains in force for integrated OCR; this standalone diagnostic did not claim mandatory OCR verification.

The original plan, owner Phase 2C real-world report, `.env`, source PDF/PNG and every previous pilot artifact/admission passed byte-for-byte preservation checks (139 original files). `.env` and evaluation outputs remain ignored. Git diff review was confined to authorized Phase 3B diagnostics/coordinate compatibility and reports; nothing is staged, committed, pushed or merged. The branch and HEAD are unchanged. Stop here; no Phase 4.
