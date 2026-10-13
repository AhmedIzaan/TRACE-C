# Phase 3B — First real engineering sample preparation

Date: 2026-10-13. Branch: `refactor/phase-3b-live-gemini`. HEAD: `5fd37dbd093ddd2879edbb1feaafadf92172d023`.

## Status and scope

**Local preparation and source validation complete. No real-dataset cloud transmission has occurred.** One bounded Oaks development sample is registered using the existing standalone workflow. The visible percentage was independently rechecked in a fresh original-PDF render and in the registered crop. All future Gemini results remain PENDING. No application code, OCR/evidence decisions, thresholds, tests, benchmarks or historical outputs were modified. No commit, push, merge or later phase.

The owner's permission to continue preparation is recorded as local task authorization. The task also explicitly requires approval of the exact crop and applicable cloud data-use terms before transmission. That specific decision remains pending after presentation of the concrete artifact below. No synthetic approval or consumed admission is reused. The new draft has external transmission, owner approval, free-tier acceptance and operator confirmation all **false**.

Reviewed: `PHASE_2C_REAL_WORLD_VALIDATION.md`, `PHASE_2C_STABILIZATION_REPORT.md`, existing standalone sample/authorization/request contracts, current Gemini normalized coordinate transport and strict validator. No applicable AGENTS.md was found. The pre-existing untracked Phase 2C validation report is an owner-approved exception and remains untouched.

## Source identity and localization

| Field | Verified value |
|---|---|
| Original source | `data/Oaks Stairway & Overlook Project /Plans/Plans.pdf` |
| Document identity | `b706fa2a63126ad4` |
| SHA-256 | `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af` |
| Source bytes/pages | 41,207,744 bytes / 44 pages |
| Original page | **23**, 1-based |
| Actual displayed page dimensions | 2592 × 1728 PDF points |
| Actual page rotation | **270°** |
| Unrotated MediaBox dimensions | 1728 × 2592 points |
| Coordinate frame | `ROTATED_PAGE_POINTS` |
| Original requested bounds | `[346,364,380,386]` points |
| Context padding | 6 points, page-bound and deterministic |
| Final crop bounds | **`[340,358,386,392]`** points |
| Registration selection | `visual-selection-d48a82feb6e1654e3c680838` |
| Source-bound sample region | `sample-region-3ab3853e9e184c44e753a22a` |
| Registered/planned crop identity | `visual-crop-9a34d1370924cdac2ad22e14` |
| Intended LIVE request identity | `visual-request-b8a6bdb665c4d8e5b8ce49c5` |
| Render | `render-90e09d7dd8bf1a37cdb8ecf63d11db08` |
| Raster | **193 × 143 pixels**, 27,599 pixels, 300 DPI, opaque RGB PNG |
| PNG size | **5,798 bytes** |
| PNG SHA-256 | **`4dda041c75e0d05917f1680605702ede5a1b867285214906aa2bf33b71ba71fa`** |

The source hash matches both prior reports and retained source-bound observations. Page geometry was read directly from the original PDF rather than copied from a report. The earlier Phase 2C report's blanket description of zero page rotation is incorrect for this page; current source metadata and the historical percentage clip both report 270°. Historical reports were preserved, not rewritten. The existing renderer correctly handles the displayed-page coordinate convention and inverse rotation for direct PDF clips.

The disagreement was located using the stabilization report's page/token/polygon citation, then independently rechecked visually. Earlier exported token **`ocr-024d792a5f342d314222`** (raw tile token `ocr-3fc60e41fd1afbd4a096`), original region **`region-0f448dbdd60831653228`**, contains `5%`. Its original polygon is `[[359.76,369.60],[375.84,371.04],[374.64,384.00],[358.32,382.32]]`; bounding box `[358.32,369.60,375.84,384.00]`. The saved model is PP-OCRv6 via PaddleOCR 3.7.0, primary confidence approximately 0.999586. High confidence did not make it correct.

