# Phase 3A — Gemini multimodal provider architecture

Local implementation: 11 October 2026. Dedicated branch:
`refactor/phase-3a-gemini-provider`. **No Gemini inference, SDK installation,
credential use, document upload or Phase 3B implementation occurred.**

## A. Implementation summary and baseline

Fetched remote state and verified stabilization commit
`00c8005d769ff30b90f6af5f08593c726a960348` is an ancestor of `origin/main`.
PR #5 merged it at `a71c61985f40ca26530363efb261a7d4f4206433`.
Local main was fast-forwarded to that merge; this feature branch starts there.
No commits were made directly to main and no published history was rewritten.

The only pre-existing worktree change was the owner-authorized untracked
`docs/refactor/PHASE_2C_REAL_WORLD_VALIDATION.md`. It remains untracked and unchanged,
SHA-256 `5af9967e242e7d97b656279726eeb429c8691432fc458f8d1db316867f42b378`.
The plan, previous phase reports and frozen references are preserved.
No applicable AGENTS.md was found in the checkout or its parent directories.

Baseline command: `PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q`.
**494 tests passed in 83.365 seconds**, Python 3.12.3.

The implementation adds an independent, optional post-extraction provider path.
It can select bounded source-linked investigations, prepare local crops, execute
offline test doubles, reject unsafe response structures and retain proposals for
review. The Gemini adapter is deliberately inert: it implements the provider
interface and exposes a content-free request template, with no client or transport.
Its inference method always returns a fixed LIVE_UNAVAILABLE failure.

## B. Architecture and integration audit

Contracts inspected before implementation: existing native/OCR observations and
`ROTATED_PAGE_POINTS`; immutable final token provenance; independent reader
comparison; routed plan/outcome envelopes; direct-region rendering; tile/seam
checkpoints; context source/layout bindings; literal grounding and confirmed-evidence
subset validation; structural-only CLI and diagnostic export.

Integration points and compatibility requirements:

| Existing boundary | Use in Phase 3A |
|---|---|
| `structural.run_context.prepare_context` | Validate completed structural-only source/evidence inputs; preserve source and code bindings |
| `structural.run_context.validate_context` | Validate optional context before selecting note investigations |
| `structural.processing.read_artifact` | Consume validated routing plans; never trust raw route token IDs as final IDs |
| `ocr.rendering.render_pdf_region` | Direct bounded 300-DPI clips, original page dimensions and invertible transforms |
| `structural.resources.bounded_call` | Existing sequential supervised render/mock workers, deadline and memory enforcement |
| `ocr.checkpoints.Checkpoints` | Existing durable atomic envelopes, runtime/code integrity and resume namespace |
| `evidence.*` and `pipeline.run_structural` | Preserved without edits; no proposal-to-confirmation hook |

Data flow: validated completed structural run → optional validated routing/context
plus authoritative final observations → deterministic investigation selection →
source-specific authorization and completed-verification gate → local bounded
render → mock provider → strict JSON/coordinate/reference validation → separate
proposal and diagnostic sidecars. Every proposal remains unverified.

The explicit integration is a separate structural-only post-extraction command,
not an automatically invoked extension of the legacy extraction CLI:

```bash
projenv/bin/python -m src.structural.visual.run_visual \
  --run outputs/my_project_structural --workspace . \
  --output outputs/my_project_visual_mock --mode MOCK \
  --authorization /path/to/local-mock-authorization.json
```

Default mode is DISABLED, returning before source loading or provider construction.
The CLI accepts only DISABLED/MOCK. Python LIVE requests remain blocked even with
source-specific cloud approval and a fake key. Routing and context are optional:
their available outputs provide table/annotation/note selections; unresolved
primary OCR can independently provide localized investigations.

## C. Exact file changes

Created:

- `src/structural/visual/__init__.py` — optional package boundary.
- `src/structural/visual/contracts.py` — typed configuration, authorization,
  requests/selections, modes, states and fixed provider failure codes.
