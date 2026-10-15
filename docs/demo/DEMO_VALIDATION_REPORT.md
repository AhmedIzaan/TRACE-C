# TRACE-C demo backend and automatic sample validation

Date: 2026-10-15. Branch: `feat/demo-backend-samples`.
Base: `5bd1f8ffb6288bb730854843e79325fd54ab9330`, PR #10 merging Phase 4.
Implementation commit: **c0dbb7718eabe09ac7d92603ec304a83b6d2cceb** (report committed separately).
No Phase 5, compliance logic, new cross-document matching engine, live Gemini request,
Next.js implementation, push or merge was performed.

## Executive assessment

Automatic source-bound crop preparation and the local evidence-review API are implemented.
They reuse confirmed paired inventories, original native tokens, existing evidence rules
and structural semantic v2. Geotechnical outputs preserve their separate v1 contract.

Prepared: **Oaks five candidate groups / ten crops; San Gabriel five groups / nine
crops**, including one geotechnical-only group. All 19 crops pass original-source,
geometry and independent image-rerender validation. Nine groups have both sides, but
**zero groups are established engineering matches**. Alternative candidates and unsafe
scope remain explicit. Pair-status counts are nine MULTIPLE_CANDIDATES and one
SINGLE_SIDED; all ten retain unresolved applicability. No geometry-unavailable side
is represented by a placeholder crop. Several original inventory hits are poor topical selections;
those are documented as failures rather than hidden or declared matched.

Final tests: **778 passing tests (50 new)**. Bounded real API execution:
**both datasets completed with HTTP 200 results and all 19 previews validated**. No fresh OCR or model inference is performed. Existing
native FOUND statuses mean software source grounding, not professional approval.

Readiness: **CONDITIONAL GO for a local Next.js evidence-review frontend**, contingent
on owner review of samples and clear display of review/abstention, retrieval noise and
unsupported OCR. NO-GO for verified matching, compliance, general accuracy or production
service claims. A finished extraction job is not document-information completeness.

## Preflight and authorization

The current branch started with two known untracked owner documents:
`RELATED_REPORT_SAMPLES.md` and `docs/refactor/PHASE_2C_REAL_WORLD_VALIDATION.md`.
Both are preserved unchanged and excluded from commits. No unexpected changes were found.
Fetched origin, verified Phase 4 commit `6039ca3` is merged, fast-forwarded main and
created the dedicated demo branch. No application commit was made on main.

Reviewed the migration plan/cross-cutting invariants, paired-sample note, Phase 3A/3B
and Phase 4 reports, structural extraction documentation, historical full San Gabriel
validation and actual ingestion/extraction/rendering/semantic APIs. No AGENTS.md applies.
San Gabriel is documented exposed development data in `data/san_gabriel`, not reserved
`test_data`; its pair is not hash-listed HOLDOUT. Oaks is historically hash-listed but
explicitly exposed/authorized development data. Only these exact four development PDF
hashes are admitted by the preparation catalog; this grants no cloud consent.

No reserved source PDF/reference answers were opened. Only existing public protection
metadata was consulted. Original PDFs, reports, benchmarks, .env and historical run
artifacts remain unchanged. Backend code never reads .env or initializes providers.

## Exact source identities

| Dataset/role | Original PDF under repository root | Pages | SHA-256 |
|---|---|---:|---|
| Oaks/geotechnical | `data/Oaks Stairway & Overlook Project /Specs/RMC22022_RFB_2026-01_Exhibit_D_Geotechnical_Reports.pdf` | 111 | `710d6a192f78903570e4aa638d2cf3e72406d5a056d35ec7465be22b4e166c7a` |
| Oaks/structural | `data/Oaks Stairway & Overlook Project /Plans/Plans.pdf` | 44 | `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af` |
| San Gabriel/geotechnical | `data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf` | 76 | `9c2debf449f4593a79418c697f826845e4e21ce3603c7fe749fbe3930b90ae1a` |
| San Gabriel/structural | `data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf` | 89 | `2866a5f8a000229e77518ffe667085f75f60353f75f837ca6c5403b17f3b25e0` |

