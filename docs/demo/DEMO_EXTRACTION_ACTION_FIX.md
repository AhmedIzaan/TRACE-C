# Milestone C correction — extraction action and real execution

Branch: `feat/demo-frontend`; starting commit `27d9c3f`.

## Root cause recorded before implementation

Chrome reproduction, original application: the sample workspace has a `Run Evidence
Extraction` button near the heading. It is not absent and is not hidden by saved results.
It is absent from library cards, which primarily invite source/archive inspection. Saved
run selection is above the current pipeline, making archive browsing overly prominent.
On mobile the evidence panel is initially hidden behind Source. The sample route loads
source before history; the job route waits for the combined historical listing.

Actual POST contained only the San Gabriel structural sample ID and returned
`job-3e998cd232a1028b21476aaa`, `COMPLETED`, `reused=true`,
`reuse_kind=VALIDATED_RESULT_REPLAY`. The existing deterministic spec-based identity
provides idempotency but no explicit new-attempt path. The wrapper hardcodes VisualService()
and has no diagnostic-profile or preauthorized operator-policy loading path. The underlying
engine does plan Gemini, enforce consent and invoke its provider automatically; the
wrapper prevents configuration of that existing path.

Reproduction artifacts: ignored `outputs/demo_action_fix_01/`, including original
screenshot and exact submitted/returned JSON. Historical artifacts and ledgers remain intact.

Implementation and validation findings follow below after completion.

## Implementation and execution contract

The heading of every sample and historical-job workspace now contains the prominent
**Run Extraction Pipeline** button. While admission/execution runs it says
**Extraction in Progress…**, is disabled, and is guarded against duplicate event delivery.
On mobile submission opens the Evidence panel; the original source panel remains mounted.
Library cards link explicitly to the extraction workspace. Previous validated runs are
collapsed below current progress/results. Selecting history is deliberate and clearly
labeled; no historical Gemini proposal is attached to a new execution.

The typed client sends:

```http
POST /api/v1/extractions?execution=new_attempt
Content-Type: application/json

{"sample_id":"<registered-sample-id>"}
```

The query is an execution intent, not a model, cloud, threshold or cache-bypass control.
No query means the original idempotent behavior. Unsupported execution values and extra
body controls are rejected. WorkspaceJobs extends the existing queue and worker: original
source/manifest/PNG/geometry are revalidated, then a server-generated run identity produces
a distinct job/spec/inference directory. The spec retains existing model/code/profile/
provider bindings and adds workspace-code binding. No historical folder is deleted.
Simultaneous same-sample clicks coalesce into an active job. A later terminal job can be
followed by a new bounded attempt. Resume retains the same job's compatible checkpoints;
a new attempt intentionally has an empty local-reader cache. It never resets cloud ledgers.
Queue, CPU-thread, reader-time, memory, pixel and request limits remain in force.

Current job routes load status/source before archive listing. The stage table retains the
entire server plan while individual stages run, instead of hiding unreached stages when
the first journal entries arrive. It shows actual statuses, execution kinds, timestamps,
reader metadata, token counts and safe reasons. Skipped/unauthorized is never success.
Fresh inference is read from each reader stage, not inferred from result delivery: GET
results authenticates saved job artifacts without invoking a model, even for a fresh job.

## Gemini is integral, server-owned and authorization-gated

The normal nine-stage plan always includes GEMINI_VISUAL. JournalVisualService observes
the existing VisualService boundary and publishes RUNNING/final timestamps plus available
offline observations while it executes. It does not implement another provider, change
reader prerequisites, waive quotas, or relax source/coordinate validation. The original
VisualService automatically invokes the existing isolated provider worker when exact
consent, independent-reader readiness and remaining time allow it.

The workspace factory now accepts a protected operator-supplied service; its launcher
can load an already approved sealed policy using `--visual-policy`. It requires schema
version 1 with a `consents` list containing existing Consent/Config/CloudAuthorization
objects serialized with dataclasses.asdict. The file must be within the workspace,
non-symlink, integrity-sealed and exact-source/crop/model/coordinate bound. Existing owner,
operator and free-tier data-use approval, expiry and one-request/zero-retry conditions
must pass preflight. An empty, malformed, expired or mismatched file fails startup safely.
This loader grants no approval, creates no admission and reads no API key. A trusted
operator should protect the ignored policy with mode 0600 and supply it only after
separate explicit owner approval. A local filesystem administrator remains trusted.

