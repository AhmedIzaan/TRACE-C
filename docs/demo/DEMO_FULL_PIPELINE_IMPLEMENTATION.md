# Milestone B — one-click sample evidence pipeline

Date: 2026-10-15 (Asia/Karachi). Branch: `feat/demo-full-pipeline`.
Base: `9b0fbc4`, the fetched PR #12 merge of Milestone A into main.
Implementation commit: `1fb3556f5a3ae64563e60c3bb6bb99be7c17ff52`.

## Scope

An opt-in factory extends the existing localhost FastAPI application with a complete,
server-owned **bounded sample** plan. Legacy factories, manifests, HTTP requests and
native workers remain available unchanged. No frontend, comparison/compliance engine,
new geotechnical semantic schema, dependency installation or cloud request was added.

One curated request is:

```json
{"sample_id":"curated-sample-<24 hexadecimal characters>"}
```

The operator configures the pipeline before the demonstration. Browsers cannot select
models, file paths, credentials, cloud flags, consent or arbitrary crop geometry.
The response is a durable job identifier; status and results use existing endpoint paths.

## Architecture

```mermaid
flowchart TD
    A[Prepared original-source sample] --> B[Existing FastAPI app with curated factory]
    B --> C[Source, manifest, PNG and geometry admission]
    C --> D[Existing bounded queue lifecycle]
    D --> E[Offline sample worker]
    E --> F[Original native PDF observations]
    F --> G[Server-owned bounded routing]
    G --> H[Paddle crop or existing tiles and seam repair]
    H --> I[Independent docTR region reader]
    I --> J[Existing reader comparison and review decisions]
    J --> K[Existing v1 evidence rules and verification]
    K --> L[Structural context and semantic v2 only]
    E --> M[Authenticated local artifacts and existing checkpoints]
    L --> N[Separate exact-consent visual boundary]
    N --> O[Offline mock or separately authorized future live process]
    O --> P[Strict normalized-coordinate proposal validation]
    P --> Q[Structural proposal-only semantic interpretation]
    M --> R[Validated saved results without model inference]
    Q --> R
```

Structural and geotechnical sides retain different capabilities and schemas. Document
roles never derive from crop appearance or numerical similarity. No new relationship
between reports is established.

## Curated and legacy admission

`src/demo_pipeline/admission.py:CuratedRegistry` admits
`TRACE_C_CURATED_DEMO_EXTENSION_V1` explicitly. At startup it calls the existing
curation validator, which independently reopens/rerenders the exact crops and reconstructs
selection/provenance. This includes all five samples in `outputs/demo_samples_curated_02`.
A zero-native-token source-bound visual region is valid.

Subsequent lookups retain the startup attestation only while original source, manifest,
campaign, preparation code/configuration, input inventories and PNG hashes remain
identical. Side validation checks the actual PNG header/dimensions, exact page/rotation,
original native token identities, crop bounds and render metadata before execution.
Workers recheck original source/crop integrity, including before publication.

The package sits outside the old `src/demo` and `apps/api` code-binding globs. This
preserves the current curated and legacy producer fingerprints without patching hashes,
rewriting historical manifests, weakening validation or copying private input files into
Git. Legacy roots dispatch to `apps.api.main.create_app` with its original contract.

The new factory reuses the existing FastAPI application's middleware, error redaction,
CORS, dataset/preview/status/results/cancellation routes and process-queue lifecycle.
It replaces the curated submission and sample-detail handlers and startup dependencies.
It is not a replacement extraction engine or separately deployed second service.

## Stage plan and execution

