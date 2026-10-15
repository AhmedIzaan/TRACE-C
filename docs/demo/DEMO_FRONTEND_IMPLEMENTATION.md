# Milestone C — source-grounded evidence workspace

Date: 2026-10-15, Asia/Karachi. Branch: `feat/demo-frontend`.
Base: `93fc1b8`, fetched main containing Milestone B merged in PR #13.
Implementation commit: `109839bfb769c22dc1e0f94893f2fdcdc2088bcb`.

## Delivered architecture

The real Next.js App Router application lives in `apps/web`. Routes are `/`, `/samples`,
`/samples/[sampleId]`, `/jobs` and `/jobs/[jobId]`. TypeScript contracts and a typed API
client consume actual FastAPI responses. There are no application evidence fixtures.
All five single-sided samples come from the authorized curated manifest. Dataset, role
and topic filters retain the entire library; UI titles describe manifest layout/concepts.
Counts are derived from API responses. These samples are never described as verified pairs.

Server layouts/pages provide branding, metadata and route structure. Client components
own fetching, filters, viewers, polling and review. Source data is fetched locally;
there are no external fonts, analytics, image services or cloud model requests.

The application has an original editable geometric C/trace-point SVG symbol and TRACE-C
wordmark. The symbol appears in navigation/loading and the SVG favicon. A navy sidebar,
light neutral workspace, controlled teal accents, restrained borders, source canvases,
review badges and compact tables form one coherent light theme. Tailwind 4/PostCSS,
CSS tokens and reusable components are used; no animation library or heavy UI kit added.
Reduced-motion settings, focus outlines, skip navigation, named controls and keyboard
buttons are included. No general WCAG certification is claimed.

## API integration and one-click jobs

The frontend calls the existing datasets, samples, preview, extraction, status, results,
cancel and resume endpoints. POST extraction contains **only sample_id**. Browser inputs
cannot select models, file paths, thresholds, provider credentials or consent.

`src/demo_workspace/api.py` is a small wrapper around the existing Milestone B factory.
Run it with `projenv/bin/python -m src.demo_workspace.api`. It preserves localhost binding, narrow CORS and request/error handling.
The workspace allows exactly http://localhost:3000 and http://127.0.0.1:3000,
covering both local Next.js URLs without permitting other ports or external origins. It adds:

- GET `/api/v1/samples/{sample_id}/source-page`: validated overview metadata.
- GET `/api/v1/samples/{sample_id}/source-page/image`: bounded original-page PNG.
- GET `/api/v1/workspace/jobs`: current and compatible historical jobs.
- GET `/api/v1/workspace/history/{job_id}/results`: read-only validated replay.

Original module files, render/OCR schemas, evidence rules, semantic algorithms, provider
transport and checkpoint contracts were not modified. Legacy API launchers remain
available. The new wrapper strips filesystem/authorization/configuration paths from its
JSON display projection; canonical artifacts and canonical statuses remain unchanged.

Polling uses real backend stages and terminal states, with partial observations where
available. Queued/running/succeeded/failed/interrupted/not-applicable/not-authorized/
deferred/skipped states stay distinct. There is no estimated completion percentage.
Cancellation/resumption apply only to supported current jobs; historical records are
read-only. Fresh inference, compatible cache and saved delivery remain distinguishable.
Source rendering begins independently of the slower historical-run listing. Concurrent
history-list requests share an in-flight promise (no completed-response cache). History
validation has a bounded 90-second timeout; its unavailable warning is independent of
source/extraction errors, so a slow archive cannot mislabel a successful current run.

## Original-page rendering and geometry

`source_pages.py` reuses source/crop identity validation and PyMuPDF. Original page number,
PDF hash, rotation and crop are derived solely from the registered manifest. No browser
page/path/crop override is accepted. Hashes are verified before and after rasterization.
Rendering uses existing bounded subprocess supervision, one renderer at a time, a
10-second region deadline and 512-MiB sampled worker limit. Overviews are at most 1600
pixels on the longest side, two million pixels total and eight million PNG bytes.
A six-entry memory cache is source/page-bound; source validation precedes every delivery.

Existing OCR RenderConfig supports only 300/400 DPI. Using it for a whole engineering
sheet would allocate an unnecessarily large raster. A separate explicit display-only
`TRACE_C_SOURCE_OVERVIEW_V1` records the original page geometry, actual raster dimensions,
scale, pixel origin, source/image hashes and rotation. It is not accepted as OCR metadata
and does not weaken the original rendering contract or resource budgets.

For already-rotated PDF coordinates, the page transform is:

`pixel_x = pdf_x * scale_x - pixel_origin_x`, likewise Y.

PyMuPDF supplies the displayed page rotation; the client never rotates those coordinates
again. Page and crop images plus their polygons share SVG viewBoxes, so CSS scaling and
zoom/pan apply to both together. Crop overlays use the registered RenderMetadata scales
and integer origin. Model boxes are never clamped, enlarged or repaired.

Fit page uses min(viewport_width/image_width, viewport_height/image_height), including
portrait pages. Focus centers the selected original polygon, and scroll/pan is bounded
by the viewport. Evidence clicks select actual original token/proposal polygons.
The full-page overview is intentionally limited-resolution; the separately registered
300-DPI crop supplies detail. Arbitrary high-resolution tiles outside approved crop
regions are not implemented. Both source and evidence panels remain mounted when
switching mobile tabs, preserving review context.