The stable `outputs/demo_pipeline_visual_pilots` root is reused across jobs. The original
consumed Oaks pilot is not loaded, renewed, copied or reset. No new cloud authorization
was created in this task. The browser cannot choose a model or enable Gemini. There are
no per-model buttons, switches, permission forms or key fields. Missing authorization
produces explicit NOT_AUTHORIZED; incomplete verification/time produces DEFERRED.

Future approved operator startup, using an existing owner-approved policy:

```bash
projenv/bin/python -m src.demo_workspace.api --diagnostic-trace \
  --visual-policy outputs/<approved-private-policy>.json
```

Do not point this at an old consumed pilot to request another inference. A fresh exact
approval and a new pilot identity are required; keeping the same consumed pilot fails
closed. This command was not executed with LIVE configuration during this correction.

## Operator demonstration profile

```bash
# Cloud remains unauthorized; diagnostic readers are chosen by the server, not the UI.
projenv/bin/python -m src.demo_workspace.api --diagnostic-trace

# Separate terminal, from repository root:
npm run dev --prefix apps/web
```

Normal startup without --diagnostic-trace preserves native-preferred routing. With the
flag, eligible native crops also get bounded diagnostic readers without replacing native
evidence. The raster Oaks page-23 sample requires OCR in either profile. All processing
is limited to the registered PNG; no full-page/full-document OCR or new region selection.
No extraction engine, OCR threshold, v1 verifier, structural semantic algorithm, source
coordinate or geotechnical schema was changed. Those files remain byte-identical, keeping
historical engine/model bindings and authenticated replay usable.

## Automated validation

- Existing workspace plus pipeline tests and new execution tests: **87 passed in 93.489 s**.
  New regressions cover legacy idempotency, distinct new attempts, concurrent-click
  coalescing, source revalidation, forbidden controls, workspace binding tampering,
  automatic approved MOCK invocation and consumed-admission refusal in a different job.
- The mocked provider runs through the existing source-bound normalized-coordinate
  adapter/local validator. Proposals remain REVIEW_REQUIRED / VISUAL_PROPOSAL_ONLY,
  engineering_verified=false, with zero cloud requests. The next new job cannot reset
  its admission and ends PARTIAL with ADMISSION_CONSUMED. This is simulated provider
  execution, not evidence of fresh real Gemini execution.
- Protected-policy loading was checked with a network-blocked synthetic exact consent.
  It permits the preapproved configuration without initializing a provider or creating
  a ledger; a changed crop fails closed.
- Frontend unit/component suite: **32 passed**. Five parameterized sample cases verify
  action availability without waiting for history. Other checks cover duplicates,
  actual API intent/body, submission errors, current source preservation, planned Gemini
  during running OCR, truthful cache labels and supported cancellation/resume controls.
- Typecheck/lint/format/build and real browser evidence: passed. Production build succeeded; see the real browser results and interruption
  qualifications below..

The earlier full 889-test regression result remains historical. This correction runs
focused affected-domain tests, not another full real-model campaign. Synthetic tests use
fake readers/provider and never call Google. Existing fixtures are not live UI data.

## Actual browser execution and interruption/recovery evidence

The all-five desktop/mobile action checks and original-page/crop checks ran against the
real services. One actual Chrome click on the Oaks structural page-23 workspace sent
only its sample ID via the new-attempt POST and returned HTTP 202:

- sample: `curated-sample-b3598d84656d6f9b53a5739b`;
- new job: `job-e2245a22caa46ca59db9b39b`;
- `reused=false`, `execution_intent=NEW_EXTRACTION_ATTEMPT`;
- exact original page 23, rotation 270°, registered rectangle [328,346,398,404];
- original PNG 293×243, 71,199 pixels; no whole-document OCR.

The first real attempt executed both installed readers afresh. During its run the
backend received a shutdown signal: Uvicorn logged graceful shutdown, the Chrome API
request failed with ECONNREFUSED, and the process eventually exited 143. The job ended
FAILED / WORKER_CRASH after persisting successful raw reader observations. The source of
the shutdown signal is not established. Do not reinterpret this as an uninterrupted
successful full fresh run, a provider failure, or a diagnosed OCR-engine defect.
Original stage artifacts, the failed-status snapshot, screenshots and command logs are
retained. Playwright replaced its temporary failure trace directory on later runs; that
raw browser trace is no longer available and is not reconstructed.