The space immediately before `/Specs` and `/Plans` in the Oaks project directory is
part of its actual path. These are one confirmed pair per dataset, not every PDF or
addendum in their folders. Identity/page-count inspection does not process all 320 pages.

## Architecture and exact changes

```text
completed paired candidates + comparison inventory + original PDF identities
  -> automatic native block/geometry revalidation
  -> bounded padded direct PDF crops
  -> independently rerendered source-bound manifest and local HTML review
  -> FastAPI registry / read-only previews
  -> bounded durable process queue
  -> fresh selected native blocks -> existing candidates_from_tokens / collect_evidence
                                 -> optional existing structural context/discovery v2
  -> separate per-side saved results, validation replay and review states
```

Created files:

- `scripts/prepare_demo_samples.py`: --dataset, --all, --validate, fresh output roots.
- `src/demo/__init__.py`, `contracts.py`, `samples.py`, `registry.py`, `extraction.py`,
  `jobs.py`: manifests, integrity, preparation/review, admitted assets, existing-reader
  adapter and bounded durable queue.
- `apps/__init__.py`, `apps/api/__init__.py`, `__main__.py`, `main.py`, `worker.py`:
  localhost launcher, typed API and isolated fixed worker.
- `tests/demo/__init__.py`, `test_backend.py`: 50 new synthetic regressions.
- `requirements-demo.txt`: optional backend/runtime/TestClient pins.
- `docs/demo/DEMO_SAMPLE_PREPARATION.md`, `FASTAPI_BACKEND.md`,
  `DEMO_VALIDATION_REPORT.md`: operation and measured results.

Modified: `README.md` operating links/status only. No existing application module,
canonical contract, extraction rule, benchmark or original test was modified.

## Selection, manifests and validation

Reused `outputs/oaks_pair` and `outputs/san_gabriel_pair` completed native candidate and
comparison inventories, with their original confirmed-pair manifests. Full integrated
historical runs were located but not silently replayed as fresh extraction. The new
script does not perform full-document OCR or use old engineering outcomes as truth.

The selector prioritizes existing inventory topic groups and value-bearing candidates,
using stable source/page/candidate ordering. Candidate geometry is admitted only after
its source text and position match exactly one original native block. Legacy unrotated
boxes are transformed through the actual page rotation; new-frame coordinates are not
guessed. Existing native token IDs/polygons are retained. Duplicate anchors are skipped.

Defaults: at most five samples/dataset, 20 candidate alternatives/side, 18-point bounded
padding, 300 DPI, four million pixels/eight million bytes per PNG. Original blocks must
fit; unknown/missing/oversized geometry is excluded and recorded. No placeholder images
or invented missing document sides exist. All actual selected anchors had geometry;
this does not establish complete coverage of their engineering topics.

`TRACE_C_DEMO_SAMPLES_V1` manifests bind configuration, preparation code, source hashes,
input artifacts, original candidate/token references, displayed page geometry, exact
crop/PNG identities and alternative candidates. IDs are deterministic. Pair statuses
are MULTIPLE_CANDIDATES or SINGLE_SIDED here; none are VERIFIED_MATCH. Scope is unresolved.

Every crop was independently rerendered from the original hash-validated PDF into a
fresh temporary location and compared by PNG hash and full renderer metadata. Native
anchor polygons/text are revalidated and completely contained; page bounds/rotation
and pixel budgets are checked. This distinguishes identity, geometry, image integrity,
native block containment, visual legibility and semantic pairing.

The agent inspected all 19 anchors via ten local contact sheets. Final PNG hashes match
those inspected images. Visible surrounding text/table rows can be clipped even when
an anchor is fully present; that limitation is recorded. This is a development-agent
visual review, not an independent professional engineering audit or exhaustive ground
truth. Native/source visibility does not prove scope or engineering interpretation.

Current local assets: `outputs/demo_samples_20261015_v3/{oaks,san_gabriel}/`:
`manifest.json`, relative crop PNGs, `review.html` and separate `visual_review.json`.
Earlier campaigns under `outputs/demo_samples`, `_20261015_final` and `_v2` remain
preserved with historical code bindings. Do not treat those as current exports.

