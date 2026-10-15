# Milestone C — frontend validation

Date: 2026-10-15, Asia/Karachi. Branch `feat/demo-frontend`.
Base `93fc1b8` (Milestone B merge PR #13). Implementation: `109839bfb769c22dc1e0f94893f2fdcdc2088bcb`.

## Summary

Implemented and locally validated: all five curated samples, original-page/crop overlays,
real one-click native extraction, authenticated historical reader review and responsive
source/evidence panels. Ready for owner review with the limitations below.

The UI is connected to actual localhost FastAPI data, not extraction fixtures. No new
Gemini inference, metadata request, OCR rerun, whole-document processing, comparison or
compliance decision was performed. Existing Paddle/docTR/Gemini outputs were viewed only
through validated saved artifacts. The one fresh acceptance job used the standard native
routing policy and explicitly skipped unnecessary OCR. It is not a new model benchmark.

## Environment and automated checks

Node 20.20.2; Next 16.4.1; React 19.3.1; TypeScript 5.9.3; Tailwind 4.3.3;
Playwright 1.64.1 with installed local Google Chrome. Existing Python/PyMuPDF/FastAPI
versions and model weights were preserved. Frontend packages were installed only in
apps/web with a committed lockfile. No additional browser/model downloads were required.

- Original complete baseline: 877 tests passed before this milestone, as documented in
  Milestone B. No redundant pre-implementation model run/full suite was initiated.
- Focused new backend suite: **12 passed**, covering four page rotations with actual
  rendered marker positions, large-sheet downsampling, source tampering/oversized geometry,
  exact preview/image hashes, unknown samples, unauthorized page overrides, symlinks,
  public path stripping, missing archives and HMAC-validated read-only replay.
- Complete Python suite: **889 passed in 320.357 s**, wrapper 322.71 s, peak RSS
  459,952 KiB. No failures/skips. Log `/tmp/trace_c_frontend_python_final.log`.
- Frontend synthetic unit/component tests: **21 passed**. These test five cards, filters,
  navigation, backend failure/invalid data, exact sample-only submission, cancel/resume
  transport, partial observations, reader states, geotechnical-v2 absence, evidence
  citations, explicit unauthorized/skipped states, crop transforms and two-axis fit.
- TypeScript, ESLint (zero warnings), formatting and production build: passed.
- Real Chrome browser acceptance: all-five walkthrough passed (campaign 04, 5.0 min; campaign 05, 3.3 min);
  final targeted history/mobile/jobs check passed (campaign 07, 1.5 min)..

Synthetic fixtures stay exclusively under apps/web/tests and are not imported by live
routes. The opt-in browser test uses authorized local datasets and writes ignored private
screenshots/results. External browser requests are blocked. No production fixture or
prebaked transcription was used to populate the interface.

## Real datasets and exact pages

The unchanged manifests under `outputs/demo_samples_curated_02` supply Oaks (three samples)
and San Gabriel (two). Both structural and geotechnical roles appear; all five samples
are single-sided with unresolved applicability, not verified pairs.

| Sample suffix | Dataset / role | Original PDF page | Rotation | Overview pixels |
|---|---|---:|---:|---:|
| e2412160 | Oaks geotechnical design table | 14 | 0° | 1,090,584 |
| 180e834d | Oaks structural foundation notes | 31 | 0° | 1,707,200 |
| 53a5739b | Oaks structural visual annotation | 23 | 270° | 1,707,200 |
| 1de7ff7c | San Gabriel geotechnical bearing/loading note | 20 | 0° | 1,090,584 |
| 6740b33b | San Gabriel structural material/compaction notes | 14 | 0° | 1,828,800 |

For every sample, the browser checks the source document SHA-256, original page and
rotation against the manifest; fetches the real source-page image; verifies the exact
registered SVG polygon from the returned scale/origin; exercises focus and fit; and
captures the original page/crop relation. No background drawing substitute is used.

The real Oaks regression independently asserts page 23, 270°, rectangle [328,346,398,404]
and PDF hash b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af. The original
293×243 crop hash remains cf59d524c1820c8e3b98a4106d74bbba6509f945c43a4f88deba1d01e34cf971.
These are test assertions, not hardcoded application answers or document-specific cropping.

Overview pixel allocations stay below two million; the large-format drawing overview
is 1600×1067 rather than the 77.76-million-pixel 300-DPI sheet. Browser zoom magnifies
that bounded overview; detailed source inspection uses the existing registered crop.
No arbitrary full-resolution PDF download or high-resolution outside-crop tiles exist.

## Actual extraction and historical review

The real UI run selected San Gabriel structural page 14 and submitted only its sample ID.
Job: `job-3e998cd232a1028b21476aaa`. Campaign 04 recorded `reused=false`, real queued/stage
progress and completed native extraction/verification/structural v2. Paddle/docTR were
SKIPPED_BY_ROUTING because native text was reliable. Gemini was NOT_AUTHORIZED.
There were **zero cloud requests**. Returned canonical v1 records: compaction FOUND,
concrete strength FOUND and reinforcement ABSTAIN; four structural semantic candidates
remain proposals. FOUND means software grounding, never professional approval.

Evidence clicks draw original citation polygons and focus the source. The mobile view
switches Source/Evidence without replacing source or results. Actual desktop 1440×1000
and mobile 390×844 screenshots were inspected; horizontal overflow was checked at mobile.
Saved replay remains explicitly labeled and no browser model selection/consent exists.
Cancellation/resume transport and backend behavior are covered by focused/original tests;
a long-running real OCR job was deliberately not created just to demonstrate cancellation.

The consumed Gemini job `job-fa670b7af5600328c6128a2b` is accessible through the historical
API, which validates HMAC, code/model/source/crop bindings and original provider exports.
The UI displays its three real proposals and unchanged boxes. The actual source shows
4.5%; old Paddle/docTR observations show 5%; the historical Gemini proposal shows 4.5%.
The UI does not hardcode those readings. Its unchanged model box exposes the known
full-glyph enclosure defect; valid coordinates are not displayed as accurate localization.
All visual proposals remain REVIEW_REQUIRED / VISUAL_PROPOSAL_ONLY. The original
admission remains consumed and no historical job exposes retry/resume controls.

## Visual QA and corrections

Early local test campaigns are preserved, including failed/interrupted attempts.
The first browser wait was too short for source validation; later checks explicitly
wait for source data/image responses and navigation completion. The DOM audit found
wrapped-select labels included option text; explicit accessible names resolved the
filter-selection stall. No extraction rule or test reference answer was changed.

Manual screenshot review caught width-only fitting that could crop the displayed full
page vertically. Fit page now uses both viewport axes, has a pure geometry regression,
and the final browser checks actual SVG width/height against its viewport. Hidden mobile
panels do not reset the stored viewport to zero. Source content loads before the slower
historical listing. Pixel/glyph/model boxes themselves were not repaired or expanded.

Screenshots and actual acceptance records remain local under
`outputs/demo_frontend_validation_04/` (fresh native job),
`outputs/demo_frontend_validation_05/` (all-five complete-page recheck), and
`outputs/demo_frontend_validation_07/` (final history/mobile review).

The campaign-05 screenshot also exposed a misleading backend-error banner caused by a
slow history listing. History requests now deduplicate while in flight and archive
availability is reported separately. Two new offline tests cover this boundary. The
final targeted browser assertion checks application error notices specifically; Next.js
adds an empty accessibility route announcer with role=alert, which is not an app error.

## Safety, integrity and limitations

SHA-256 preservation audit: **200 of 200 files unchanged**, including .env, owner reports,
original PDFs, curated manifests/images, historical jobs and consumed Gemini admissions.

Only the original SVG branding is in public assets. Private PDFs, PNGs, API JSON, screenshots,
node_modules, compiled bundles, model weights and job/pilot stores are excluded from Git.
No credentials were read by frontend code or placed in NEXT_PUBLIC configuration.
The new workspace API strips source filesystem/configuration/consent paths from JSON;
original canonical files and original API launchers are unchanged. Source pages are
manifest-selected only, source-hash checked, bounded and localhost-served with no-store.

This is a local trusted-operator application, not a public authenticated/multi-tenant
service. No full WCAG, cross-browser, pen-test or engineering accuracy certification
is claimed. Keyboard focus, accessible control names, desktop/mobile layouts and basic
navigation were checked; broader assistive-technology audits remain future work.
Historical artifact validation hashes sources/models and can take time. Stage runtimes
are backend journal values, not fresh provider-latency measurements; raw validated
provider telemetry is available in the API. Overviews intentionally lose small lettering
at whole-page fit. Outside the registered crop, high-resolution tiling is not provided.
Gemini localization/partial-context and the existing geotechnical paragraph seam remain
known backend/model limitations; this frontend does not silently correct them.

**Recommendation: CONDITIONAL GO for owner review and a local supervisor demonstration.**
Use the approved data and explicit fresh/cache/history labels. It is suitable for showing
source traceability, real stage decisions and review states, not automatic engineering
approval, complete extraction, compliance or generalized model accuracy. No push, merge,
new cloud inference or Phase 5 work was performed.

The final targeted screenshots were taken immediately after evidence selection; smooth
page panning may still be in progress in those captures. Campaign 05 separately waits
for the selected polygon center inside the source viewport before recording it.
At a different responsive viewport size, use Focus observation again or Fit page to
recenter the source; the model polygon itself is never modified.

## Local startup connection correction

A subsequent operator session reproduced `Backend unavailable` at the Next.js-advertised
`http://127.0.0.1:3000` URL. The same backend returned HTTP 200 and all five samples at
`http://localhost:3000`; browser diagnostics showed a rejected CORS preflight for the
numeric-loopback origin. The workspace wrapper now allows exactly those two origins.
Other ports (including 3001), external hosts, lookalike domains and null origins remain
blocked. Legacy API configuration and extraction engines are unchanged.

Focused workspace tests: **13 passed in 5.839 s**, including both successful preflights
and negative-origin checks. The full Python suite was not redundantly rerun for this
workspace-only middleware setting; the earlier 889-test result applies to the original
implementation. No extraction, OCR or cloud inference was initiated for this correction.

After restarting both local servers, real Chrome checks passed at both allowed origins:
overview and sample library each rendered five cards and zero application error notices
(four successful page/origin combinations). No extraction submission was made.
