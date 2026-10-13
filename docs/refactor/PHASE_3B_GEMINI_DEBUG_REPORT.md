# Phase 3B — Gemini inference diagnosis and controlled-pilot preparation

Date: 11 October 2026. Branch: `refactor/phase-3b-live-gemini`.
Starting HEAD: `d7845f75c6a51553b95ac63d953518e9457366dd`.
No Gemini API calls were made during the offline diagnosis. A separately authorized follow-up synthetic request is documented in section 9. Public official documentation was read. No Phase 4 or real-dataset cloud work.

## 1. Root-cause findings and evidence

**The original inference root cause cannot be conclusively recovered offline.** The previous adapter/wrapper intentionally discarded SDK exception type, HTTP code, structured status and stage. The saved `TRANSPORT` decision cannot establish whether the image reached Google, a provider rejected it, or an SDK/local error occurred. Reporting a definite schema, quota or network cause would be unsupported.

Historical artifacts, inspected read-only:

- `outputs/evaluations/phase3b_synthetic_20261011_02/live_01/`: `gemini-2.5-flash`, INCOMPLETE / MODEL_UNAVAILABLE, no proposals. The adapter maps HTTP 404 to this code, but the original server message was not retained.
- `.../live_02_3_5_flash_lite/`: INCOMPLETE / PROVIDER_ERROR / TRANSPORT. One consumed admission, zero validated proposals, tracked elapsed 4.32446 s and peak worker RSS 108765184 bytes. Saved decision and checkpoint contain the request manifest but no HTTP status or exception metadata. The generic code is not evidence of a network failure specifically.
- `.../preparation_01/model_3_5_metadata.json`: successful owner-approved GET, model `models/gemini-3.5-flash-lite`, version `3.5-flash-lite-07-2026`, supported actions including `generateContent`, input/output limits 1048576/65536. This proves metadata visibility for that account at that time, not inference permission, quota or billing tier.

Two implementation findings are established:

1. **Diagnostic information loss:** non-key HTTP 400, HTTP 5xx and many SDK/local failures collapsed into TRANSPORT; the worker wrapper then retained only code/retry_after. This is corrected.
2. **Provider-schema portability risk:** the local schema's `text.maxLength=2048` was sent unchanged. Google's currently documented JSON-schema subset lists string enum/format, not maxLength. The installed SDK serializes that keyword verbatim rather than removing it. The provider schema now omits that undocumented keyword; the original local validator still rejects oversized text. This is a compatibility precaution, **not proof that maxLength caused the historical failure**.

| Candidate cause | Evidence and remaining uncertainty |
|---|---|
| Invalid request structure | Installed-SDK offline wire test verifies model path, one PNG, instructions, JSON MIME type, schema and token configuration. Prior provider acceptance unknown. |
| Unsupported schema | Undocumented maxLength removed only from provider schema. Other properties match the documented subset. Live acceptance remains untested. |
| Image serialization | Actual SDK uses inlineData.mime_type and URL-safe base64. Decoded bytes exactly match the locally rendered PNG in offline tests. No arbitrary PNG substitution. |
| Wrong model | Exact 3.5 identifier and generateContent action appear in the saved account metadata. No automatic fallback. |
| SDK compatibility | Installed 2.29.0 imports and actual mocked HTTP serialization/adaptation pass. Does not prove server compatibility. |
| Authentication/authorization | Metadata GET succeeded historically. Future inference-specific rejection remains possible. Source/crop/owner/operator gates remain mandatory. |
| Rate/quota | Historical generic error provides no quota evidence. Future 429 responses preserve status and structured per-minute/day classification. |
| Timeout | Previous result was TRANSPORT, not TIMEOUT or worker-limit exhaustion; no elapsed-time limit violation recorded. Future Read/Connect/Write/Pool timeouts retain category and unknown transmission state. |
| Response parsing/local validation | Historical record retains no successful response/raw body. Cannot rule out SDK decoding or envelope adaptation failure. New telemetry distinguishes HTTP response receipt, adapter stage and local validation. |
| Memory/resources | Recorded RSS was below the 512 MiB limit; no resource-limit state was recorded. This does not exclude other allocation errors. Memory and time failures remain separate. |
| Retries | SDK attempts=1, application LIVE retries=0; installed SDK test asserts one HTTP callback per error, including 429/5xx/timeouts. |
| Source/budget checks | Source-bound request artifact exists, but old wrapper also hid some early source errors. New pre-transmission source diagnostics distinguish them; admission accounting remains durable. |

## 2. SDK/model compatibility and provider schema