## Topic coverage and observed selection failures

| Dataset/topic | Geo page | Structural page | Bounded review finding |
|---|---:|---:|---|
| Oaks bearing | 14 | 31 | Geo pressure/conditions visible; structural note refers to a table outside the crop. No matched design pressure established. |
| Oaks embedment | 15 | 31 | Both contain explicit depth text, but retaining-wall versus general-footing scope differs. |
| Oaks compaction | 12 | 15 | Geo fill compaction is relevant; structural recreation/conservation wording is a retrieval false positive. |
| Oaks width | 14 | 30 | Geo minimum-width row present; structural seat-wall dimension does not establish footing width. |
| Oaks seismic | 10 | 31 | Named seismic content on both sides; individual parameters/editions/applicability remain unverified. |
| San Gabriel bearing | 19 | 51 | Geo net bearing text visible; structural inspection instruction has no design-pressure number. |
| San Gabriel embedment | 14 | 36 | Geo engineered-fill discussion and a structural foundation/crawl-space label do not establish comparable embedment. |
| San Gabriel compaction | 16 | 14 | Both contain compaction observations; in-place density and disturbed-soil recompaction scopes differ. |
| San Gabriel seismic | 11 | 2 | Geo table relevant; structural sheet index is a lexical false positive. |
| San Gabriel width | 19 | — | Single-sided pressure-increase passage, not a verified governing minimum width. |

These failures remain visible. Nine two-sided groups is a retrieval count, not nine
meaningful verified pairs. No minimum-count quota caused fabricated samples or missing
reference values. The current selector needs human review before a supervisor demo;
ranking independently supported single-side claims would be a future improvement,
without assuming equivalence or preferring equal numbers across documents.

## API, jobs and security

The API implements dataset/sample listing, details, side previews, extraction submission,
status/results and cancellation under `/api/v1`. It accepts only registered sample IDs,
valid available sides, offline mode and a semantic toggle. Arbitrary paths, credentials,
models, shell commands, uploads and cloud flags are not accepted. Bodies are limited
to 4 KiB, including streams; validation errors do not echo input bodies.

CORS is limited to `http://localhost:3000`; the launcher binds 127.0.0.1:8000, one API
process. This is a local trusted-operator service, not an authenticated public/multiuser
system. Runtime source/crop text is private local review data and remains ignored.

Registry startup independently revalidates all prepared crops. Metadata retains that
attestation only while original manifest, relevant code, inventory/source/PNG digests
match. This avoids repeatedly reconstructing every region per GET. A rehashed changed
manifest cannot replace the in-memory admitted hash. Previews additionally revalidate
the selected side and serve bytes from a registered image, never a browser path.

The FIFO queue admits at most four running/queued jobs, one active by default (maximum
two by server configuration). Workers are fixed Python subprocess entry points with
no shell. Wall timeout defaults to 90 seconds; Linux worker caps are 2 GiB address
space, 110 CPU seconds, 32 MB/output file. Worker process groups are killed on cancellation
or timeout. Credential environment variables are stripped, .env is not loaded and
outbound Python socket connections are blocked. No model is initialized.

Job IDs bind sample/manifest/code/configuration/limits. Worker and result admission
recompute the deterministic ID from the sealed execution spec, so merely rehashing a
changed spec cannot authorize it. Existing compatible jobs are reused honestly; no
automatic retry or silent source/configuration reset occurs. Atomic status/partial/result
files retain completed sides and failures. Restarted unfinished jobs become explicitly
FAILED/INTERRUPTED; no completion is invented. Process records are not a distributed
or cryptographically authenticated job service.

Result delivery checks current source/configuration and reconstructs the deterministic
bounded native/rule output before admitting saved evidence. Forged records fail even
if their stored hashes are recalculated. Results disclose FRESH_NATIVE_EXTRACTION as
the original execution and VALIDATED_SAVED_RESULT/cached=true for later delivery;
partial snapshots are separately labelled. No old full-run results are presented as
fresh extraction, and no existing confirmed-evidence artifact is overwritten.

## Final offline acceptance results