| Stage | Implementation / outcome |
|---|---|
| SOURCE_VALIDATION | Revalidate original PDF, registered PNG, page/frame and original observations |
| NATIVE_EXTRACTION | Select fully contained original native blocks; preserve IDs/text/polygons/reader version |
| OCR_ROUTING | Existing native-text reliability policy, registered grid context, and optional server diagnostic trace |
| PADDLE_OCR | Existing backend on the validated PNG; larger crops use existing tile/seam/checkpoint infrastructure |
| DOCTR_VERIFICATION | Existing bounded `SecondaryRegionInput`, docTR backend and independent comparison policy |
| EVIDENCE_EXTRACTION | Existing `candidates_from_tokens`, `collect_evidence`, `validate_record`, `verify_claim` |
| GEMINI_VISUAL | Exact consent check; default NOT_AUTHORIZED; separate mocked/future authorized provider execution |
| SEMANTIC_DISCOVERY | Existing structural context/discovery/link validation; geotechnical NOT_APPLICABLE/UNSUPPORTED |
| RESULT_VALIDATION | Original-source integrity plus authenticated raw observations and deterministic downstream verification |

Stage history and latest states expose input identity, role, timestamps/runtime, token
references, fresh/cached flags, model/provenance, output digests, resource metrics and
safe reason codes. Overall existing QUEUED/RUNNING/COMPLETED/PARTIAL/FAILED/CANCELLED
states remain separate. Interrupted active stages are exposed as INTERRUPTED. Completed
processing never means all engineering information was understood or verified.

Default routing avoids OCR for reliable native-only passages. Complete registered grid
context can require OCR/topology even when some native text exists. The server's
`--diagnostic-trace` performs bounded OCR on native samples for architecture inspection;
those OCR readings remain independent observations and are excluded from authoritative
native evidence inputs. They cannot replace reliable native text or manufacture a fact.
Unreliable native fragments retain fallback/REVIEW status.

## Original-page geometry and the real-run correction

All transforms retain `ROTATED_PAGE_POINTS`. The original source PDF, page, rotation,
registered PDF rectangle, PNG hash and renderer transform remain authoritative.
The backend never treats a cropped PDF or arbitrary image as the original document.

Integer PNG raster bounds can extend fractions of a PDF point beyond the requested PDF
clip. The initial real table run exposed a check that incorrectly rejected valid docTR
pixel-edge observations. For that crop the requested top was 104.0475845336914 points,
while the actual grid top was 103.91999999999999 points. Four word polygons touched
that valid PNG edge. The initial run and raw observations remain preserved.

The adapter now validates raw observations against the exact transformed PNG grid and
original page, without changing, clipping or repairing any polygon. It records both the
requested rectangle and rendered pixel extent. Any observation outside the requested
rectangle remains explicit `REGISTERED_CROP_EDGE_REVIEW_REQUIRED`. Such observations,
and primary readings relying on boundary secondary observations, are excluded from
evidence inputs. Original reader comparison decisions remain inspectable; no confidence
threshold or source-grounding rule was relaxed.

## Reader reuse, tables and resources

The primary reader uses `PaddleOCRBackend.process_page`. For crops above 1.5 million
pixels it delegates to `run_tiled_manifest`, `TileConfig`, `TileCheckpointSession`, existing
seam rereads and deduplication. Tile size 1280 × 1280, overlap 128, at most 16 primary
reader calls/eight million processed primary pixels. Source ROI, renderer, model/config,
raw tile IDs/polygons and deterministic seam semantics remain bound. Completed compatible
tiles resume into fresh sibling checkpoint directories after interruption. A durable
call/pixel admission is committed before each uncached tile or seam inference; an
interrupted call remains consumed. One automatic continuation is allowed only after a
tiled primary timeout, within the remaining total budget after reserving secondary
verification and validation. Other errors are not retried. A completed
stage cache avoids initializing a model at all. No whole-sheet raster is allocated.

For registered complete grids, existing closed-rule topology assigns only fully enclosed
OCR tokens to unambiguous cells. Geometry is recorded separately and does not establish
engineering header/value/unit/footnote applicability. Existing table evidence rules alone
decide whether a supported statement can be extracted. Unclosed/unsupported topology and
partial context remain visible.

Independent docTR calls use the original-page context, exact crop identity/size/hash and
existing `SecondaryRegionInput` transforms. `compare_region_tokens` preserves both readers,
confidence gates, disagreements and KEEP_PRIMARY/REVIEW/ABSTAIN decisions. Missing, failed
or empty secondary work is never agreement. Optional visual work waits for mandatory
reader verification and sufficient remaining budget.

Limits are server-owned and included in execution/cache bindings:

| Control | Default / enforcement |
|---|---|
| Queue | Existing local queue, one active model job, four pending/admitted jobs |
| Crop | Four million pixels, original prepared-image byte limit, no arbitrary new source |
| Primary / secondary worker | 90 seconds each including initialization/transport; tiled primary may continue once within the reserved total budget |
| Per-side processing budget | 240 seconds; primary leaves 90 seconds for verification and ten for validation |
| Parent worker | 255 seconds by default; controlled process-tree termination |
| Resident memory | 3072 MiB sampled parent + worker descendants through existing supervision |
| Virtual allocation | Existing startup mappings + 4096 MiB headroom for isolated model processes |
| Model calls | Primary maximum 16 / eight million pixels; secondary is one bounded selected-region call |
| Files | Offline worker file-size cap 32 MB |
| Optional visual | Exact consent's one request, zero retries; remaining job budget checked before execution |

The original native worker's 90-second / 2-GiB address-space limits are unchanged.
Measured probes, before choosing these new model limits, showed Paddle virtual memory
3.06 GB and docTR 3.46 GB; their resident peaks were substantially lower. The validation
report contains cold/warm measurements. This is application supervision with sampled RSS,
not a cgroup guarantee against instantaneous allocation spikes. Missing installed assets
stop the stage; socket guards and offline settings block downloads.

## Role-correct visual boundary

`TRACE_C_ROLE_VISUAL_SAMPLE_V1` registration derives a `Selection` from validated
curated source metadata rather than calling structural-only sample registration.
Geotechnical entries retain GEOTECHNICAL, their actual document role, PDF identity,
page and crop; no relabeling or structural context invocation occurs.

`VisualService` accepts only server-supplied consent objects. Consent binds sample ID,
role, image hash, expiry, exact provider/model/configuration, request limits and the
existing authorization object. LIVE additionally requires `CloudAuthorization`, exact
selection-to-PNG approval, normalized coordinate version, operator approval and free-tier
terms acceptance. Consent must remain valid through the complete configured time budget.
A key or browser flag cannot enable LIVE.

Default jobs return NOT_AUTHORIZED with an explicit reason and perform zero requests.
Offline mocks run through existing network-blocked provider workers, request preparation,
normalized YXYX-to-pixel conversion and strict local validation. No raw model identity or
citation assertion becomes authoritative. All visual output remains REVIEW_REQUIRED /
VISUAL_PROPOSAL_ONLY. Accepted structural visual proposals can enter existing Phase 4
semantic discovery through `from_visual`; neither this nor valid coordinates promotes v1
confirmed evidence. Geotechnical visual proposals remain separate from structural v2.

LIVE, if separately approved later, launches a fixed, separate provider executable.
It repeats source/consent checks before narrowly loading credentials and uses the existing
`execute` / `LiveGeminiAdapter` / locked pilot ledger. Offline OCR workers never regain
networking or receive credentials. There is no live CLI switch in the demonstration
launcher. This milestone exercises LIVE denial and mocked integration only.

Admissions live under a stable workspace-level provider-pilot directory, independent of
job/attempt/evaluation output paths. Creating a new job or output campaign cannot reset
an admission. Existing consumed pilot state is retained; missing/stale/changed consent,
model/crop mismatch and exhausted budgets fail closed. Owner/admin deletion of trusted
local ledger storage is outside the HTTP threat boundary and must never be used as a
retry mechanism. Future pilots require their own exact approval and preserved accounting.

## Persistence, replay and partial results

The existing `Checkpoints` envelope stores completed stage/tile progress and binds source,
page/crop/render transform, sample/configuration, code/runtime and actual model assets.
Successful raw stage artifacts are authenticated with a local job-store HMAC key, created
0600 under an ignored private root. This is not the Gemini key and is never returned by
the API. Checkpoints retain existing semantics; authentication protects raw model results
from an attacker merely editing JSON and recalculating public checksums in that local
store. Trusted host administration remains a requirement.