A fresh browser inspected this FAILED job and its authenticated partial readers, then
clicked **Resume supported work**. The server returned HTTP 202 for the same job, attempt
2, and reached **COMPLETED**. An initial recovery assertion incorrectly expected HTTP 200;
that browser test stopped after the successful resume request. The assertion was corrected
to the actual contract. The next passing browser test was explicitly OBSERVE_ONLY and
sent no second resume/new-extraction request. No OCR was repeated to obtain screenshots.
An earlier recovery launch also started before backend readiness and was interrupted;
the successful checks ran only after a direct HTTP-200 readiness check.

| Stage | First actual attempt | Completed attempt 2 |
|---|---|---|
| Source validation | SUCCEEDED | SUCCEEDED, revalidated |
| Native | NOT_APPLICABLE, no native tokens | NOT_APPLICABLE |
| OCR routing | OCR_REQUIRED | OCR_REQUIRED |
| PaddleOCR | SUCCEEDED / FRESH_INFERENCE, one observation | SUCCEEDED / COMPATIBLE_INFERENCE_CACHE |
| docTR | SUCCEEDED / FRESH_INFERENCE, 18 observations | SUCCEEDED / COMPATIBLE_INFERENCE_CACHE |
| Evidence | Source-bound processing reached; worker interrupted before final publication | SUCCEEDED; zero v1 evidence |
| Gemini | Not reached before interruption | NOT_AUTHORIZED; no consent/pilot consumed |
| Structural semantics | No completed publication | SUCCEEDED; one review-only semantic proposal |
| Result validation | Incomplete | SUCCEEDED |

The primary observation again reads `5%`, while the visibly retained source annotation
is `4.5%`. This is the existing recognition limitation, not a corrected OCR reading.
Reader disagreements/review and scope remain inspectable. No canonical v1 fact was
established, no visual proposal belongs to this new job, and engineering_verified remains
false. Final source-bound result counts: native 0, primary 1, secondary 18, v1 0,
structural semantic v2 1, Gemini 0, cloud requests 0. Attempt 2's fresh_reader_calls is 0.

The UI displayed a real new job, running backend stage plan, partial reader observations,
failure/recovery state, completed current results and source-localizable reader boxes.
The first running screenshot was captured on an API-observed Paddle RUNNING transition;
the UI was still showing QUEUED for that reader during its polling lag. It demonstrates
an active job, not synchronized proof of the exact instantaneous reader state. The
original authenticated stage timestamps and fresh inference artifacts establish the
actual executions. No fake stage animation or artificial delay was added.

The separate historical route `job-fa670b7af5600328c6128a2b` still passes its existing
HMAC/source/model/provider-export validation and displays historical `4.5%` under
REVIEW_REQUIRED / VISUAL_PROPOSAL_ONLY. Its unchanged spatial defect remains inspectable.
The new job did not inherit those three old visual proposals. The historical view keeps
the new-run action visible, but no request was submitted there.

## Resources and measurements

The existing installed models ran on the same 71,199-pixel registered crop. Retained
real stage payloads report:

| Reader | Calls | Startup | Inference | Peak RSS | Sampled worker-tree RSS |
|---|---:|---:|---:|---:|---:|
| PaddleOCR | 1 | 10.861 s | 3.538 s | 980,036 KiB | 1,003,843,584 bytes |
| docTR | 1 | 29.209 s | 36.573 s | 1,140,704 KiB | 1,168,351,232 bytes |

These are the fresh first-attempt measurements retained in the reused raw artifacts,
not new inference timings for attempt 2. Reader stage wall times were approximately
15.25 s and 66.9 s initially; cache-stage processing on attempt 2 was about 0.074 s and
0.082 s. Other resumed stage times: source revalidation 0.545 s, evidence 0.087 s,
semantics 0.217 s, blocked provider boundary 0.516 s. The blocked boundary's duration
is not provider latency. No monetary cost, generalized speed improvement or engineering
accuracy percentage is inferred. Native precedence, independent-reader verification,
resource reservations and total limits remain the existing implementation.