Executed both datasets independently through FastAPI TestClient against the current v3
manifests, using the real fixed worker subprocess entry point. Outbound socket connects
were blocked in the API test process and all extraction workers. The test requested every
prepared preview, submitted one real bounded extraction per dataset, polled status,
retrieved results, and repeated each submission to verify disclosed compatible reuse.

| Dataset/sample | Previews checked | Terminal state | Geo tokens/candidates/v1 | Structural tokens/candidates/v1 | Structural v2 |
|---|---:|---|---|---|---:|
| Oaks embedment | 10 | COMPLETED | 1 / 3 / 3 (2 FOUND, 1 ABSTAIN) | 1 / 3 / 4 (3 FOUND, 1 ABSTAIN) | 2 REVIEW_REQUIRED |
| San Gabriel compaction | 9 | COMPLETED | 3 / 1 / 1 (1 FOUND) | 1 / 3 / 3 (2 FOUND, 1 ABSTAIN) | 4 REVIEW_REQUIRED |

Dataset/sample/details/previews/results returned HTTP 200; submission returned HTTP 202.
Repeated submissions returned the same compatible job IDs with `reused: true`; no new
worker was launched. Both geotechnical `semantic_v2` values are null, not counterfeit
structural schemas. There were zero cloud calls, zero OCR calls, zero verified pairings,
zero compliance decisions and zero confirmed-evidence files written.

Eight native v1 records retained the existing software-verified FOUND status, including
references/notes as well as quantities. This is distinct from professional engineering
verification. All newly discovered semantic candidates remain REVIEW_REQUIRED.

Actual sample IDs:

- Oaks: `sample-65c6dea042da042191b9aec6`, minimum_footing_embedment.
- San Gabriel: `sample-eb07c9bc25414e5349ebef65`, compaction_requirement.

### Source-grounding examples

All extents below are original native token/block coordinates in
ROTATED_PAGE_POINTS, not tight per-word boxes. Exact polygons, character spans,
source/crop hashes and original candidate IDs remain in the saved manifests/results.

| Observation and preserved result | Source citation | Scope/limitation |
|---|---|---|
| Oaks geo minimum depth text → native v1 `12 in`, FOUND | p15, `ocr-373941e874c81283a7e7`; extent `[72.0,517.35595703125,537.0097045898438,579.7439575195312]` | Retaining-wall foundations; not automatically the same application as the structural footing note. |
| Oaks structural `1'-0\"` → existing v1 `12 in`, FOUND | p31, `ocr-e0584505b75251c2e8ef`; extent `[1797.94921875,1154.2896728515625,2316.811767578125,1257.2803955078125]` | Source qualification “whichever is lower” remains in the cited note. Phase 4 separately leaves compound feet/inches fragments unnormalized/review-only. |
| San Gabriel geo `85%` → native v1 `85 %`, FOUND | p16, `ocr-2ff9e46bd5709dda04c2`; extent `[72.02400207519531,455.3500061035156,560.7398681640625,540.5499877929688]` | In-place density of exposed subgrade, not silently substituted for another fill/recompaction scope. |
| San Gabriel structural `95%` and `4500 PSI` → existing v1 FOUND; v2 proposals remain REVIEW_REQUIRED | p14, `ocr-a56a38d6d8452982e5bf`; extent `[1412.0394287109375,729.5773315429688,1617.1966552734375,872.9771728515625]` | Disturbed-soil recompaction and concrete strength are separate statements. No engineering match against the geo 85% was asserted. |

San Gabriel's other two semantic candidates retain source `60,000 PSI` and `0.45`.
The former is a review-only proposed reinforcement quantity; existing v1 reinforcement
extraction abstained. The latter retains its maximum qualifier and missing explicit
unit, without assuming dimensionless engineering applicability. A parse is not confirmation.

Partial neighboring native blocks were excluded and their IDs reported: two geo/one
structural in the Oaks extraction, and two per side in San Gabriel. A completed bounded
native job therefore does not imply full crop text or condition completeness. Known
reference/scope and raster gaps remain visible in the returned limitations.