- `src/structural/visual/providers.py` — protocol, offline mock, inert Gemini
  adapter, versioned instruction and network-blocked worker factory.
- `src/structural/visual/requests.py` — deterministic bounded rendering,
  source/observation/crop integrity and coordinate checks.
- `src/structural/visual/validation.py` — strict response contract, reference and
  geometry validation, independent proposal serialization.
- `src/structural/visual/run_visual.py` — selection, authorization/budget gates,
  durable execution/resume, standalone export and artifact validation.
- `tests/structural/test_visual_provider.py` — synthetic/mock regressions.
- `docs/refactor/PHASE_3A_REPORT.md` — this report.

Modified documentation only:

- `README.md` — Phase 3A status and operating links; prior merge status corrected.
- `docs/instructions/structural_only_extraction.md` — opt-in command,
  authorization, artifacts, resume and interpretation boundaries.
- `docs/instructions/ocr_development_plan.md` — architecture and phase boundary.

No existing application source or tests, dependencies, OCR readers, thresholds,
verification policies, geotechnical extraction, comparison, benchmark answers or
reserved documents changed. Generated crops/logs/checkpoints are temporary local
test artifacts, not committed. Phase 3A did not open the real development PDF.

## D. Provider API contract

`VisualProvider.interpret(request, attempt, limits)` and `binding()` are the small
provider boundary. The offline mock returns structured synthetic response text;
the default fixture returns an empty observations array. It performs no recognition.
The Gemini interface has no HTTP method or SDK dependency.

Requests bind a locally attached source document/hash/page/frame/rotation/extent,
selection ID/reason/task, crop ID/hash, full render metadata and transform, final
source-observation digest, provider/model, configuration and prompt version.
Tasks are OCR_DISAGREEMENT, TABLE, NOTE and ANNOTATION. Outside-crop content is UNKNOWN.

Response JSON has exactly one top-level field, `observations`. Each observation
requires exactly: `text`, `bbox_px`, `category`, nullable `quantity` and `unit`,
`token_ids`, `header_token_ids`, `conditions`, and Boolean `uncertain`.
Categories are TEXT/TABLE_CELL/NOTE/ANNOTATION. Extra fields, model-supplied source
identities, duplicate JSON keys, nonfinite values and malformed/oversized structures
are rejected. The schema is supplied in the inert Gemini template and independently
enforced locally. No model response assigns an authoritative request/source identity.

Valid observations are REVIEW_REQUIRED with VISUAL_PROPOSAL_ONLY,
comparison_ready=false and engineering_verified=false. Empty responses are
UNSUPPORTED. Other decisions distinguish NOT_AUTHORIZED, DEFERRED, PROVIDER_ERROR,
BUDGET_EXHAUSTED and DISABLED. Authentication, quota, rate limit, timeout, transport,
schema, source binding, local resource exhaustion and blocked-network failures have
separate reasons. PROPOSED is reserved; no supported/confirmed engineering state exists.

Current official documentation was consulted, not called as an inference service:

- [Google structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)
  documents JSON Schema response constraints and Interactions REST examples.