The saved token remains **ABSTAIN**, with insufficient secondary processing budget. This is a **source-versus-primary recognition discrepancy**, not an established completed PaddleOCR-versus-docTR disagreement. The historical token and all related artifacts remain unchanged. No new PaddleOCR run was needed or performed for this sample preparation.

## Independent source inspection and crop selection

A fresh 300-DPI surrounding-context render from original page 23 used `[300,320,430,440]`, producing 542 × 501 pixels. I viewed it separately from historical OCR text. It shows **4.5%** within nearby blue linework and a black leader/arrow. The subsequent tighter registered crop retains the entire percentage and enough adjacent linework to make its location inspectable, while omitting the title block and wider project information.

**PASS: source reading and crop localization.** I independently viewed the freshly rendered registered PNG and confirmed that the full visible reading is `4.5%`, including decimal point and percent symbol. The selected crop neither substitutes the earlier OCR reading nor assumes that its polygon alone locates every printed glyph. The broader context was checked locally only; it is **not included in the proposed transmission**. No inference about the engineering meaning, direction, design requirement or applicability of the annotation is established by this inspection. Content outside the crop stays unknown; some non-text linework crosses its edges.

Local previews:

- Registered proposed transmission PNG: `outputs/evaluations/phase3b_oaks_sample_20261013_01/registered/crop_cache/render-90e09d7dd8bf1a37cdb8ecf63d11db08.png`.
- Surrounding context, local review only: `outputs/evaluations/phase3b_oaks_sample_20261013_01/local_source_checks/render-82b688023fda2b5f2d0c5fbfac58eceb.png`.

All generated local sample files use permission mode 0600 and are under ignored evaluation paths. The original PDF and all previous images/checkpoints are unchanged.

## Registration and intended provider request

The existing standalone sample workflow was used; no full-document OCR or structural rerun is required. Equivalent registration CLI:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m src.structural.visual.run_sample register \
  --pdf 'data/Oaks Stairway & Overlook Project /Plans/Plans.pdf' \
  --output outputs/evaluations/phase3b_oaks_sample_20261013_01/registered \
  --workspace . --project-id oaks_sample_preparation --page 23 \
  --bbox 346 364 380 386 --padding 6 --task OCR_DISAGREEMENT \
  --reason 'Local transcription review of a bounded annotation; surrounding linework is context only.' \
  --local-source-approved --allow-exposed-regression