The earlier negative Oaks compaction smoke is preserved under
`outputs/evaluations/demo_backend_20261015_01/`: the geo retrieval recognized a raw
90% hint, but both geo v1 records and the unrelated structural compaction hit abstained.
The semantic parser also proposed an irrelevant numbered label with missing unit.
These are actual failure examples, not relabelled successes. That campaign's bindings
are historical; its records are not reused as current worker output.

Current acceptance artifacts: `outputs/evaluations/demo_backend_20261015_03/`:
`smoke_results.json`, `oaks_result.json`, `san_gabriel_result.json` and durable job
spec/status/partial/results directories. Prior campaigns `_01` and `_02` remain preserved.

## Automated tests, compatibility and dependencies

Baseline, before backend dependencies: **728 passed in 207.350 seconds**;
wrapper 209.48 seconds, peak RSS 415,248 KiB.
Final focused backend/sample suite: **50 passed in 18.847 seconds**.
Final complete suite: **778 passed in 247.378 seconds**;
wrapper 250.21 seconds, peak RSS 433,096 KiB. No original test expectation changed.

Commands:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest tests.demo.test_backend -q
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
projenv/bin/python scripts/prepare_demo_samples.py --all \
  --output outputs/demo_samples_20261015_v3
projenv/bin/python scripts/prepare_demo_samples.py --validate \
  --output outputs/demo_samples_20261015_v3