- [Google image understanding](https://ai.google.dev/gemini-api/docs/image-understanding)
  documents inline base64 image parts. The template uses that shape with `data: null`;
  no image is encoded or submitted by the Gemini adapter.
- [Google rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
  documents account/model-dependent project limits. No assumed free model or
  guaranteed quota is hardcoded.

The API-reference page fetch timed out; the successful official guides supplied the
architecture references. The content-free template is non-executable and not a
live-tested wire contract. SDK/endpoint selection and validation remain Phase 3B work.
The plan's optional SDK is unnecessary for this mock-only phase; none was added.

## E. Authorization and privacy

Authorization binds document ID and SHA-256, provider, explicit external-transmission
decision, BOUNDED_IMAGE_CROPS_ONLY scope and approved limits. Local MOCK requires
external_transmission=false. Future LIVE requires true, then still fails the Phase
3A LIVE_UNAVAILABLE gate. Local OCR/holdout flags never supply cloud consent.
Wrong document/hash/provider/scope or enlarged limits produce NOT_AUTHORIZED before
rendering, image encoding or provider initialization.

GEMINI_API_KEY is only supported through a Boolean availability check; its value is
not used, returned, placed in configuration or persisted. No credential files are
searched and keys are not CLI arguments. Fake/no credentials are used in tests.
Provider errors export fixed codes rather than exception messages. No SDK, client,
credential headers, image encoder or network transport exists in the Gemini adapter.

The mock worker blocks Python socket connection APIs before interpretation. Only
the built-in mock provider/test subclasses are admitted. This is an accidental-call
guard, not an OS security sandbox for arbitrary hostile Python/native extensions.
Zero provider network requests occurred. Browsing public API documentation and
fetching Git refs are separate, authorized preflight/documentation operations.

No full provider prompt or image bytes are stored in JSON sidecars. Local crop PNGs
are retained in the independent runtime cache for source integrity/resumption,
under explicit local crop scope; they remain sensitive and must stay ignored.
Proposals retain exact proposed text and referenced source citations as required;
they should receive the same local access controls as OCR artifacts.

## F. Source grounding and checkpoint integrity

Source PDF hash, actual displayed page size/rotation and crop bounds are checked
before rendering. Referenced final observations must have matching document/hash/
page/frame, reader/model provenance and fully visible polygons within the crop.
Padding is deterministic and page-clipped; identical geometry/task requests are
deduplicated. Selection priority is unresolved OCR, table, note, annotation.
Planning caps expose omitted selections rather than claiming complete coverage.

Request integrity binds exact render/crop/observation/configuration hashes. Existing
direct-render pixel origin and DPI mapping convert local proposed boxes to original
ROTATED_PAGE_POINTS. Boxes must be finite, positive and inside the raster and page.
Text citations must intersect the proposed location. Header references only establish
that an existing source token was referenced; the relationship remains unverified.

Response quantities, units and conditions must occur literally in proposed visible
text. That check rejects inconsistent fabricated fields, not plausible hallucinated
transcriptions. A well-formed visual-only reading still has no independent OCR
citation and always requires review. Original OCR/native tokens are never replaced.

Existing Checkpoints atomic replace/fsync and strict code/runtime envelopes are
reused, with separate visual policy binding source, observations, upstream inputs,
selection, authorization, configuration, provider fixture/model, prompt/schema and
visual source-code hashes. Admissions are committed before attempts and completed
results before later requests. Progress remains INCOMPLETE/INTERRUPTED when needed.
Compatible completed mock inference is reused; crops are regenerated/validated and
proposals reconstructed. Malformed or rehashed forged cached states are rejected.
Missing failed/in-flight results cannot erase consumed request admissions.

The validate_export helper checks summary/output hashes, upstream sources/code,
request geometry/crop hashes, checkpoint envelopes and reconstructed proposal-only
decisions against independently validated caller-supplied observations. Missing,
corrupt or incompatible artifacts fail closed. Cached data never gains trust.

## G. Interpretation versus verification

All visual output is independent of canonical raw/candidate/confirmed layers.
No existing application module was edited. Gemini agreement/confidence cannot
satisfy verify_claim, replace an independent reader or change REVIEW/ABSTAIN.
No visual-derived candidate or confirmed evidence is generated.

Synthetic tests show an alternate proposed reading remains REVIEW_REQUIRED while
the original OCR record remains exactly equal. Unsupported header relationships,
unanchored readings and contradictory same-box observations retain review reasons.
Injected drawing instructions remain source data; no document action is executed.
Coordinates and existing references prove structural provenance, not text accuracy,
table applicability or engineering significance.

## H. Resource controls and scheduling

| Local hard admission limit | Default |
|---|---:|
| Requests per run / document / page / region | 8 / 4 / 2 / 1 |
| Requests per rolling minute | 4 |
| Image pixels / encoded-file bytes | 1,000,000 / 2,000,000 |
| Input / output token admission proxies | 4096 / 1024 |
| Response bytes / observation count | 16,384 / 32 |
| Concurrency / retries | 1 / 0 |
| Per-worker / total optional seconds | 10 / 60 |
| Parent plus worker memory admission | 512 MiB |

Token proxies use conservative UTF-8 byte bounds for supplied text/mock output;
they are not Gemini image tokenization, usage measurements or monetary guarantees.
Live image/input token accounting requires Phase 3B validation. No paid fallback,
automatic model switch or billing upgrade exists.

Limits apply before raster allocation/inference. Errors still consume durable
admissions; interrupted attempts cannot reset limits on resume. Configurable retries
are at most two and require matching approval/per-region budgets. Only explicitly
retryable mock transport/rate/timeout codes can retry, using bounded exponential
delay/jitter and Retry-After. Invalid responses never retry. Supervised hard timeout
or memory exhaustion stops work rather than automatically spending more budget.
Quota/authentication failure stops subsequent provider work. Earlier completed
proposals remain available across quota-exhausted resume.

The optional exporter runs after canonical extraction and uses a separate budget.
It never reserves or consumes the OCR RunBudget. Every primary OCR observation must
have a recorded independent secondary reading before optional rendering/execution;
otherwise work is DEFERRED with MANDATORY_VERIFICATION_INCOMPLETE and zero admissions.
This is deliberately conservative, including normally unchecked primary text.
It does not repair the stabilization report's OCR scheduler gap or reinterpret
failed secondary work as success. No broad scheduler redesign was introduced.

## I. Automated validation and compatibility

Initial full pass: **544 tests passed in 115.464 seconds**, wall 116.61 s,
peak RSS 390,528 KiB; two additional quota/selection regressions were then included.
The next full pass completed **546 tests in 111.803 seconds**, wall 113.16 s,
peak RSS 390,588 KiB. Final review added an explicit visual memory regression and
strengthened native-context execution checks, accepting native parser/version
provenance with authoritative null OCR-model fields. Those two focused checks
passed in 1.241 seconds. No model identity was fabricated for embedded text.
The expanded complete suite then passed **547 tests in 116.358 seconds**,
wall 117.51 s and peak RSS 390,760 KiB. A focused resume-symlink guard also passed;
the final pre-commit rerun passed **547 tests (494 existing + 53 new) in 114.219
seconds**, wall **115.72 s**, peak RSS **390,360 KiB**, exit 0, with no failures
or skips. Command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
```

Both output and resume symlink guards reject before resolving the owner path.
Focused 50-test pass: **50 passed in 27.495 seconds**. The two additional regressions
also passed independently in 1.299 seconds.

Coverage includes default-disabled/no credentials; source-specific authorization;
local versus cloud consent; live blocking with fake credentials; mock proposals;
all four rotations and coordinate round trips; source/crop/observation/model/code
tampering; fabricated source/page/region/token/evidence identities; invalid JSON,
duplicate keys, field/type/length limits and nonfinite/out-of-crop boxes; unsupported
quantities/units/conditions; header uncertainty; injection/Unicode; conflicting
OCR and competing visual readings; timeouts, quota/authentication/rate/transport
errors; request/pixel/byte/token/memory admission; bounded retries; network blocking;
missing/corrupted/rehashed artifacts; deterministic selection/truncation;
interruption and resume; quota-resume preservation and immutable legacy outputs.

Controlled interrupted/resumed runs produce identical request/proposal JSONL,
including source citations and coordinates, with no repeat of completed compatible
mock inference. Usage/time diagnostics deliberately retain additional interrupted
admissions and are not claimed byte-identical. Safe missing checkpoint reuse cannot
exceed the persisted budget. A rehashed FOUND cached state is rejected.

Compatibility test snapshots every file in a synthetic completed structural/context
run before the separate mock exporter, then compares all bytes afterward: unchanged,
including confirmed evidence, review states, raw tokens and context. Existing legacy
native/raster/mixed parity and tile/seam/context resume tests remain in the complete
suite. No existing extraction application file differs from merged stabilization.

Early focused checks exposed test path-literal errors, insufficient test authorization
for enlarged retry limits, and JSON array/tuple comparisons during revalidation.
These were corrected without changing old tests or weakening source verification.
The quota-resume regression fixes visibility of prior successful proposals after
quota exhaustion. No failed check was bypassed.

All new evaluation inputs are synthetic PDFs/fake responses; no real OCR/Gemini
accuracy, speed improvement or recovered engineering fact is claimed. Test logs and
resource measurements are under `/tmp/trace_c_3a_*`, outside Git.

One descriptive synthetic mock measurement used a 200 × 200-point PDF and an
80 × 50-point crop: **334 × 209 = 69,806 rendered pixels**, one admitted mock request,
one REVIEW_REQUIRED proposal, zero cloud calls and successful artifact validation.
Exporter wall time was 1.7341 seconds, peak traced parent Python allocations
1,466,933 bytes and sampled worker peak RSS 67,129,344 bytes. Whole measurement
process: 2.42 s and 71,428 KiB maximum RSS. It overlapped unrelated suite execution;
this is a single mock/resource observation, not a benchmark or speed comparison.

## J. Limitations

1. Gemini is intentionally non-executable. No SDK, real response envelope,
   token accounting, authentication, model availability or free-tier performance
   has been live-validated. The template needs provider-specific review in Phase 3B.
2. There is no independent visual transcription/relationship verifier. Literal
   matching inside proposed text cannot reject a hallucination present in that text.
   Header/footnote/leader meaning remains proposed and never confirmed.
3. Planning uses existing localized routes/context and immutable final observations;
   it does not solve outlined lettering, missing topology, raw-to-final ID mapping
   or disjoint multiple-raster page contracts. Unknown/outside content remains unknown.
4. The verification gate is run-wide and conservative. A missing secondary reading
   can defer otherwise useful optional proposals; improving OCR scheduling remains
   separate work and never an excuse to waive verification.
5. Per-run ledgers assume sequential single-writer exports. Rolling-rate timestamps
   use the local clock; no distributed/account-wide usage ledger is claimed. Hard
   admissions persist across resume; a fresh export is a new local run, not an
   account quota-reset mechanism. No live requests can exploit this in Phase 3A.
6. Rendering/workers have enforced limits, but upstream validation, checkpoint fsync,
   summary export and cleanup add time outside supervised operations. RSS sampling
   and virtual-allocation bounds are not OS-level containment or GPU budgeting.
7. Request/proposal identities are deterministic; wall-time/RSS/attempt timestamp
   telemetry is observational. SHA envelopes detect corruption/mismatch, not a
   coordinated hostile rewrite of all authoritative source inputs.
8. The CLI's default mock returns empty results. Injected synthetic proposals test
   contracts and safety, not visual interpretation quality. No real-document evaluation
   is necessary or authorized for this architecture-only phase.

## K. Phase 3B readiness and owner review

**CONDITIONAL GO for separately authorized limited live-provider implementation and
evaluation; NO-GO for automatic cloud processing or visual-confirmed evidence.**
Disabled/live-unavailable operation prevents accidental Gemini API calls through
the shipped code. Mock network-attempt tests also pass. No key has been requested.

Before a live pilot: review/install an optional maintained SDK or approve the smallest
transport; validate current API/model/response and image-token limits; obtain exact
source/hash/provider/crop cloud consent and privacy approval; configure fake-to-real
credential handling without persistence; allocate optional resources only after
mandatory verification; independently inspect each proposed visual reading.
These are Phase 3B review conditions, not implementation authorization.

Only the eleven listed Phase 3A files belong in this commit. Main remains at
`a71c619`; the owner's real-world validation report stays untracked. Push and PR
merge remain owner-controlled. Stop after this phase; no Phase 3B or Phase 4 started.
