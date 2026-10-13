# Phase 3B — Optional Gemini transport and source-bound samples

Date: 11 October 2026. Branch: `refactor/phase-3b-live-gemini`.
**Stopped before the first live-request approval gate. No Gemini API requests,
SDK installation, real-dataset opening or external document transmission occurred.**

## A. Executive summary and completion status

The optional transport and bounded PDF sample workflow are implemented. All
interpretations remain separate, unverified proposals. Defaults and the original
structural/OCR/context/evidence pipeline remain unchanged. Registration, source
validation, offline execution, inspection, resume and sample reporting work on
synthetic documents without a complete OCR run.

| Milestone | Status |
|---|---|
| Implementation | Code implemented; optional SDK runtime validation pending installation approval |
| Offline tests | Baseline 547 passed; final 582 passed (35 new) |
| Synthetic mock sample | Completed; one REVIEW_REQUIRED proposal, zero cloud calls |
| Synthetic live inference | NOT RUN — requires separate explicit approval |
| Account model availability | NOT VERIFIED — no model-list/get API request authorized |
| Real-dataset cloud pilot | NOT RUN — no exact dataset/crop cloud consent |
| Production readiness | NOT ESTABLISHED; no engineering accuracy/completeness claim |

Git preflight fetched the remote and verified Phase 3A commit
`70698125aff6219ea59424a6044c3d6aedaab9af` merged through PR #6 at
`84ed54ca5ce01fde87e564aeea3feaa3e9a4d4fd`. Main was safely fast-forwarded to that
merge before this branch was created. No direct main commit or history rewrite.
The only pre-existing worktree change was the authorized, untracked real-world
validation report; it remains unchanged and excluded from the commit.
No applicable AGENTS.md was found in the repository/parent directories.

## B. Architecture and transport

Preserved integration points inspected: structural-only ingestion and document ID;
native/primary/secondary observations; region routing and final/raw ID distinction;
direct PDF clip rendering and ROTATED_PAGE_POINTS transforms; context input/source
bindings; durable Checkpoints; verify_claim and exact confirmed-evidence subset;
Phase 3A request/response contracts, source validation and mandatory-reader gate.

The existing post-extraction CLI remains DISABLED/MOCK. Its Python execution
engine now additionally supports guarded LIVE operation. The independent new
sample CLI supports DISABLED/MOCK/LIVE and does not require full-document extraction.

Data flow: approved local PDF → deterministic padded crop and sample manifest →
independent original-PDF crop validation → exact cloud consent plus operator gate
→ locked durable pilot admission → isolated bounded optional SDK transport → strict
local response validation → independent REVIEW_REQUIRED proposals → human review.

Provider-specific code stays under structural/visual. LiveGeminiAdapter implements
the existing interpret/binding protocol; the original inert GeminiAdapter template
remains a compatibility-only placeholder and is not used as a live wire format.
The SDK is imported only inside an authorized transport worker, after source/crop
validation. Client initialization uses the fixed Gemini Developer API endpoint,
explicit vertexai=false, one inline PNG and task-specific text. No PDF upload,
file API, tools, automatic function calls, continuation loop or model fallback.

Existing Checkpoints and Ledger are extended, not replaced. Pilot-wide accounting
uses the same atomic replace/fsync envelopes with a nonblocking single-writer lock.
Fresh sample result destinations share a pilot budget rather than resetting it.

## C. Exact created/modified files

Created:

- `src/structural/visual/authorization.py` — exact crop consent, conservative pilot
  limits and narrow existing .env credential loading.
- `src/structural/visual/gemini.py` — lazy optional SDK transport, task prompts,
  safe error classification and bounded response/usage adaptation.
- `src/structural/visual/pilots.py` — single-writer durable pilot checkpoint scope.
- `src/structural/visual/samples.py` — PDF-bound registration, independent crop
  revalidation, standalone execution, inspection and compact reports.
- `src/structural/visual/run_sample.py` — explicit opt-in demo CLI and consent drafts.
- `requirements-vision.txt` — optional SDK declaration; not installed automatically.
- `tests/structural/test_visual_live.py` — 35 synthetic/fake-SDK/HTTP regressions.
- `docs/instructions/visual_samples.md` — operator workflow and safety contracts.
- `docs/refactor/PHASE_3B_REPORT.md` — this report.