```

The preparation command is recorded exactly; its destination now exists. Reproducing
preparation requires a fresh output root, not overwriting the recorded campaign.
Standalone final CLI validation passed for both datasets, independently rerendering
all 19 crops. Normal unittest discovery runs API tests when optional demo dependencies
are installed and skips those classes otherwise; core sample tests use existing libraries.

The 50 new tests cover dataset discovery/preparation for synthetic Oaks/San Gabriel
catalogs, missing sides/documents, deterministic output/no overwrite, all four rotations,
pixel limits, source hashes, crop bounds/clipping, PNG tampering/missing files, symlink
and traversal guards, strict schemas, invented candidate IDs and rehashed role changes.
Endpoint tests cover listing/details/both images, unknown IDs, oversized bodies, invalid
cloud/mode/credential fields, CORS, native and semantic results, duplicate requests,
queue limits, cancellation, worker crashes/timeouts, partial snapshots, exclusive job
stores, restart interruption, corrupt journals, forged evidence and rehashed job specs.
Registry tests reject changed code, images and rehashed replacement manifests after
startup. API tests block outbound connects; fake worker paths remain distinguishable
from actual native subprocess execution. No live model test is involved.

Compatibility: no engine module was changed; all 728 prior tests passed within the final
suite. A new integration test compares exact canonical v1 records with structural
semantic discovery enabled/disabled on the same bounded input. Existing geotechnical
v1 statuses are preserved, with no geotechnical semantic-v2 claim. Historical run files
are not rewritten; source/report/pilot preservation hashes were checked separately.

Environment: Linux x86_64, Python 3.12.3, four logical CPUs, PyMuPDF 1.28.2. Optional
installed pins are FastAPI 0.143.1, Starlette 1.8.0, Uvicorn 0.54.0, annotated-doc 0.0.5,
opentelemetry-api 1.45.1; existing Pydantic 2.13.5 and HTTPX 0.28.1 were retained.
The resolver dry run required no replacement of existing packages; `pip check` passed.
No SDK/model/OCR dependency was added or downloaded.

The sandbox prevented even an empty FastAPI TestClient lifespan from starting because
its local event-loop socket plumbing was restricted. The same empty-app check passed
outside that restriction. Backend/full tests then ran with local socket access and
explicit outbound-connect blocking in API tests/workers. Two sandbox-hung diagnostic
runs were stopped; they were not test successes or extraction failures. This environment
limitation is separate from normal localhost service operation.

## Resources and performance

| Measured operation | Result |
|---|---|
| Final preparation, both datasets, including independent rerenders | 43.10 s; peak RSS 105,688 KiB |
| Prepared crop pixels | Oaks 10,558,670; San Gabriel 9,978,724; total 20,537,394 |
| Oaks selected side-extraction timer | 6.367 s; whole worker peak RSS 139,996 KiB |
| San Gabriel selected side-extraction timer | 9.116 s; whole worker peak RSS 148,060 KiB |
| Oaks job/submission/poll/results/reuse round trip | 15.304 s |
| San Gabriel job/submission/poll/results/reuse round trip | 22.525 s |
| Complete final API acceptance wrapper: startup, all 19 previews, two jobs, replays | 68.89 s; parent peak RSS 148,444 KiB |

Pure extraction timers exclude worker admission/startup validation. Round trips include
source integrity and saved-result replay. Measurements overlap regression tests and
source hashing, and caches differ between campaigns; they are not controlled throughput
or accuracy benchmarks. Peak RSS is Linux ru_maxrss for the indicated process, not
whole-host/aggregate tree memory. The cgroup memory ceiling was unavailable.

A preliminary campaign exposed redundant whole-registry validation per metadata call.
The correction retains an independently validated startup attestation only under
matching source/code/input/image digests, and workers independently rerender selected
crops. Added tampering tests support that change. No general speedup ratio is claimed
from campaigns with different selected topics and concurrent workloads.

## Limitations and recommendations

1. **Selection quality is the main demo limitation.** Keyword inventories contain
   unrelated annotations and index entries. Keep them visible as negative examples,
   or have the owner choose from the prepared reviewed samples before presentation.
   Improve single-side support ranking separately; do not create a matching rule engine
   or prefer equal numbers just to make paired examples look consistent.
2. **Only bounded native extraction is enabled.** Raster text, outlined annotations,
   leaders, missing table cells and cropped continuations can remain unread. OCR is
   explicitly not attempted; no whole-document fallback or live model call occurs.
3. **Scope and conditions remain unresolved.** Geometry/PNG validity and same-number
   observations do not establish applicability or professional correctness. Wrong-topic
   and different-scope examples are reported, not silently repaired.
4. **Operational scope is a single trusted local host.** File checksums are not digital
   signatures, the socket patch is not a native-code security sandbox, and no public
   authentication/upload/multi-tenant service is implemented. Linux resource limits and
   explicit interrupted-job states are used; no hard-kill/host-reboot or deliberate
   parser-OOM campaign was performed. Failed jobs do not automatically retry/resume.
5. **Immutable versions can require new preparation.** Code/config changes invalidate
   bindings rather than silently reusing old assets. Old campaigns and job admissions
   remain preserved. API metadata replay rechecks hashes; extraction result replay
   repeats deterministic bounded native verification rather than model inference.

For the frontend, show source previews, native text, canonical status, semantic proposal
status, per-side capability/coverage, omitted content, pairing ambiguity and cached/fresh
labels separately. Use known positive embedment/compaction examples alongside at least
one abstention/false-retrieval example. Keep cloud processing unavailable and make no
compliance or verified-match claims. Further extraction/OCR or matching work requires
its own scope review; no Phase 5 work was started.

## Run the current demo

```bash
projenv/bin/python -m apps.api \
  --sample-root outputs/demo_samples_20261015_v3 \
  --job-root outputs/demo_jobs_20261015
```

Use `http://127.0.0.1:8000/docs` for local endpoint inspection; the future Next.js origin
is `http://localhost:3000`. Open the two dataset `review.html` files locally for previews
and the separate visual review limitations. No frontend has been implemented here.

## Preservation and review state

Final SHA-256 checks found no changes in the 51-file current-task preservation snapshot
or the 1,097-file historical source/report/pilot snapshot. These include the four
original PDFs, plan, owner reports, .env, frozen references, paired input artifacts and
previous consumed Gemini pilot records. Generated PNGs, transcripts, HTML, JSON results
and logs are ignored local runtime artifacts, not repository deliverables.

The feature is ready for owner code/sample review. Main remains at the Phase 4 merge;
no push/merge was performed. A suitable PR title is:
`feat(demo): prepare source-bound dataset samples and add localhost evidence API`.
The PR should describe the optional dependencies, 778 passing tests, both bounded real
runs, native-only capability, conservative statuses and documented selection failures.