## Historical Gemini and evidence safety

`archive.py` uses the existing Jobs HMAC/source/model/code/result validators without
starting a queue, worker or inference. Historical keys must already exist; missing keys
are never recreated. For visual proposals, existing validate_export additionally checks
provider artifacts, checkpoint bindings, normalized coordinates and exact source/crop.
Only sanitized, validated outputs are returned. Provider telemetry is retained in the
API response where present; the UI does not infer monetary costs or accuracy from it.

Saved native/Paddle/docTR/Gemini observations are independent hypotheses. Reader agreement
is explicitly not proof of correctness. v1 FOUND records, structural v2 proposals and
visual REVIEW_REQUIRED / VISUAL_PROPOSAL_ONLY states remain separate. Geotechnical v2
is explicitly unsupported. No comparison/compliance or automatic engineering approval
was added. The consumed Oaks Gemini pilot is never rerun. The workspace factory always
uses a default unauthorized VisualService and exposes no live-enablement input.

## Files and operation

Added `src/demo_workspace/{__init__,api,archive,source_pages}.py` and
`tests/demo_workspace/{__init__,test_workspace}.py`.
Added `apps/web/`: App Router pages/layout/error/loading handling; components for brand,
shell, library, source viewer, pipeline, workspace, evidence and jobs; API/types/geometry
helpers; SVG mark; synthetic unit fixtures/tests and an opt-in real browser walkthrough;
locked frontend dependencies and build/lint/format/test configuration; generated local
Next.js AGENTS.md and README. Exact manifest: `git diff --name-only origin/main`.
Added this report and `DEMO_FRONTEND_VALIDATION.md`. No private PDF, PNG, model weight,
API key, runtime result, historical owner report or consumed admission is included.

See `apps/web/README.md` for startup. Node 20.20.2 was available; Next 16.4.1, React 19.3.1,
Tailwind 4.3.3 and Playwright 1.64.1 were installed in this isolated frontend, with a
lockfile. Existing Python/global dependencies were unchanged. API origin is configurable
only through the nonsecret NEXT_PUBLIC_API_ORIGIN build environment variable.

## Exact created files

All implementation paths are new; no pre-existing application file was modified.

- `apps/web/.gitignore`
- `apps/web/AGENTS.md`
- `apps/web/README.md`
- `apps/web/app/error.tsx`
- `apps/web/app/globals.css`
- `apps/web/app/jobs/[jobId]/page.tsx`
- `apps/web/app/jobs/page.tsx`
- `apps/web/app/layout.tsx`
- `apps/web/app/loading.tsx`
- `apps/web/app/not-found.tsx`
- `apps/web/app/page.tsx`
- `apps/web/app/samples/[sampleId]/page.tsx`
- `apps/web/app/samples/page.tsx`
- `apps/web/components/brand.tsx`
- `apps/web/components/evidence.tsx`
- `apps/web/components/jobs.tsx`
- `apps/web/components/library.tsx`
- `apps/web/components/pipeline.tsx`
- `apps/web/components/shell.tsx`
- `apps/web/components/source-viewer.tsx`
- `apps/web/components/ui.tsx`
- `apps/web/components/workspace.tsx`
- `apps/web/eslint.config.mjs`
- `apps/web/lib/api.ts`
- `apps/web/lib/geometry.ts`
- `apps/web/lib/types.ts`
- `apps/web/next.config.mjs`
- `apps/web/package-lock.json`
- `apps/web/package.json`
- `apps/web/playwright.config.ts`
- `apps/web/postcss.config.mjs`
- `apps/web/public/trace-c-mark.svg`
- `apps/web/tests/api.test.ts`
- `apps/web/tests/browser/finish.spec.ts`
- `apps/web/tests/browser/live.spec.ts`
- `apps/web/tests/fixtures.ts`
- `apps/web/tests/setup.ts`
- `apps/web/tests/workspace.test.tsx`
- `apps/web/tsconfig.json`
- `apps/web/vitest.config.mjs`
- `src/demo_workspace/__init__.py`
- `src/demo_workspace/api.py`
- `src/demo_workspace/archive.py`
- `src/demo_workspace/source_pages.py`
- `tests/demo_workspace/__init__.py`
- `tests/demo_workspace/test_workspace.py`
- `docs/demo/DEMO_FRONTEND_IMPLEMENTATION.md`
- `docs/demo/DEMO_FRONTEND_VALIDATION.md`

## Prepared pull request

Base: `main`. Compare: `feat/demo-frontend`.

Title: **feat(demo): add source-grounded evidence review workspace**

Summary: Add a professional Next.js workspace for all five curated samples, original-PDF
page/crop overlays, one-click backend jobs and separate canonical/semantic/model review.
Extend the API read-only for bounded page previews and authenticated historical replay.

Validation: 889 Python tests, 21 frontend tests, typecheck/lint/format/build, actual
localhost desktop/mobile walkthrough and source-coordinate checks. Existing extraction
engines and consumed pilot records remain unchanged; no new cloud requests.

Limitations: local trusted-operator demo, bounded overview resolution, historical
validation latency and existing model localization defects. No engineering approval,
matching or compliance claim. Push/merge remains owner-controlled.