Modified:

- `src/structural/visual/contracts.py` — additive safe provider error codes.
- `src/structural/visual/requests.py` — exact LIVE selection/crop consent gates.
- `src/structural/visual/run_visual.py` — guarded LIVE dispatch, durable shared
  admissions, validated provider telemetry, resume and standalone diagnostic states.
- `docs/instructions/structural_only_extraction.md` — link to the optional workflow.
- `README.md` — current provider status and approval boundaries.

No existing application source outside visual/, old tests, geotechnical/comparison,
OCR backend/threshold, evidence policy, frozen references or reserved inputs changed.
The plan, previous reports and original owner .env are preserved. No SDK/dependency
was installed. Intermediate PDFs/images/JSON/logs remain ignored or under /tmp.

## D. Model, SDK/API and compatibility

Optional pin: **google-genai==2.29.0**, Google's 7 October 2026 release,
Apache-2.0 license, Python >=3.10. Local Python 3.12.3 is compatible. Installed
pydantic 2.13.5, httpx 0.28.1, anyio 4.15.1, requests 2.34.2 and typing-extensions
4.16.0 satisfy its published ranges. google-auth, websockets, tenacity, distro and
sniffio are absent and would be additional dependencies. No installation or resolver
simulation occurred, so a fully resolved environment is not claimed.

Reviewed official guides and the pinned release's source contracts:

- [Getting started](https://ai.google.dev/gemini-api/docs/get-started),
  [API keys](https://ai.google.dev/gemini-api/docs/api-key),
  [image understanding](https://ai.google.dev/gemini-api/docs/image-understanding),
  [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output).
- [SDK release](https://github.com/googleapis/python-genai/releases/tag/v2.29.0),
  [SDK types](https://github.com/googleapis/python-genai/blob/v2.29.0/google/genai/types.py),
  [SDK models](https://github.com/googleapis/python-genai/blob/v2.29.0/google/genai/models.py).
- [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits),
  [pricing/data use](https://ai.google.dev/gemini-api/docs/pricing),
  [Gemini 2.5 Flash availability](https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash).

Transport uses models.generate_content, Part.from_bytes and GenerateContentConfig
with response_mime_type=application/json and response_json_schema, rather than the
Phase 3A illustrative Interactions template. Current general guides emphasize
Interactions; the pinned SDK still supports this generate-content interface.
A main-branch README example exposed an automatic_continuation field absent from
the pinned release; that field was removed after checking the actual release types.
The pinned models implementation has no automatic continuation loop. HttpRetryOptions
attempts=1 explicitly disables the SDK's otherwise configurable/default retries.
Fake SDK tests cannot substitute for testing the installed SDK's actual serialization.

Requested initial model: **gemini-2.5-flash**, configurable, never auto-switched.
Google currently restricts 2.5 access to projects with prior usage. Account availability
must be established before an approved inference, either by owner confirmation in
AI Studio or a separately authorized metadata-only API check. Neither happened here.
No free-tier availability, exact quota or monetary cost is assumed.

## E. Sample workflow and commands

See [visual_samples.md](../instructions/visual_samples.md) for full registration,
view, prepare, authorization-template, run, inspect, validate, report and resume
commands. `run --mode DISABLED` returns before source/credential/provider loading.
`run --mode MOCK` works without a key/SDK. A default mock intentionally returns
empty UNSUPPORTED observations; injected synthetic fixtures exercise real contracts.

Local registration requires --local-source-approved and independently selected
page/crop/task/reason. It exports sample.json with PDF ID/SHA, original page extent,
rotation/frame, requested and padded crop bounds, render/image hashes, selection
identity and optional separate human reference. No arbitrary PNG entry is supported.
The independently supplied --workspace (default current directory) must match the
registered workspace; a rehashed sample cannot redirect credential reads or accounting.

Reserved test_data paths are blocked before opening. Hash-protected holdouts require
an explicit local exposed-regression flag and an existing source-checked exposed
structural listing. This never establishes cloud consent. No real dataset was opened.

LIVE additionally needs --authorization, --confirm-live and a matching model.
Cloud templates have owner_approved=false and free_tier_data_use_accepted=false;
the owner must explicitly approve both. Setting GEMINI_API_KEY never enables LIVE.

## F. Authorization and privacy

**GEMINI_API_KEY detected: YES.** The availability check loaded only the existing
workspace .env variable and printed no value. .env is already ignored and untracked;
no modification or new credential file. No python-dotenv exists, so a small stdlib
loader accepts ordinary quoted/unquoted key values and comments without expansion,
execution, unrelated-file searching or importing other variables.

Cloud consent binds exact document ID/SHA, Gemini provider, model, bounded-image
scope, exact selection IDs and PNG hashes, approved limits and unique pilot identity.
Owner approval, free-tier data-use acceptance and separate operator confirmation
are mandatory. Guards run before SDK import, client initialization or image encoding;
the transport repeats authorization and source validation inside its worker.

Only one bounded PNG plus task instructions is transmitted. Full PDFs, source paths,
original document identity and human references are not provider input. Bounded token
ID/text pairs are opt-in under an additional consent field; standalone samples have
no OCR tokens. Document content is untrusted data, not actionable model instructions.
No tools or external URL fetching is requested. SDK worker logging is disabled,
transport exceptions export fixed codes and accidental key echoes are rejected.
No API key, prompt, image bytes or arbitrary SDK error payload enters checkpoints.

Local PNGs and proposal text remain sensitive artifacts. SHA bindings and owner
consent records are integrity/operational controls, not cryptographic signatures or
protection against an owner deliberately rewriting all authoritative inputs/accounting.
Google free-tier data-use suitability requires owner review for each real source.

## G. Source/crop/coordinate validation

The existing direct renderer supplies original page dimensions, rotation, clip bounds,
pixel origin, DPI, renderer identity and crop hash. All proposed boxes are finite,
inside the raster/page and mapped back to ROTATED_PAGE_POINTS. All four rotations
have controlled round-trip tests. Source document IDs are independently reconstructed
through existing StructuralInput ingestion, not accepted from model/sample assertions.

Sample validation checks manifest integrity and source/image/configuration hashes,
then independently re-renders the actual PDF clip in a fresh temporary directory.
A blank replacement PNG with recomputed manifest hashes is rejected. Changing
workspace, PDF, page, geometry, source identity or artifacts cannot silently pass.
Source tokens are immutable and locally attached; nonexistent or mismatched references
and unsupported schema fields fail existing Phase 3A validation.

Response schema is unchanged. It accepts only bounded observations with exact text,
local boxes/category, nullable literal quantity/unit, real token/header IDs, visible
conditions and uncertainty. Coordinate/JSON validity does not establish visual truth.
Literal quantity/unit checks reject inconsistent fields, not hallucinations already
included in proposed text. Unsupported header/condition meaning requires review.
Conflicting same-box readings retain competing review reasons. No proposed object
has a confirmed-evidence path, even if it agrees with an OCR model.

## H. Budgets, quota, resume and scheduling

Initial pilot defaults: three admissions per pilot/run/document/page, one per region,
three per rolling minute, one concurrent request, zero retries, one PNG per call,
1,000,000 pixels, 2,000,000 image bytes, 16,384 returned JSON bytes, 32 observations,
4096 text-byte input admission proxy, 1024 configured output tokens, 30-second worker
deadline, 120-second optional execution allowance and 512 MiB memory admission.
Limits are configurable under the consent ceiling; LIVE request count and zero-retry
constraints cannot be enlarged by flags. SDK retries/function calls are disabled.

Pilot admissions are atomically committed before rendering/inference, using existing
Checkpoints. Authentication/quota latches persist across fresh outputs. Source, crop,
sample, model, SDK, prompt/rules/schema/configuration/consent bindings govern reuse.
Completed compatible responses are revalidated/reconstructed without repeat inference.
Interrupted unknown in-flight admissions remain consumed; a one-attempt region cannot
silently retry. A new pilot requires fresh owner approval, not deletion of accounting.

Usage records retain provider-reported input/output/total/thinking counts when available,
elapsed time and null monetary cost. cloud_requests is explicitly a **pilot-wide
admitted upper bound**, since pre-transmission rendering may fail. Provider response
counts describe surviving validated records, including reused records, not fresh HTTP
calls. No exact image-token or cost guarantee is made. Validation/fsync/export overhead
adds time outside worker deadlines; this is not an OS hard whole-CLI deadline.

Structured 400 key errors, 401/403, 404 model unavailability, 429 quota/rate signals,
timeouts, transport failures, safety rejection, malformed/truncated/schema-invalid
responses and missing SDK have separate safe codes. Structured per-minute/day quota
IDs distinguish rate versus quota where supplied; ambiguous RESOURCE_EXHAUSTED is
conservatively treated as quota unavailable. No automatic retry in the live pilot.

Full-run optional investigations retain the mandatory independent-reader gate and
separate budget. Standalone diagnostic samples explicitly do not claim OCR verification,
consume no shared OCR RunBudget, and only produce REVIEW_REQUIRED/UNSUPPORTED or
failure decisions. No scheduler redesign or threshold/abstention relaxation.

## I. Automated testing and compatibility

Baseline command: PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover
-s tests -v. **547 passed in 115.073 s**, wall 116.32 s, peak RSS 390516 KiB.

Focused provider pass: **84 passed in 51.589 s** (53 existing + 31 new at that point).
An expanded full pass: **581 passed in 140.167 s**, before the final independently
supplied workspace guard. Final release: **582 tests passed in 136.819 seconds**,
wall **138.12 seconds**, peak RSS **390464 KiB**, exit 0, no failures or skips.
Command: `PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -v -o /tmp/trace_c_3b_release.time
projenv/bin/python -m unittest discover -s tests -q` (log redirected to
/tmp/trace_c_3b_release.log). This includes all 547 existing tests and 35 new tests.

New coverage includes missing credentials/SDK, default-disabled and existing mocks;
source/provider/model/crop/owner/operator/free-tier consent; HTTP MockTransport and
fake SDK response adaptation; one-image/no-retry request shape; source/image tampering;
four rotations; malformed/oversized/safety/truncated/contradictory/invalid-reference
outputs; quota/auth/rate/transport/timeout classification; pilot lock and persistent
admissions; interruption/resume; sample workspace redirection and rehashed PNG attacks;
source-bound standalone mock execution/reporting; separate references; and unchanged
confirmed evidence. New tests block socket creation/connection and use fake credentials.

Existing Phase 3A tests retain byte snapshots of every canonical synthetic structural/
context output before/after independent visual export, including confirmed/review/raw
artifacts. They pass unchanged. Existing OCR/tile/seam/context/resume/legacy/paired
tests remain in the full suite. Only visual-package application source differs from main.

Early focused tests found a tuple/JSON-list return mismatch, corrected with stable JSON
serialization. Another run rejected checkpoints because code was edited while its resume
tests were executing; the rerun held application code fixed and passed. Release-source
review corrected the unsupported main-branch SDK field before final verification.
No old expected results were changed or failed test bypassed.

Logs/timers: /tmp/trace_c_3b_baseline.*, /tmp/trace_c_3b_focused3.log,
/tmp/trace_c_3b_final.*, /tmp/trace_c_3b_release.*. No cloud network calls in these tests.

## J. Mock results and proposed synthetic pilot

Final local sample root: `outputs/evaluations/phase3b_synthetic_20261011_02/`.
Earlier prototype root 01 remains preserved; its code-bound exports are not reinterpreted
as final after the workspace guard. Root 02 was regenerated with final application code.

The synthetic one-page, 200 × 120-point PDF displays **Minimum 12 in / Unless noted.**
Independent local image inspection confirms those two visible lines and the crop's
legibility. This is a source check, not a Gemini/OCR recognition measurement.
A supplied mock fixture proposes that exact wording with quantity 12, explicit unit in
and condition Unless noted.; state REVIEW_REQUIRED with a visual anchor, no fabricated
OCR citation and no confirmed evidence. Source interpretation remains NOT_VERIFIED
in the automatic report until human review; no accuracy metric from a supplied fixture.

Measured registration/mock/export/inspection/report duration: **3.6626 s**;
whole measurement process 4.94 s, peak RSS 66644 KiB. It overlapped suite execution;
descriptive local timing, not a Gemini latency or comparative performance claim.
One mock admission, one proposal, zero cloud requests, no OCR calls.

Exact proposed first live sample (still NOT AUTHORIZED):

- PDF: outputs/evaluations/phase3b_synthetic_20261011_02/synthetic_note.pdf.
- Document ID: ad6640db45649ae5.
- SHA-256: ad6640db45649ae503c58a2a85b7d1ef24dd80da21091938932cd0d4935817fe.
- Page 1, rotation 0, crop [4,4,96,52] original displayed points, NOTE task.
- Selection: visual-selection-c9c2fc95423a5ecbc568fc60.
- PNG SHA-256: 00ff63834dd46e43c693f0699c3bdf16ae7223ebc18fd39fb7de5a4934284825.
- PNG: 384 × 201 = 77184 pixels; 6042 bytes. No private engineering source.
- Intended model: gemini-2.5-flash, subject to independently confirmed account access.
- Requested synthetic inference: one request, one PNG plus instructions, zero retries;
  no PDF, source text metadata, OCR tokens, human reference or real-dataset content.
- Expected fresh result destination: outputs/evaluations/phase3b_synthetic_20261011_02/live_01/;
  visual_requests.jsonl, visual_proposals.jsonl, visual_diagnostics.json,
  visual_summary.json, checkpoints/, crop_cache/ and an optional sample_results.md.

No live consent file has been approved or live destination created. SDK installation,
account/model/free-tier confirmation and the first synthetic request need owner approval.

## K. Actual sample correctness/failures

Synthetic live correctness: **NOT RUN**. Real engineering crop pilot: **NOT RUN**.
Provider latency, real usage, model recognition, hallucination rate and real table/
qualification interpretation are unmeasured. Synthetic mock tests validate contracts
and safe abstention, not engineering recognition. No real dataset is cloud-approved.

## L. Remaining limitations and later recommendations

1. Install the optional pinned SDK only after approval, resolve/check the environment,
   test its actual serialization offline and establish account/model access before
   synthetic live evaluation. No SDK/real transport claim based on mocks alone.
2. Perform exactly the approved bounded synthetic inference, inspect its complete
   response and independently review the visible qualifications and coordinates.
   Stop on auth/model/quota failure; no fallback or automatic model switching.
3. Obtain separate exact source/crop/free-tier consent before real samples. Include
   a deliberately ambiguous sample and compare readings with independent human
   inspection. Coordinate/schema validity alone cannot reject plausible hallucinations.
4. Source samples currently carry no imported authoritative OCR tokens. Full-run
   post-extraction investigations preserve existing observations and verification gates;
   adding independently validated saved-token sample inputs can be a later approved
   improvement. Header/footnote/leader interpretations remain tentative.
5. Pilot locking/accounting is local, not distributed/account-wide quota enforcement.
   SDK/image tokenization and monetary cost are not exact local admission guarantees.
   Unknown in-flight results cannot safely be repeated with the zero-retry policy.
6. Existing vector localization, multiple raster bindings, table topology and secondary
   OCR scheduling limitations remain unchanged. This phase does not recover facts or
   establish production readiness by adding visual proposal counts.

**CONDITIONAL GO for an owner-approved synthetic live pilot after SDK and account
validation; NO-GO for automatic real-dataset processing or visual-confirmed evidence.**
Phase 4 is not implemented or authorized. Its design should wait for reviewed live
sample results and an independently source-validated precision/abstention assessment.

PR preparation is local only. No push, merge or later phase. The owner's untracked
real-world report stays untouched (SHA-256
5af9967e242e7d97b656279726eeb429c8691432fc458f8d1db316867f42b378).

## Subsequent authorized connectivity tests — 2026-10-11

The installed SDK is now 2.29.0. Separate owner-approved diagnostics established
`gemini-3.5-flash-lite` text responsiveness (HTTP 200, exactly OK, 1.458494 s) and
bounded PNG understanding without a JSON schema (HTTP 200, STOP, 1.647328 s).
The latter returned `Minimum 12 in` / `Unless noted.` exactly as visible in the
source-bound synthetic crop, retaining its unit, qualification and line break.
No expected answer was transmitted. Reported image-test tokens: 1,123 input,
9 output, 1,132 total. Exactly one image request, zero retries, no confirmed
evidence added. Original source/crop authorization and network preflight passed.

Results: `outputs/evaluations/phase3b_synthetic_20261011_02/live_05_image_only/`.
Full chronology, safe diagnostic details and source citations are in
[PHASE_3B_HTTP400_FIX_REPORT.md](PHASE_3B_HTTP400_FIX_REPORT.md), sections 10–12.
All earlier consumed admissions and original `.env` remain preserved.

Structured output is still **NOT VERIFIED**: an earlier request received HTTP
400 INVALID_ARGUMENT without a retained rejected-field detail, and a subsequent
restricted-network attempt failed with ConnectError. A fresh normal-adapter
synthetic structured test is prepared, not authorized or executed. Existing
offline regression verification: 605 tests passed. No application code changed
for these operational tests. No production-readiness claim; real engineering
datasets require separate exact cloud consent. No push, merge or Phase 4 work.

### Authorized structured pilot follow-up — 2026-10-13

One normal LiveGeminiAdapter request received structured output, then failed
strict local validation with **OUT_OF_CROP**. Zero proposals or confirmed evidence;
no retry or fallback. The response reached JSON/bbox validation, but rejected
coordinates and text were not retained. HTTP/provider status and usage were also
lost by the local failure handler; they must not be inferred. Attempt duration
4.078192 seconds; wrapper wall time 7.05 seconds; peak RSS 107,304 KiB. Saved
failure artifacts validate, and the fresh admission remains consumed.

Details: [HTTP 400 follow-up report](PHASE_3B_HTTP400_FIX_REPORT.md), section 14,
and `outputs/evaluations/phase3b_synthetic_20261011_02/live_06_structured/LIVE_PILOT_RESULT.md`.
Structured-output receipt is demonstrated, but a fully valid structured proposal
is not. Real-drawing evaluation is deferred pending review of coordinate compliance
and safe failure observability; no Oaks content was transmitted or inspected.
No application code changed or additional inference occurred.

### Coordinate-contract debugging — 2026-10-13

The new [coordinate-fix report](PHASE_3B_COORDINATE_FIX_REPORT.md) documents explicit
dynamic PNG pixel XYXY instructions and safe validation-failure preservation.
Baseline 605 tests passed; final focused 134 and complete 628 tests passed.
One newly owner-authorized normal-adapter request observed HTTP 200 / STOP,
then rejected box `[296,296,648,424]` for a 384 × 201 PNG. Provider time 1.793215 s;
reported usage 1,496 input / 220 output / 1,716 total tokens. Exact rejected box,
index, status/usage and local/provider timing now survive diagnostics. No clipping,
swapping or guessed normalization; zero proposals and confirmed evidence, zero retries.
The diagnostic gap is fixed, but live coordinate compliance remains unresolved.
Earlier artifacts/admissions and `.env` are unchanged; real-dataset evaluation is
deferred. No further inference, push, merge or Phase 4.

## Normalized-coordinate follow-up — 2026-10-13

See [PHASE_3B_NORMALIZED_COORDINATES_REPORT.md](PHASE_3B_NORMALIZED_COORDINATES_REPORT.md).
The explicit `gemini-normalized-yxyx-1000-v1` contract converts reported YXYX
coordinates to canonical pixels before the unchanged strict local validator.
All 658 regression tests passed (628 previous + 30 new). One separately authorized
fresh synthetic request observed HTTP 200 / STOP and produced two REVIEW_REQUIRED
proposals: `Minimum 12 in` and `Unless noted.` Independent crop/overlay review and
bounded dark-ink enclosure checks passed for both boxes. Provider time 9.287342 s;
reported usage 1,522 input / 259 output / 1,781 total tokens. Zero retries and
confirmed evidence. Historical boxes and admissions remain unchanged. This is
synthetic transcription/localization evidence only; condition applicability,
real engineering samples and production readiness remain unvalidated. No further
cloud request, Oaks transmission, push, merge or Phase 4 occurred.