```

The helper called this same `register` implementation, then `load_sample` independently validated the source and reconstructed the PNG. This is an execution record: the existing registration directory must not be overwritten. `--allow-exposed-regression` uses the existing approved/exposed development-source exception; it neither opens reserved test_data nor grants cloud permission. No frozen references or reference answers were changed or used to manufacture output.

Model is configurable; this pilot selects **`gemini-3.5-flash-lite`**, provider Gemini, installed SDK **2.29.0**, transport `generate-content-3b-5`. Prior authorized account metadata and synthetic inference establish historical model availability; it was not rechecked through an API here, and future quota/inference availability is not guaranteed.

The explicit provider coordinate contract is **`gemini-normalized-yxyx-1000-v1`**, with `bbox_yxyx_1000 = [ymin,xmin,ymax,xmax]`, normalized 0–1000 in the supplied PNG only. Dynamic raster dimensions are 193 × 143. Valid reported values convert deterministically into canonical pixel XYXY and then original ROTATED_PAGE_POINTS through the unchanged strict validator. No guessing, clipping, axis repair or partial acceptance. Every accepted visual proposal remains REVIEW_REQUIRED; no confirmed-evidence pathway is added.

The selected task begins with the existing generic instruction:

> Transcribe the visible disputed text. Preserve conflicting source readings; do not resolve verification.

It also supplies the existing untrusted-document system instruction, exact coordinate convention/dimensions and strict structured response schema. **Neither `4.5%` nor `5%` appears in the intended task/system prompt.** Source observations are an empty array; old OCR token IDs/text and the local reference are not supplied to Gemini. The local comparison template contains reference data only for post-response evaluation. Registered `reference_transcription` is null.

The intended LIVE manifest was built locally from a source-validated local MOCK rendering, then independently validated against the source, actual PNG, selected configuration and limits. No cloud-approved authorization was needed or persisted to perform that local construction. No provider was initialized; no image was encoded for network transmission; no LIVE invocation or durable pilot admission occurred.

### Complete intended transmission scope

Exactly one request to Google's `generateContent` service would contain:

1. **One inline `image/png` image**, encoded from the exact crop bytes identified above.
2. Generic system and OCR-investigation task instructions, plus supplied-PNG width/height, normalized-coordinate contract and an empty source-observation list.
3. Provider JSON response schema with exact version declaration and observation fields: proposed visible text/category, normalized bbox, explicitly visible quantity/unit, token/header references, conditions and uncertainty.
4. Generation settings: configurable selected model, JSON MIME type, one candidate, bounded output tokens and disabled automatic function calling/tools. HTTP authentication uses the existing key securely, never in a CLI argument or saved artifact.

**Not transmitted:** original PDF, other pages, wider local context preview, project/title-block metadata, source file paths/hashes/page geometry identities, local sample manifests, benchmark answers, human transcription, prior OCR reading/citations, logs, checkpoints or other crops. Authoritative source/page/crop identity is attached locally after validation; it is not accepted from model assertions. No full-PDF upload, external tools, model fallback, paid fallback or automatic retries.

## Privacy and cloud authorization review

The crop visibly contains only the percentage, nearby drawing linework and a few edge fragments. No name, contact information, address or title block is visible. This is a **limited visual privacy check**, not proof that the project drawing is nonconfidential or that its licensing permits provider data use.

Google's current [Gemini API Additional Terms — Unpaid Services](https://ai.google.dev/gemini-api/terms#unpaid-services) state that unpaid submitted content and responses can be used to improve products and machine learning, and human reviewers may process them. The terms prohibit submitting sensitive, confidential or personal information to unpaid services. **Suitability remains PENDING owner confirmation** of rights, nonconfidential status and applicable data-use acceptance for this exact crop. Local development approval does not establish these facts. Account billing/region-specific terms were not queried; no billing upgrade or paid service is proposed.

New draft: `outputs/evaluations/phase3b_oaks_sample_20261013_01/authorization_draft.json`.

- Fresh pilot identity: **`oaks-percentage-normalized-20261013-01`**.
- Exact document ID/hash, Gemini provider/model, normalized coordinate version, selection ID and PNG hash are bound.
- Scope: `BOUNDED_IMAGE_CROPS_ONLY`, this one selected crop.
- **external_transmission=false, owner_approved=false, free_tier_data_use_accepted=false, operator_confirmed=false**.
- `transmit_source_observations=false`.
- Request-admission count **zero**. An attempted use of this draft is rejected by existing cloud authorization checks.

An owner-approved consent record must be created separately after approval of the exact crop and applicable terms. It must not replace a historical pilot record or reset a consumed admission. Before any future admission, validate source/crop/configuration again and perform credential-free network preflight. The existing `.env` was neither changed nor exposed; no credential availability or model API check was performed in this preparation.

## Limits and expected outputs

| Limit | Proposed value |
|---|---:|
| Requests per run/document/page/region/minute | **1 each** |
| Concurrency / images per request | **1 / 1** |
| Automatic retries / model fallback | **0 / none** |
| Image limits | 250,000 pixels / 250,000 bytes |
| Actual image | 27,599 pixels / 5,798 bytes |
| Task/system text bound | 4,096 UTF-8 bytes as conservative token-admission proxy; actual 1,582 bytes |
| Maximum output / response | 1,024 tokens / 16,384 bytes |
| Observations | At most 32, strict local validation |
| Provider timeout / total processing budget | 30 seconds / 60 seconds |
| Worker memory | 512 MiB |
| Paid fallback / automatic evidence confirmation | **none / none** |

Token limits are not a monetary-cost guarantee. Usage/cost/latency remain PENDING. A rejected or ambiguous response consumes the future admitted request and must not trigger another call.

Future output directory, currently **not created**: `outputs/evaluations/phase3b_oaks_sample_20261013_01/live_01/`.

Expected artifacts after separately authorized execution: `visual_requests.jsonl`, `visual_proposals.jsonl`, `visual_diagnostics.json`, `visual_summary.json` and existing durable `checkpoints/`; pilot accounting under `outputs/visual_pilots/` with a fresh source-bound identity. Subsequent local review can create a fresh overlay and a compact sample results report after artifact validation. No output is written to canonical `confirmed_evidence.jsonl`.

Prepared local files: `registered/sample.json`, crop/render metadata, `prepared_request_manifest.json`, `source_bound_live_request.json`, `authorization_draft.json`, `pilot_limits.json`, `comparison_template.json`, `comparison_template.md`, `preparation_validation.json`, and local source/context render files. No model result has been prefilled.

## Evaluation template and method

| Field | Current state |
|---|---|
| Original source reading | **4.5%**, fresh original-source and registered-crop visual check |
| Earlier PaddleOCR reading | **5%**, saved source-bound primary observation, ABSTAIN |
| Gemini proposed reading | **PENDING** |
| Coordinate validity | **PENDING** |
| Human-reviewed text accuracy | **PENDING** |
| Condition/unit preservation | **PENDING** |
| Request latency and token usage | **PENDING** |
| Engineering evidence state | **UNRESOLVED / NOT RUN**; future accepted proposals REVIEW_REQUIRED only |
| Confirmed evidence added | **0** |

After a separately authorized response, independently compare exact visible glyphs, decimal and percent symbol; retain proposed/raw normalized values, conversion and page geometry in separate artifacts. Check source/crop hash and strict schema acceptance first, then inspect converted-box overlays for spatial enclosure. Range validity alone does not prove correct localization. Record any omitted percent symbol, wrong digit/decimal, hallucinated unit, extra condition or unsupported geometry as an error rather than silently correcting it. Any condition not visible in the crop remains unknown; do not import surrounding context or infer engineering meaning.

Compare against the earlier primary reading as a historical source-specific example, not a new matched OCR benchmark or independent-reader vote. Gemini agreement with the reference or OCR does not satisfy evidence verification, and Gemini is not substituted for docTR. One selected example cannot establish accuracy, completeness or speed improvement.

## Offline checks and preservation

Relevant test command:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest \
  tests.structural.test_visual_live tests.structural.test_visual_normalized \
  tests.structural.test_visual_diagnostics tests.structural.test_visual_http400 -q
```