An interrupted two-file stage commit can recover the authenticated raw artifact only
when its complete input binding matches. Corruption or incompatibility fails closed.
Completed model inference is not repeated on GET. Results authenticate raw observations,
revalidate source/context/token contracts, then replay only cheap deterministic evidence
and semantic interpretation. Provider calls never occur on refresh.

Raw primary observations are available while verification is running or after interruption,
with no fabricated evidence output. Completed side results are persisted immediately.
The queue supports explicit resume after failed, cancelled or partial jobs, preserving prior attempt
artifacts and compatible stage/tile reuse. Already returned PARTIAL reader payloads
remain inspectable and partial; resumption does not silently reclassify an unresolved
seam as complete or guarantee that a recognition failure can be repaired. Failed
secondary work can resume while completed primary inference remains unchanged.
Cancellation terminates model/provider descendant
process groups; restarted unfinished jobs remain explicitly interrupted/failed, not successful.
Cache reuse is currently scoped to compatible job identities; changing a full pipeline
profile/visual policy may require a new OCR job rather than a global cross-job cache lookup.

## HTTP usage and compatibility

```bash
# Localhost, normal automatic routing, cloud unavailable by default:
projenv/bin/python -m src.demo_pipeline.api \
  --sample-root outputs/demo_samples_curated_02 \
  --job-root outputs/demo_pipeline_jobs

# Operator-only architecture diagnostic on bounded native crops:
projenv/bin/python -m src.demo_pipeline.api --diagnostic-trace \
  --sample-root outputs/demo_samples_curated_02 \
  --job-root outputs/demo_pipeline_diagnostic_jobs
```

Existing dataset/sample/preview/job/status/results/cancel endpoint paths are retained.
POST `/api/v1/extractions/{job_id}/resume` explicitly resumes an interrupted local job.
GET status includes `planned_stages` and authenticated `stage_progress`; results identify
fresh inference versus compatible cache and saved replay. Geotechnical semantic v2 is
null with an explicit unsupported capability. No compliance or verified-match endpoint
was added.

Legacy operation remains:

```bash
projenv/bin/python -m apps.api --sample-root outputs/demo_samples_20261015_v3 \
  --job-root outputs/demo_jobs_20261015
```

The new factory also dispatches legacy roots to the original implementation, preserving
its original `sample_id`, `sides`, `mode: offline` and semantic option request schema.

## Exact files and verification

Created only; no existing tracked application module, test, dependency, benchmark,
owner report or historical campaign was modified:

- `src/demo_pipeline/__init__.py`, `admission.py`, `contracts.py`, `readers.py`,
  `engine.py`, `jobs.py`, `worker.py`, `visual.py`, `provider_worker.py`, `api.py`.
- `scripts/validate_demo_pipeline.py` — opt-in bounded local real-model smoke test.
- `tests/demo_pipeline/__init__.py`, `fake_worker.py`, `test_pipeline.py`.
- `docs/demo/DEMO_FULL_PIPELINE_IMPLEMENTATION.md` and
  `docs/demo/DEMO_FULL_PIPELINE_VALIDATION.md`.

Baseline: 811 offline tests passed. Focused/final suite and real evaluation results:
see the validation report. No live requests, SDK/model/dependency downloads, source-role
changes, source PDF edits, cloud uploads, reserved-data access, reference changes,
automatic push/merge or frontend work were performed.

## Prepared pull request

Base: `main`. Compare: `feat/demo-full-pipeline`.

Title: **feat(demo): add one-click bounded evidence pipeline**

Description:

- Admit the five curated samples through the existing FastAPI service with one
  sample-ID request and automatic server-owned stage routing.
- Reuse native extraction, bounded Paddle/docTR, source-bound checkpoints, v1
  verification and structural v2; preserve geotechnical role/schema boundaries.
- Add durable progress, cancellation/resume, authenticated model replay and a
  separately authorized role-correct visual boundary tested with offline mocks.
- Validate with 877 passing tests and five real local model jobs: four completed,
  one partial with an unresolved seam. The visible 4.5% still reads 5% under REVIEW.
- Keep Gemini unauthorized by default; no live call, confirmed-evidence promotion,
  original module change, compliance check or frontend implementation.

Owner review and separate push approval remain pending.