## Browser artifacts and independent review

All private source images and JSON stay ignored under `outputs/demo_action_fix_01/`:

- `before-correction.png`, `reproduction.json`: real original action/replay reproduction.
- `browser/curated-sample-*-desktop.png`: all five authentic source pages and actions.
- `browser/01-before-extraction.png`: exact page/crop and prominent primary button.
- `browser/02-job-started.png`, `03-real-ocr-running.png`: actual started job/plan.
- `recovery_02/01-failed-job-with-partial-readers.png`: failure and usable resume control.
- `review_03/acceptance.json`: passing read-only recovery/current/historical assertions.
- `review_03/02-resumed-completed-results.png`, `03-current-reader-comparison.png`.
- `review_03/04-mobile-current-job.png`, `05-mobile-original-source.png`.
- `review_03/06-separate-validated-historical-gemini.png`.
- `final_ui_02/desktop.png`, `mobile.png`: final manually inspected concise reader labels,
  explicit provider-not-executed wording and action visibility; zero application errors
  and no mobile horizontal overflow. Earlier final_ui captures are also preserved.
- `execution_summary.json`, `failed_attempt_01_status.json`, `jobs/<job>/attempt-0001` and `attempt-0002`: retained
  authenticated processing outputs, raw reader caches, progress and resource metrics.

Final read-only recovery browser check: **1 passed in 54.0 s**. Initial all-five/new-job
walkthrough ended with connection refusal during shutdown; it is not reported as a
passing uninterrupted browser test. Source provenance, original frame/rotation and
registered boxes are unchanged. Model boxes are not expanded, clamped or promoted.
All-five desktop/mobile button visibility passed before the shutdown. Current and
historical evidence navigation plus mobile Source/Evidence switching were exercised.
Long-running cancellation is covered by existing backend tests and new frontend control
checks; it was not performed on another expensive real OCR job.

## Exact files and compatibility

Modified:

- `apps/web/components/workspace.tsx`, `library.tsx`, `pipeline.tsx`;
- `apps/web/lib/api.ts`, `types.ts`, `app/globals.css`, `README.md`;
- `apps/web/tests/api.test.ts`, `workspace.test.tsx`;
- `apps/web/tests/browser/live.spec.ts`, `finish.spec.ts` (new action/URL contract);
- `src/demo_workspace/api.py`.

Created:

- `src/demo_workspace/execution.py`, `operator_policy.py`;
- `tests/demo_workspace/test_execution.py`;
- `apps/web/tests/browser/action.spec.ts`, `recovery.spec.ts`;
- this report, `docs/demo/DEMO_EXTRACTION_ACTION_FIX.md`.

No pre-existing `src/demo_pipeline`, OCR, evidence, structural, geotechnical, comparison,
legacy API or logo source changed. SHA-256 preservation check: **200/200 original files
unchanged**, including .env, approved PDFs, curated campaigns, owner reports, historical
jobs, old provider responses and consumed pilot admissions. No private PDFs/PNGs, model
weights, keys, generated outputs, logs or historical artifacts are staged.
Implementation commit: `ed8df3b7d7c38d4322814e49378af2a4533f3e45`.

## Readiness and remaining limitations

**CONDITIONAL GO for owner review of the corrected one-click workspace.** The primary
action is visible, usable, backed by real execution and verified in Chrome; the same
real job demonstrates fresh reader work and durable resume without repeating inference.
Full uninterrupted execution was not demonstrated because of the observed shutdown;
its external/signal cause remains unresolved. Start and keep both services running,
verify readiness, and use the diagnostic profile when reader tracing is intended.
The default native-preferred policy can correctly skip OCR on other samples.

Gemini is integral to the plan, not a selectable feature. Fresh live Gemini was **NOT
RUN** and is not authorized by this correction. The previously consumed approval remains
consumed. A supervisor demonstration claiming all models ran live requires fresh exact
cloud consent and a permitted request budget configured in advance. Missing consent is
an explicit operational block, not success. Future automatic LIVE wiring is tested via
source-authorized mock execution and network-blocked configuration validation, not a
new Google request. No compliance, cross-document match, geotechnical v2, engineering
approval, generalized accuracy, or Phase 5 work was added. No push or merge performed.
