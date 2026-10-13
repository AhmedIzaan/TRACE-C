# Phase 3B: HTTP 400 offline diagnosis and request simplification

Date: 2026-10-11. Branch: `refactor/phase-3b-live-gemini`. Starting and final HEAD: `d7845f75c6a51553b95ac63d953518e9457366dd`.

## 1. Findings and evidence

**The exact invalid request field was NOT IDENTIFIED.** The latest retained failure proves a provider rejection after transmission, not a local authorization, serialization, timeout or response-validation failure:

| Observation | Retained result |
| --- | --- |
| Model | `gemini-3.5-flash-lite` |
| Operation/stage | `generateContent` / `PROVIDER_CALL` |
| HTTP/provider status | 400 / INVALID_ARGUMENT |
| SDK exception category | ClientError |
| Request transmitted / response received | YES / YES |
| Proposals | ZERO |
| Admission | `visual-admission-420f6c49b09b5f1a6413f5b7`, consumed |

Evidence: `outputs/evaluations/phase3b_synthetic_20261011_02/live_03_debug_3_5_flash_lite/LIVE_PILOT_RESULT.md`, its request manifest, decisions and checkpoint diagnostics. The adapter previously discarded the SDK's detailed error payload. Consequently, whether that particular response contained structured field violations cannot be recovered. No raw provider message was reconstructed or guessed.