**88 tests passed in 66.822 seconds**, including sample workflow/source integrity, strict schema/coordinate handling, SDK mock serialization, source-specific authorization, redaction, default-disabled behavior and checkpoint compatibility. Automated provider responses were mocked and network connections blocked; no real engineering PDF was sent by tests. The last complete 658-test suite passed before the owner-approved commit; no application code or tests changed in this preparation, so it was not unnecessarily rerun.

Additional local checks passed: original PDF hash/identity, independently fresh crop rerender and exact PNG hash, intended LIVE request/configuration integrity, 270° page pixel-to-PDF round trips, omission of both reference/misreading from the prompt, input byte/resource limits, and rejection of the disabled authorization draft. These checks do not contact Gemini. **Zero provider initialization, zero cloud requests, zero admissions.**

Byte-for-byte preservation checks cover **1,097 original files**: authorized source, `.env`, plan, existing phase reports, prior synthetic pilots/admissions and the documented Oaks stabilization outputs. No reserved PDF or geotechnical document was opened. Git branch and HEAD are unchanged, no tracked application diff exists, nothing staged or pushed. The only new repository-visible file is this preparation report; the owner's existing untracked Phase 2C report remains unchanged.

## Readiness and remaining limitations

**READY for owner review of this exact crop and cloud terms; NOT AUTHORIZED for transmission yet.** Source-grounded registration, local geometry, neutral request preparation and offline safeguards are validated. Cloud suitability cannot be attested by inspecting pixels alone. Actual model transcription/localization, provider quota, latency, token usage and sample correctness remain untested on real engineering data.