SDK: optional pinned `google-genai==2.29.0`, Python 3.12.3. No dependency changes in this task. Provider stays configurable; the new pilot explicitly selects `gemini-3.5-flash-lite`. CLI defaults are preserved; the model is not hardcoded throughout the application.

The installed SDK supports `models.generate_content`, `Part.from_bytes`, `GenerateContentConfig.response_json_schema`, HttpOptions timeout in milliseconds and HttpRetryOptions attempts=1. The local HTTP mock receives POST `/v1beta/models/gemini-3.5-flash-lite:generateContent`, one inline PNG and the expected generation configuration. No tools, file upload, continuation or model switching are enabled.

`provider_response_schema()` makes a fresh deep copy of the original schema and removes only text.maxLength. It retains required properties, additionalProperties=false, nullable literal quantity/unit, category enum and array bounds. The local RESPONSE_SCHEMA and validate_response implementation are unchanged: oversized text, excess fields, invalid JSON, duplicate keys, fabricated citations, malformed/out-of-crop coordinates, unsupported source references and incompatible quantities/conditions remain rejected. Provider-conforming JSON is not visual correctness.

Reviewed official sources (2026-10-11):

- [Structured output subset](https://ai.google.dev/gemini-api/docs/structured-output).
- [Official Python SDK examples](https://googleapis.github.io/python-genai/) — response_json_schema with generate_content.
- [Model capabilities](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite).
- [Free-tier pricing](https://ai.google.dev/gemini-api/docs/pricing) — public tier availability does not establish this project's quota or billing state.

Also inspected local installed SDK models.py, types.py, _transformers.py and _api_client.py. JSON-schema serialization and retry behavior were verified with the actual installed SDK through an in-memory HTTP mock, not inferred solely from documentation.

## 3. Exact changes

Created:

- `src/structural/visual/failure_diagnostics.py` — bounded allowlisted metadata construction/validation.
- `tests/structural/test_visual_diagnostics.py` — 14 new offline diagnostic/installed-SDK regressions, with multiple HTTP cases exercised as subtests.
- `docs/refactor/PHASE_3B_GEMINI_DEBUG_REPORT.md` — this report.

Modified:

- `src/structural/visual/gemini.py` — provider-compatible schema copy, stage tracking, status-only HTTP response hook, safe error categories, exception metadata and transport binding version `generate-content-3b-2`.
- `src/structural/visual/contracts.py` — additive INVALID_REQUEST, PROVIDER_UNAVAILABLE, SDK_CONTRACT and SOURCE_INVALID codes; optional validated diagnostics. SourceFailure remains both ProviderFailure and ValueError, preserving existing direct source-rejection callers.
- `src/structural/visual/providers.py` — preserves only validated failure telemetry across the isolated worker wrapper.
- `src/structural/visual/run_visual.py` — correlated admission IDs, durable diagnostic decisions, local-validation/resource categories, export validation and additive failure-stage counts.
- `tests/structural/test_visual_live.py` — intentional HTTP 500 expectation changes from generic TRANSPORT to PROVIDER_UNAVAILABLE. Source-rejection expectations and engineering assertions are unchanged.

No OCR confidence, independent-reader verification, context assembly, evidence acceptance, canonical schemas, geotechnical/comparison code, benchmarks or reserved data changed. Application changes are confined to structural/visual/. No new dependencies.

## 4. Safe diagnostics and privacy

Optional failure_diagnostics survives worker transport, atomic checkpoints and independent visual_requests.jsonl. It includes provider/model, operation, failure stage, integer HTTP status when observed, allowlisted provider status, bounded exception category, retry_permitted=false, timeout flag, request/response transmission state, elapsed time, source-bound request ID, deterministic pilot/admission ID and allowlisted local-validation category. visual_diagnostics.json adds provider_failure_stages; existing engineering status/abstention flags remain unchanged.

Stages distinguish authorization, source validation, credentials, SDK import, request preparation, SDK initialization, provider call, response adaptation, local response validation and worker limits. HTTP 400 maps to INVALID_REQUEST except structured invalid-key reasons; 401/403 retain AUTHENTICATION, 404 MODEL_UNAVAILABLE, 429 rate/quota, 5xx PROVIDER_UNAVAILABLE. Local serialization errors have SDK_CONTRACT; resource failures remain budget states.

The HTTP hook reads only response.status_code. It never reads headers, URL, query or body. An observed HTTP response proves a request reached a responder; it does not prove successful interpretation. A timeout/transport failure without a response leaves request_transmitted and response_received null. Known failures before provider invocation record false. Worker termination leaves transmission unknown rather than authorizing another request.

No raw SDK messages, stack traces, request/response bodies, prompts, image bytes, URLs, API keys or authorization headers are exported. All field names, categories, statuses, ID formats and scalar types are validated; extra content fields fail closed. Existing SDK worker logging remains disabled. Credentials are loaded only from the existing read-only .env mechanism after consent. No credential value/fingerprint is in this report.

Status-only diagnostics are intentionally limited: a future HTTP 400 establishes provider rejection but may not identify a specific rejected field without additional narrowly scoped diagnostics. Unexpected exception types become OTHER; raw text is never used to guess a cause. Usage and monetary cost are not inferred on failure.

## 5. Automated tests

Baseline: 582 tests passed in 139.649 s. Initial new-test run: 14 passed in 13.815 s.

An initial 102-test focused run exposed two source-exception compatibility errors after instrumentation changed ValueError to ProviderFailure. SourceFailure now preserves both interfaces; existing assertions were retained. One old HTTP 500 assertion was explicitly updated for the requested new diagnostic category. No engineering expectations were weakened.

Final focused suite: **102 tests passed in 80.980 s**, wall 81.84 s, peak RSS 119252 KiB.
Final complete suite: **596 tests passed in 163.978 s**, wall 165.54 s, peak RSS 413228 KiB; no failures or skips. All 582 existing tests and 14 new tests pass with the installed SDK. Runs overlapped locally; timing is not a performance or cloud-latency comparison.

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest tests.structural.test_visual_provider tests.structural.test_visual_live tests.structural.test_visual_diagnostics -q
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

Existing immutable canonical-output snapshots and legacy verification/abstention assertions pass unchanged. Diff review confirms no canonical OCR/evidence code changed.

New tests cover actual SDK request serialization, documented provider subset, unchanged local text bound, safe success adaptation, HTTP 400/401/403/404/429/500/503, structured key/rate/day quota errors, no retries, blocked sockets/fake credentials, timeouts with unknown transmission, malformed HTTP JSON with known response receipt, pre-transmission source rejection, SDK preparation rejection, truncated response adaptation, worker/checkpoint/export diagnostic persistence, malformed JSON/fabricated citations and no proposals, redaction/extra fields and memory-versus-timeout classification.

Existing tests include source/crop geometry and all rotations, durable admission limits, interruption/resume, legacy pipeline compatibility, unchanged canonical confirmed/review outputs and strict abstention. Optional actual-SDK tests skip only if the optional SDK is absent; it is installed in this environment. No automated test calls Gemini.

Logs/resource measurements: `/tmp/trace_c_debug_baseline.*`, `/tmp/trace_c_debug_new.log`, `/tmp/trace_c_debug_focused2.*`, `/tmp/trace_c_debug_full.*`. Expected negative CLI tests print sanitized operation failures; those messages are not test failures.

## 6. Checkpoints and preserved artifacts

Original PDFs, synthetic registration, previous live/mock outputs and consumed pilot ledgers are preserved. Existing code/schema/SDK/config/source/crop bindings reject reuse after these adapter-rule changes; transport binding advances to version 2. Old artifacts are historical evidence, not silently relabeled as new-rule results. Source rejection still aborts before client initialization. No admission was deleted/reset or inferred safe to repeat.

The new debug pilot has a new identity and an unapproved consent draft. It is not a workaround for the consumed old pilot; fresh owner approval is required. Proposal-only states and independent verification remain unchanged, and standalone diagnostic execution never claims OCR verification succeeded.

## 7. Proposed next live request

Local preparation directory: `outputs/evaluations/phase3b_synthetic_20261011_02/debug_preparation_01/`. Files: pilot_limits.json, cloud_authorization_draft.json and proposed_request.json. No approved consent file or live output has been created.

- Provider/model: Gemini / gemini-3.5-flash-lite; metadata version 3.5-flash-lite-07-2026.
- New pilot: synthetic-note-debug-one-request-20261011.
- Same synthetic PDF, document ID ad6640db45649ae5.
- PDF SHA-256: ad6640db45649ae503c58a2a85b7d1ef24dd80da21091938932cd0d4935817fe.
- Page 1, rotation 0, 200 × 120 point page; crop [4,4,96,52] ROTATED_PAGE_POINTS.
- Selection ID: visual-selection-c9c2fc95423a5ecbc568fc60.
- Crop PNG SHA-256: 00ff63834dd46e43c693f0699c3bdf16ae7223ebc18fd39fb7de5a4934284825.
- Image: 384 × 201 = 77184 pixels, 6042 bytes; original PDF crop independently regenerated and validated locally.
- Visible synthetic content: Minimum 12 in / Unless noted. Task NOTE.
- Transmission: one bounded synthetic PNG plus existing system/task instructions and local pixel dimensions. No full PDF, real project, OCR observations, human reference or path.
- Budget: one request total/run/document/page/region/minute; concurrency one; retries zero; request timeout 30 s; optional processing budget 60 s; memory 512 MiB; image cap 1000000 pixels / 2000000 bytes; output cap 1024 tokens / 16384 JSON bytes.
- Input limit 4096 is the existing text-byte proxy, not an exact image-token or monetary cost guarantee. Output tokens may include thinking; truncation remains a safe failure, not evidence.
- Proposed destination: `outputs/evaluations/phase3b_synthetic_20261011_02/live_03_debug_3_5_flash_lite/`.
- Expected independent files: visual_requests.jsonl, visual_proposals.jsonl, visual_diagnostics.json, visual_summary.json, local crop cache/checkpoints and optional human-review report. No canonical evidence writes.

The draft leaves owner_approved, free_tier_data_use_accepted and operator_confirmed false. An approved file may be created only after this gate; the CLI supplies explicit operator confirmation independently.

After owner approval only, the proposed command is:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m src.structural.visual.run_sample run \
  --workspace . \
  --sample outputs/evaluations/phase3b_synthetic_20261011_02/registered/sample.json \
  --output outputs/evaluations/phase3b_synthetic_20261011_02/live_03_debug_3_5_flash_lite \
  --mode LIVE --model gemini-3.5-flash-lite \
  --limits outputs/evaluations/phase3b_synthetic_20261011_02/debug_preparation_01/pilot_limits.json \
  --authorization outputs/evaluations/phase3b_synthetic_20261011_02/debug_preparation_01/cloud_authorization_approved.json \
  --confirm-live
```

**NOT EXECUTED.** The file referenced as approved does not exist yet. The proposed request could establish live acceptance of the reduced schema, or distinguish a provider status rejection from SDK/transport/decoding/local-validation failure. Success would validate this one synthetic flow, not prove the precise historical cause or engineering accuracy.

## 8. Remaining uncertainty and readiness

**READY for one separately owner-approved synthetic inference; final automated verification passed.** NOT READY for real-dataset transmission or production claims. Historical failure cause remains unknown; live quota, image/schema acceptance and model visual correctness remain unverified. No paid fallback or automatic alternate model; no further metadata check is required or authorized by this task.

No code is committed or pushed during this diagnosis task. HEAD/main remain unchanged. All application changes and this report remain reviewable in the current feature worktree. The owner's untracked real-world report is preserved (SHA-256 5af9967e242e7d97b656279726eeb429c8691432fc458f8d1db316867f42b378); REFACTOR_PLAN.md is unchanged (SHA-256 21beeb4ad28de81104c532cefd9d176bf479d9c6c4c928a3d9c648caae8498ee). No secrets/private documents/model weights/runtime artifacts are staged. Stop here for owner review and new live approval.


## 9. Separately authorized live follow-up

After the owner approved the prepared request, one fresh synthetic inference was executed with transport version 2 and the reduced provider schema. It failed safely: **HTTP 400 / INVALID_ARGUMENT**, mapped to INVALID_REQUEST, at **PROVIDER_CALL / generateContent**, SDK category ClientError. Both request_transmitted and response_received are true; timeout and retry_permitted are false. Admission `visual-admission-420f6c49b09b5f1a6413f5b7` is consumed. No retries, fallback or additional metadata calls.

Zero proposals or confirmed evidence were generated. Source/crop and export/checkpoint validation passed; the result remains INCOMPLETE. Provider-stage elapsed 2.272764 s; whole CLI wall 5.35 s; process peak RSS 106136 KiB. Usage/cost unavailable. The existing provider_responses_received metric counts accepted interpretation records (zero), while the new failure metadata proves receipt of an HTTP error response.

Output/report: `outputs/evaluations/phase3b_synthetic_20261011_02/live_03_debug_3_5_flash_lite/LIVE_PILOT_RESULT.md`. Exact command matches section 7; an approved consent file was created only after owner approval, preserving the draft and earlier pilots.

**Current readiness: NOT READY for another inference until the HTTP 400 is investigated.** The rejected field remains unknown: raw SDK messages were not retained. Removing maxLength did not resolve this request. The historical generic failure may share this cause but that is not established. Future diagnostics should capture only allowlisted structured field violations, without exposing raw request/response content. No further request is authorized; any additional pilot requires separate approval. Code and automated-test results remain unchanged from the offline diagnosis. No commit, push, merge or real-dataset transmission.