Removing `maxLength` in the preceding debug iteration did not resolve the failure. Google's guide documents nullable types, `additionalProperties`, `minItems`, `maxItems`, required properties and enums; it also says unsupported schema properties are ignored and complex schemas can be rejected. These facts do **not** establish which field caused this account's HTTP 400. The current change reduces decoder constraints as a controlled precaution, not a demonstrated correction of the historical root cause. [Official structured-output guide](https://ai.google.dev/gemini-api/docs/generate-content/structured-output).

## 2. SDK and request compatibility

Installed SDK: `google-genai==2.29.0`. No dependencies installed or changed during this task. Existing metadata identifies model version `3.5-flash-lite-07-2026`, supports `generateContent`, and reports input/output limits 1,048,576 / 65,536 tokens. Metadata availability does not establish inference quota or acceptance. No metadata request was made here.

The actual SDK was exercised through a local `httpx.MockTransport`, using fake credentials. The test compares the complete serialized body in memory and checks:

- POST `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent`.
- One user content containing task text and one inline PNG; decoded payload matches the original PNG bytes exactly.
- A separate system instruction, JSON response MIME type, `responseJsonSchema`, 1,024 maximum output tokens and one candidate.
- No simultaneous `responseSchema`, tools, file upload, automatic model switching or additional image.
- SDK timeout 30,000 ms and retry attempts 1: one initial HTTP attempt, zero retries.

The SDK serializes the image part as `inlineData`, including `data` and `mime_type`. The local mock verifies that actual spelling and encoding rather than assuming a hand-built body. Model, endpoint, content parts and generation settings align with the documented generateContent interface and official SDK examples. These checks validate SDK serialization, **not Google's acceptance of the request**. [API reference](https://ai.google.dev/api/generate-content), [Python SDK documentation](https://googleapis.github.io/python-genai/).

The structured-output guide lists Gemini 3.5 Flash-Lite support. Its nullable `quantity`/`unit` representation remains `type: ["string", "null"]`; all required properties remain defined. There is no supported evidence for changing models to bypass the error. The same configurable model is retained.

## 3. Implementation changes

Changes made for this HTTP 400 task:

| File | Change |
| --- | --- |
| `src/structural/visual/gemini.py` | Minimal provider schema copy; transport binding advanced to `generate-content-3b-3`. |
| `src/structural/visual/failure_diagnostics.py` | Bounded, typed, allowlisted field-violation extraction and additive diagnostic validation. |
| `tests/structural/test_visual_diagnostics.py` | Provider-schema assertion updated; strict original schema remains asserted. |
| `tests/structural/test_visual_http400.py` | Nine offline wire-contract, error-payload, redaction and local-validation regression tests. |
| `docs/refactor/PHASE_3B_HTTP400_FIX_REPORT.md` | This report. |

The checkout also contains previously authorized, uncommitted debug changes in `contracts.py`, `providers.py`, `run_visual.py`, `test_visual_live.py`, the diagnostics module/tests and `PHASE_3B_GEMINI_DEBUG_REPORT.md`. They were preserved; their earlier work is documented in that report. The owner's untracked Phase 2C real-world report remains untouched. No application files outside `src/structural/visual/` changed against HEAD.

## 4. Provider-facing versus strict local schema

The provider schema is a fresh deep copy. The original `RESPONSE_SCHEMA` and authoritative `validate_response` implementation were not modified.

| Constraint | Provider-facing schema | Authoritative local validation |
| --- | --- | --- |
| Object/array/scalar types, required fields, category enum | Retained | Enforced |
| Nullable literal quantity/unit | Retained | Enforced, including visible-text consistency |
| Additional properties prohibited | Omitted from provider schema | Extra fields and fabricated identity rejected |
| Array minimum/maximum lengths | Omitted from provider schema | Four-coordinate bbox; observation/reference/condition limits enforced |
| Text maximum length | Omitted, as in preceding debug iteration | 2,048 characters enforced |
| Response size | Not expressed as JSON Schema | 16,384-byte limit, with bounded output tokens |
| Source references and coordinate grounding | Authoritative identities not generated by model | Token membership, citation location, crop/page boundaries and transforms enforced |

Compact provider schema: 680 bytes; original local schema: 837 bytes. The new provider schema retains all nine observation properties and their required definitions. Removing decoder constraints does not relax acceptance criteria. Valid JSON and valid coordinates still do not prove a visually correct reading. Outputs remain separate REVIEW_REQUIRED proposals; no confirmed-evidence path was added.

## 5. Safe field diagnostics

The installed SDK exposes parsed error details locally. The new extractor examines only typed `type.googleapis.com/google.rpc.BadRequest` details and their `fieldViolations`. Google defines this structure as field-specific validation details; Gemini may or may not return it for a particular rejection. [Google API error model](https://google.aip.dev/193), [official error-details definition](https://raw.githubusercontent.com/googleapis/googleapis/master/google/rpc/error_details.proto).

Only a finite allowlist of known request/schema paths can be persisted. Numeric array indices are removed and known SDK snake-case names are normalized. Arbitrary paths, descriptions, messages, localized messages, URLs and unknown reason strings are discarded. Reasons are restricted to predefined invalid-parameter categories. Parsing is bounded to 32 detail entries and 32 violations per entry; at most eight distinct safe violations are retained.

Additive fields:

- `field_violation_state`: NOT_PROVIDED, PRESENT_ALLOWLISTED or PRESENT_UNRECOGNIZED.
- `field_violations`: known field path, fixed FIELD_VIOLATION category and allowlisted reason or null.

NOT_PROVIDED means no usable typed violation list was found in the bounded inspected payload; it does not infer a rejected field from free text. Unknown paths produce PRESENT_UNRECOGNIZED. Historical safe diagnostics without these two fields remain readable. Checkpoint compatibility continues to enforce changed code/transport bindings; old results are not silently reused.

HTTP status, provider status, exception category, stage, admission ID and elapsed time remain available. Raw SDK exceptions and response bodies are never persisted. Tests verify rejection of extra diagnostic fields, fake secrets, arbitrary messages and unsafe paths. Existing distinctions for HTTP 401/403, 404, 429, 500/503, timeouts, SDK errors and local validation remain covered.

## 6. Automated verification

The preceding offline debug baseline was **596 passing tests**. This task adds nine tests; all existing tests continue to pass.

| Run | Result | Test duration | Measured wall time | Peak RSS |
| --- | --- | --- | --- | --- |
| Nine new HTTP 400 tests | 9 passed | 6.636 s | Not separately measured | Not separately measured |
| Focused provider/live/diagnostic/HTTP 400 suites | 111 passed | 88.428 s | 89.25 s | 119,948 KiB |
| Complete regression suite | 605 passed | 172.338 s | 174.24 s | 414,320 KiB |

No failures or skips. Focused and complete runs overlapped, so these are local test-resource measurements, not performance improvements or Gemini latency measurements.

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest tests.structural.test_visual_provider tests.structural.test_visual_live tests.structural.test_visual_diagnostics tests.structural.test_visual_http400 -q
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

New tests cover the exact installed-SDK body and PNG, nullable/required minimal schema, simulated HTTP 400 with and without typed violations, unknown fields, malformed/untyped details, nested diagnostic redaction, historical diagnostic readability and strict rejection of constraints omitted from the provider schema. Existing focused tests exercise successful response adaptation, invalid responses, error classifications, no retry, interrupted processing/accounting, source grounding and no confirmed-evidence promotion. HTTP transports are mocked and fixtures use synthetic sources/fake credentials. No Gemini API request was made during diagnosis, preparation or testing.

Canonical OCR, independent-reader agreement, evidence verification, confidence thresholds, context assembly, geotechnical comparison, frozen benchmarks and reserved documents were not modified. Legacy compatibility remains covered by the complete regression suite. Tests do not establish live visual accuracy.

## 7. Preservation and prepared request

All 74 pre-existing evaluation/pilot artifacts were verified unchanged by SHA-256, including prior admission records. The original `.env`, plan and owner report remain unchanged. `GEMINI_API_KEY detected: YES`; its value is not recorded. No staging, commit, push, merge or branch switch occurred.

Preparation is stored separately at:

`outputs/evaluations/phase3b_synthetic_20261011_02/http400_preparation_01/`

It contains `readiness.json`, `pilot_limits.json` and `cloud_authorization_draft.json`. Owner approval, operator confirmation and free-tier data-use acceptance remain false. No approved authorization exists for this new pilot.

| Proposed request | Value |
| --- | --- |
| Pilot ID | `synthetic-note-http400-minimal-20261011` |
| Model | `gemini-3.5-flash-lite`, no fallback |
| Source | Existing one-page synthetic note PDF, 200 × 120 points, rotation 0 |
| Document SHA-256 | `ad6640db45649ae503c58a2a85b7d1ef24dd80da21091938932cd0d4935817fe` |
| Selection | `visual-selection-c9c2fc95423a5ecbc568fc60` |
| Crop | Page 1, `[4, 4, 96, 52]` ROTATED_PAGE_POINTS, including context padding |
| PNG SHA-256 | `00ff63834dd46e43c693f0699c3bdf16ae7223ebc18fd39fb7de5a4934284825` |
| Image | One 384 × 201 PNG: 77,184 pixels, 6,042 bytes |
| Scope | This synthetic bounded image and fixed task/schema instructions; no full PDF or source-token text |
| Admission | One request maximum per run/document/page/region/minute, one concurrent request, zero retries |
| Limits | 30-second request timeout; 60-second total budget; 1M pixels; 2M image bytes; 4,096 input-estimate tokens; 1,024 output tokens; 16,384 response bytes; 512 MiB worker cap |
| Future output | `outputs/evaluations/phase3b_synthetic_20261011_02/live_04_http400_minimal/` — not created |

Source/crop identity was independently revalidated locally. The proposed output would contain separate manifests, decisions, checkpoints, proposal results and a pilot summary. No request body, key or image bytes are written into provider diagnostics. No real engineering dataset is selected or authorized.

## 8. Remaining uncertainties and recommendation

**GO for preparation of one separately approved synthetic diagnostic request; NOT VERIFIED as a live HTTP 400 fix.** Actual provider schema acceptance, account inference entitlement/quota and visual correctness remain untested. Offline contract checks cannot establish the specific historical rejected field.

A future approved request would hold model, source, PNG, task and budgets fixed while using the simpler schema. Success would establish acceptance of that request only, not prove which removed constraint caused the old failure. A rejection could identify the parameter only if Google supplies an allowlisted structured violation; otherwise it will remain explicitly unknown. No multiple exploratory requests, fallback or retries are proposed.

No live test was run. Separate owner authorization is required before consuming this fresh admission, including acceptance of Google's applicable free-tier data-use terms for this synthetic crop. The old consumed admission will not be reset. Real-dataset transmission and Phase 4 remain out of scope. No production-readiness or extraction-accuracy claim is made.

## 9. Separately authorized follow-up attempt

After the owner approved the proposed single synthetic request and applicable free-tier terms, a separate approved consent file was created beside the preserved draft. Exactly one attempt was admitted using the model, crop and budgets in section 7. No retries or fallback occurred.

**The attempt failed with TRANSPORT / ConnectError at PROVIDER_CALL.** No HTTP response was observed; HTTP/provider status are unavailable and transmission/response receipt remain unknown. No field violation was available. This is a connection failure, not another observed HTTP 400. Restricted networking is a possible explanation, but retained safe diagnostics do not establish the connection's precise cause. Provider acceptance of the minimal schema remains untested.

Admission `visual-admission-6ff845c89fdba6881163ba36` remains consumed. Zero proposals and zero confirmed evidence were added. Independent saved-artifact validation passed. Provider-stage duration was 1.037134 seconds; CLI wall time 4.17 seconds; peak RSS 105,828 KiB. Exit code 0 represents safe failure handling, not successful inference. All 74 historical artifacts and the original `.env` remain unchanged.

Result and exact command: `outputs/evaluations/phase3b_synthetic_20261011_02/live_04_http400_minimal/LIVE_PILOT_RESULT.md`. Section 7's output now exists; its draft remains preserved. No application code changed during this follow-up; the 605-test result remains applicable. No commit or push. Another transmission requires fresh approval and admission; no consumed budget will be reset or silently reused.

## 10. Separately authorized text-only responsiveness diagnostic

The owner then explicitly authorized checking whether the model could answer any question at all. A fresh, independent diagnostic transmitted only the fixed nonprivate text **“Reply with exactly: OK”**. It used `gemini-3.5-flash-lite`, SDK 2.29.0, a 30-second timeout, 128 maximum output tokens, one request and zero retries. No image, PDF, extracted source text, response schema, tools or alternate model was sent. This diagnostic does not use or weaken the visual-proposal/source-authorization contracts; it generates no visual or engineering evidence.

**PASS: HTTP 200; visible response exactly “OK”.** Elapsed provider operation: **1.458494 seconds**. Reported usage: six input tokens, one output token, seven total tokens; thinking-token count unavailable. No monetary cost inferred. This establishes that this account/key/model can perform this minimal text inference. It does not establish image-input acceptance, structured-output acceptance, general quota availability or the cause of the earlier HTTP 400.

The diagnostic was executed with explicitly approved network access outside the restricted sandbox. The preceding image attempt ran under restricted execution and encountered ConnectError; sandbox networking is therefore a plausible explanation for that connection failure, but differing requests/execution conditions do not prove it. No image request was repeated. The historical HTTP 400 remains a separate observed provider rejection.

Local files: `outputs/evaluations/phase3b_synthetic_20261011_02/text_responsiveness_01/authorization.json`, `admission.json` and `result.json`. The new text-only admission was durably marked consumed before SDK initialization/transmission. The result retains status, elapsed time, usage and an exact-OK boolean, without persisting arbitrary response text, secrets or request bodies. All earlier image admissions remain consumed and unchanged.

Execution used a temporary diagnostic script, not a change to application code:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/mnt/data2/Documents/FYP/TRACE-C /mnt/data2/Documents/FYP/TRACE-C/projenv/bin/python /tmp/trace_c_text_probe.py
```

An initial invocation without the project import path stopped with ModuleNotFoundError before creating files, admission or SDK client; correcting that local import path did not repeat a transmitted request. Exactly one provider request occurred. Existing application code and its 605-test verification remain unchanged; no full regression rerun was necessary for this standalone operational diagnostic. No commit, push, real-dataset transmission or further inference occurred.

Next recommendation: the model is responsive to text. Any further bounded image/schema investigation still needs separate authorization and a fresh admission, with network permissions established before execution. Text success must not be presented as validation of the visual extraction pipeline.

## 11. Prepared image-only connectivity diagnostic — approval pending

The owner requested preparation of an image-understanding test, with an explicit approval gate before inference. **Image inference: NOT RUN. Provider HTTP status, latency and usage: unavailable. PNG acceptance: NOT VERIFIED.** No new inference admission has been consumed.

Preparation: `outputs/evaluations/phase3b_synthetic_20261011_02/image_only_preparation_01/`. Files: `authorization_draft.json`, `pilot_limits.json`, `request_manifest.json`, `network_preflight.json`. New pilot identity: `synthetic-note-image-only-20261011`. Owner approval, free-tier data-use acceptance and operator confirmation remain false. The existing source-specific CloudAuthorization contract is retained, including exact document, model, selection and crop hashes.

The original registered synthetic PDF and crop were independently revalidated with the existing sample loader, including regenerated pixels. They are the same source and crop cited in section 7: document SHA-256 `ad6640db45649ae503c58a2a85b7d1ef24dd80da21091938932cd0d4935817fe`, page 1, crop `[4,4,96,52]` ROTATED_PAGE_POINTS; PNG SHA-256 `00ff63834dd46e43c693f0699c3bdf16ae7223ebc18fd39fb7de5a4934284825`. Image: 384 × 201, 77,184 pixels, 6,042 bytes. Local visual inspection confirms two readable note lines; their transcription is deliberately excluded from the proposed request.

Proposed transmission: exactly one PNG and this short instruction:

> Transcribe the visible text in this image. Preserve line breaks. Return only the transcription.

Model: `gemini-3.5-flash-lite`; installed SDK 2.29.0. No response_json_schema, full TRACE-C schema, expected answer, OCR token text, human reference, PDF, tools or fallback. Limits: one request, one concurrent call, zero retries, 30-second timeout, 128 output tokens, existing image/response byte limits. Future output: `outputs/evaluations/phase3b_synthetic_20261011_02/live_05_image_only/`, currently absent. The result will retain bounded, secret-checked synthetic transcription, safe status/error metadata, elapsed time and reported usage; it will produce no confirmed evidence.

**Network preflight PASS:** a network-enabled DNS/TCP/TLS connection to the configured Google endpoint succeeded before any admission. This check used no API key and sent no HTTP API request, image or document content. It establishes connectivity at that moment, not a guarantee against a later transport failure. Connectivity and exact source/crop consent must be checked again before durably admitting the approved request. No restricted-sandbox inference will be attempted first.

Readiness: READY to request approval for this single synthetic image-only diagnostic. PNG input and structured output remain unverified; sampled real engineering drawings remain NOT AUTHORIZED. If the image test succeeds, prepare a separate normal-adapter structured-output test without executing it. No second request, real-dataset upload, application modification, commit, push, merge or Phase 4 work is authorized by this preparation.

## 12. Approved image-only inference result and next gate

After explicit owner approval, exactly one image-only request was made with the source/model/crop/instruction in section 11. Source-specific CloudAuthorization, original PDF/crop hashes, regenerated pixels and resource limits were checked; a new DNS/TCP/TLS check passed in network-enabled execution **before** consuming the new admission. The request contained one PNG and the transcription instruction, without expected answers or response schema. No retry or fallback occurred.

**PASS: HTTP 200; provider status RESPONSE_RECEIVED; finish reason STOP.** Latency: **1.647328 seconds**. SDK 2.29.0, model `gemini-3.5-flash-lite`. Reported tokens: **1,123 input, 9 output, 1,132 total**; thinking tokens unavailable. No monetary cost inferred.

Returned transcription, safely retained because this source is the approved synthetic sample:

```text
Minimum 12 in
Unless noted.
```

Independent local inspection of the source-bound PNG: **PASS**, exact wording and line breaks match. The explicit unit and qualification were retained. Expected transcription was not supplied to Gemini. PNG input and visual transcription therefore work for this bounded sample independently of structured JSON output. This does not establish generalized engineering accuracy or explain the earlier HTTP 400.

Artifacts: `outputs/evaluations/phase3b_synthetic_20261011_02/live_05_image_only/`, containing request manifest, consumed admission, safe result, `source_comparison.json` and `LIVE_PILOT_RESULT.md`. The authorization draft remains preserved; a separate approved record was created. All historical artifacts and the original `.env` remain unchanged. This is a standalone REVIEW_REQUIRED diagnostic with zero confirmed evidence added, not a replacement OCR observation. No application source changed; existing 605-test verification remains applicable.

**Separate normal-adapter test PREPARED, NOT EXECUTED:** `structured_preparation_01/authorization_draft.json`, `pilot_limits.json` and `readiness.json`. New pilot `synthetic-note-structured-20261011`, same exact source/PNG/model, normal `LiveGeminiAdapter`, transport `generate-content-3b-3`, JSON MIME type and minimal provider schema with strict local validation. One request maximum, zero retries, 30-second timeout, 1,024 output tokens. Future output: `live_06_structured/`, absent. Owner approval, operator confirmation and free-tier acceptance remain false; no admission consumed. Network must be checked before admission again.

Readiness: **GO to request separate approval for this structured synthetic diagnostic**. Image connectivity is demonstrated, but the normal adapter/schema remains unverified live. Neither text nor image-only success identifies the original invalid field. Real engineering drawings remain NOT AUTHORIZED, and production readiness remains unestablished. No automatic second request, commit, push, merge or Phase 4 work.

## 13. Structured-pilot revalidation — 2026-10-13, approval pending

The prepared `structured_preparation_01` test was inspected again at the owner's request. The existing sample loader verified original PDF identity, source-bound crop geometry, image hash and independently regenerated pixels. Document and PNG hashes match section 7. Model remains `gemini-3.5-flash-lite`, SDK 2.29.0, normal LiveGeminiAdapter and transport `generate-content-3b-3`. The saved minimal provider schema exactly matches the current implementation. Strict local JSON, identity, quantity/unit, citation and coordinate validation remains unchanged; successful interpretations can only become REVIEW_REQUIRED proposals.

Authorization draft and limits match: one bounded synthetic PNG, one request maximum, one concurrent request, zero retries or fallback, 30-second timeout, 60-second total budget, 1,024 output tokens, 16,384 response bytes, 512 MiB worker cap. No expected answer, original PDF or source-token text will be transmitted. Existing draft consent flags are still false; no approved record or live output exists, and no new admission was consumed.

Network preflight PASS in explicitly network-enabled execution: DNS/TCP/TLS connection only, with no credentials, HTTP/API request or image transmission. Connectivity must be checked again immediately before admitting the future request. New additive records: `structured_preparation_01/local_preflight_20261013.json` and `network_preflight_20261013.json`. Earlier preparation and pilot artifacts were not overwritten.

Intended output remains `outputs/evaluations/phase3b_synthetic_20261011_02/live_06_structured/`. **Structured inference NOT RUN; separate owner approval and free-tier data-use acceptance required.** No Oaks source was inspected or prepared during this gate; any subsequent real-sample crop review and cloud transmission retain separate authorization requirements. No application code changed, and no push, merge or Phase 4 work occurred.

## 14. Approved normal-adapter structured test — 2026-10-13

After explicit owner approval, exactly one request ran through the normal LiveGeminiAdapter with the exact source/crop and limits in section 13. A fresh network-enabled DNS/TCP/TLS check passed before admission. Original PDF/crop checks and source-specific authorization passed. No retry, fallback or real drawing transmission occurred.

**Result: INCOMPLETE / PROVIDER_ERROR / OUT_OF_CROP at LOCAL_VALIDATION.** A provider response was received and adapted, and strict JSON processing reached the local bbox check. At least one proposed bbox failed `0 <= x0 < x1 <= 384` or `0 <= y0 < y1 <= 201`. The category can include out-of-bounds or nonpositive/reversed boxes; exact values were not retained, so the specific coordinate error is unknown. No coordinate was clipped, guessed or accepted to bypass validation.

This establishes receipt of structured output in the normal adapter, **not a valid end-to-end structured proposal**. No HTTP 400 was recorded for this attempt. Actual HTTP/provider status, provider usage, returned observation text, bbox values and transformed polygons are **NOT RETAINED**: the successful transport adapter does not retain HTTP status, and the subsequent validation-failure handler discards response metadata/raw observations. Therefore transcription/source comparison and coordinate correctness are **NOT VERIFIED**. This observability limitation must not be filled with assumptions, including an asserted HTTP 200 or provider token count.

Zero proposals and zero confirmed evidence were exported; no REVIEW_REQUIRED proposal exists for this rejected result. Admission `visual-admission-6bc3b0b6f8a5a45e54049bbd` is consumed and preserved. Elapsed attempt/local-validation duration: 4.078192 seconds, not isolated inference latency. Entire wrapper wall time: 7.05 seconds; peak RSS: 107,304 KiB. Independent saved-artifact validation passed. CLI exit 0 reflects safely handled failure, not successful extraction.

Output, exact command and details: `outputs/evaluations/phase3b_synthetic_20261011_02/live_06_structured/LIVE_PILOT_RESULT.md`. Original authorization draft and all previous pilot artifacts remain unchanged; the approved record is separate. No application code changed; existing 605-test offline verification remains applicable. No commit or push.

**Readiness: NOT READY to claim the complete structured pipeline works or advance to real-drawing inference.** Text and image connectivity work; structured output was returned, but coordinate compliance remains unresolved. Next recommended offline work is to preserve safe provider status/usage and bounded rejected-coordinate diagnostics through local validation failures, then assess coordinate instructions without weakening the validator. Any new inference requires separate authorization and a fresh admission. Oaks sample preparation is deferred because the requested fully valid structured-output milestone was not achieved; the documented 4.5% versus 5% dispute remains the prioritized real sample after this issue is reviewed. No real source was opened in this attempt, and no cloud consent is inferred.