This sample tests only a visible percentage annotation. It does not test notes, schedules, units beyond a percent symbol, footnote applicability, whole-page coverage or semantic/evidence completeness. Outside-crop content remains unknown. Pipeline OCR, verification and geotechnical behavior are untouched. Stop after this preparation and await exact crop/terms approval; no further request, push, merge or Phase 4.

## Authorized live follow-up — 2026-10-13

After reviewing the exact crop and cloud terms, the owner explicitly authorized the request. The preparation sections and PENDING comparison template above describe the earlier preparation state and are retained historically. A separate `authorization_approved.json` records consent; the original draft remains unchanged. DNS/TCP/TLS connectivity passed before admission. Exactly **one** bounded PNG request was executed, with **zero retries**, no model fallback and no full-PDF upload. No second request was made.

The normal LiveGeminiAdapter returned **HTTP 200**, `RESPONSE_RECEIVED`, finish reason `STOP`, through `gemini-3.5-flash-lite` and the normalized YXYX contract. One proposal passed strict local validation and remains **REVIEW_REQUIRED**. Zero confirmed evidence was generated; primary OCR and independent-reader decisions remain unchanged.

| Check | Observed result |
|---|---|
| Independently inspected source text | `4.5%` |
| Historical PaddleOCR comparison | `5%`, ABSTAIN because secondary verification did not finish |
| Gemini proposed text | `4.5%`, quantity `4.5`, explicit unit `%` |
| Text comparison | **PASS** for this selected visible annotation |
| Schema, coordinate range and source transform | **PASS** |
| Complete visible-glyph enclosure | **FAIL**: converted box clips the lower portion of the percent symbol |
| Conditions / engineering meaning | No condition visible; applicability and meaning remain unknown |
| Evidence state | **REVIEW_REQUIRED**, proposal-only |

Reported normalized `[ymin,xmin,ymax,xmax]` is `[388,322,644,731]`. Its deterministic pixel XYXY conversion is `[62.146,55.484,141.083,92.092]` for the 193 × 143 PNG. The locally attached page-23 polygon in ROTATED_PAGE_POINTS is `[[354.75504,371.15616],[373.69992,371.15616],[373.69992,379.94208],[354.75504,379.94208]]`. Proposal ID is `visual-proposal-f0de9ba42f8f49cc47a1851f`, request ID `visual-request-b8a6bdb665c4d8e5b8ce49c5`, crop ID `visual-crop-9a34d1370924cdac2ad22e14`; source hash, region and crop are as documented above. No OCR token citations or reference answer were supplied in the request.

The source-revalidated overlay was independently inspected alongside the original crop. The proposed text is correct, including decimal and percent symbol, but the bounding box does **not** enclose the entire percent glyph. This is a remaining spatial-localization error despite valid coordinate ranges. No axes were swapped, coordinates clipped or box repaired.

Provider latency was **1.758367 seconds**; tracked execution **6.514671 seconds**. Provider-reported tokens: **1,471 input, 150 output, 1,621 total**. Thinking usage was unavailable and monetary cost was not measured. Monitored worker peak RSS was **109,658,112 bytes**. These measurements are not a matched legacy OCR comparison and do not establish general performance or accuracy.

Local results are saved in `outputs/evaluations/phase3b_oaks_sample_20261013_01/live_01/`: `visual_proposals.jsonl`, `visual_requests.jsonl`, diagnostics, integrity/checkpoint artifacts, `comparison_results.json`, `LIVE_PILOT_RESULT.md`, and human-review-only `coordinate_review.svg` / `coordinate_review.png`. The new durable pilot is `outputs/visual_pilots/pilot-52b178b699001a564f1eaf5d/`; its admission remains consumed. All **1,097** original source, credential, report and historical pilot files passed byte-for-byte preservation checks. Application code, canonical evidence and frozen references were not modified. The 88 relevant offline tests and prior 658-test regression result remain separate from this live measurement.

**Assessment:** the first real sample demonstrates correct proposal text through the structured adapter, with a remaining localization defect. Any future sample or retry needs new explicit authorization and budget; this approval is exhausted. No further cloud request, push, merge or Phase 4 was performed.
