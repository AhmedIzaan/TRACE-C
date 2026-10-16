# Milestone D — UI polish and execution journal

Date: 2026-10-15. Branch: `feat/demo-frontend`. Starting HEAD: `9c00b96`.
Changes remain uncommitted for owner review. No branch switch, push or merge.

## Scope and initial findings

This is a frontend presentation change. The existing FastAPI services, extraction engines, source coordinates, consent policy, request accounting and canonical outputs are unchanged.

Browser inspection of the previous production UI confirmed:

- Body text was 14px; many source, status, pipeline and evidence labels were only 8–11px.
- Pipeline rows lacked a strong active-state hierarchy and placed timestamps, IDs and reader details alongside primary information.
- Evidence fields and source citations were too small for comfortable review.
- Mobile overrides reduced typography further; some controls were small touch targets.
- Navigation used inconsistent text glyphs. Source and evidence panels needed clearer spacing and surface hierarchy.

The original TRACE-C logo, navy/slate/teal identity, prepared samples and prominent extraction action were retained.

## Typography and design system

Primary body text is 16px with 1.6 line height and a local system-font stack; there is no font CDN. Descriptions and reader transcriptions use 16px, section headings about 21–23px, card headings 18–20px and workspace titles 28–29px. Technical metadata is generally 13–14px. Small decorative brand/topbar labels remain smaller; important evidence is not reduced to fit mobile.

Shared tokens include ink, navy, muted slate, teal, borders, surface background, 12px surface radius, restrained shadow, 180ms transition timing and body/metadata/secondary type tokens. Spacing follows an 8px basis. Existing duplicate declarations were consolidated while retaining the responsive cascade.

Cards have subtle borders/shadows, consistent radii and focus/hover feedback. The primary button retains its exact **Run Extraction Pipeline** label, 52px minimum height and strong teal contrast. Its spinner appears only during a real submission or active job. The original editable logo and favicon are unchanged; navigation now uses a small consistent local SVG icon set, with `aria-current` on the active link.

## Pipeline presentation and truthful motion

The execution journal is a vertical timeline with an icon rail and readable stage cards. It preserves the backend's supplied plan order, including evidence extraction preceding Gemini where the backend plans that order. No artificial sequential dependency or progress percentage was introduced.

| Backend state | Presentation |
| --- | --- |
| QUEUED / unreported planned stage | Clock, neutral card, awaiting report |
| RUNNING | Teal activity icon, subtle pulsing ring and active card border |
| SUCCEEDED | Static checkmark and restrained green/teal |
| FAILED / INTERRUPTED / CANCELLED | Warning icon and error treatment |
| REVIEW_REQUIRED / PARTIAL / AMBIGUOUS | Review treatment and explicit status |
| NOT_AUTHORIZED / DEFERRED / NOT_APPLICABLE / SKIPPED_BY_ROUTING | Pause icon, explicit non-success state |

Running elapsed time derives only from a reported server `started_at` timestamp. The clock is isolated in a small child component and stops on completion. Completed duration uses the reported `runtime_seconds`; missing timing stays absent. Wall-clock elapsed is not an estimate of completion or CPU time.

Execution kind, reported reason and status remain visible. Reader identity, source-observation count and timestamps are available under **Stage details**. Reader internals/configuration are not dumped into the journal. A polite live region changes with the job/active-stage identity, not each elapsed tick.

Only active indicators, genuinely pending loading skeletons and busy submission indicators animate. Completed stages do not spin. Reduced-motion CSS disables all animations/transitions; source focusing also honors the browser's reduced-motion preference. No animation changes source/model coordinates.

Gemini remains a server-orchestrated stage. No model-selection or authorization control was added. A blocked stage explicitly states that the provider did not execute.

## Dashboard, sample library and evidence

The overview adds a direct sample-library action and an independently loaded recent-runs table. Dataset/sample/role counts come from the existing API. Recent history can remain loading or unavailable without blocking the library.

All five actual curated samples remain accessible. Filters, authentic API thumbnails, dataset/role/page identity, source-validation labels and context limitations remain intact. Cards now use readable titles, wrapped filenames, consistent previews and a clearer workspace link. No private images were copied into public assets.

The source/evidence workspace retains original-page and magnified-crop views, source-linked selections, fit/focus controls and history separation. Wider screens retain the split layout. Intermediate widths stack panels; mobile uses the existing Source/Evidence switch without unmounting the source viewer.

Evidence cards distinguish parameters, source quotations, quantities/units, qualifiers, applicability and source citations. Raw/normalized values are emphasized. Structured objects are retained exactly under expandable details instead of dominating the initial view as JSON. Missing fields still say **Not recorded**. Reader transcriptions use 16px text and legitimate recorded confidence remains clearly separate from engineering verification.

Status tooltips explain FOUND, ABSTAIN, ambiguous, partial and proposal-only states. FOUND remains software source grounding, not engineering approval. Gemini observations remain REVIEW_REQUIRED / VISUAL_PROPOSAL_ONLY. No geotechnical semantic-v2 capability was added. Historical reader outputs are loaded from the authenticated backend archive, never hardcoded into production components.

## Loading, errors and accessibility

Loading skeletons have a screen-reader loading status. Connection failures retain a visible retry action. Queued, partial, interrupted, no-evidence and unauthorized states remain explicit. History loading does not hide the primary action.

Evidence tabs now support ArrowLeft/ArrowRight/Home/End and roving focus. The results panel has an associated tab label. Existing focus outlines and skip link are retained. Most action/control targets are at least 44px; buttons and selects retain readable text. Status icons and labels communicate meaning beyond color. This is practical accessibility work, not a formal WCAG certification.

## Exact files

Modified:

1. `apps/web/app/globals.css`
2. `apps/web/components/evidence.tsx`
3. `apps/web/components/jobs.tsx`
4. `apps/web/components/library.tsx`
5. `apps/web/components/pipeline.tsx`
6. `apps/web/components/shell.tsx`
7. `apps/web/components/source-viewer.tsx` — reduced-motion scroll behavior only; coordinate arithmetic unchanged.
8. `apps/web/components/ui.tsx`
9. `apps/web/components/workspace.tsx` — real busy indicator only; submission/polling contracts unchanged.

Created:

10. `apps/web/components/icons.tsx`
11. `apps/web/lib/tabs.ts`
12. `apps/web/tests/pipeline-polish.test.tsx`
13. `apps/web/tests/browser/polish.spec.ts`
14. `docs/demo/DEMO_UI_POLISH_REPORT.md`

No dependency, backend, extraction, model, manifest, benchmark, original PDF or historical provider-output changes.

## Automated validation

Baseline: **32 frontend tests passed**.

Final checks:

```bash
cd apps/web
TRACE_C_VISUAL_FIXTURES=../../outputs/demo_ui_polish_01 npm test
npm run typecheck
npm run lint
npm run format:check
npm run build
npx playwright test tests/browser/polish.spec.ts
```

- Component/API tests: **50 passed** (18 additional tests).
- TypeScript, ESLint and Prettier: passed.
- Production webpack build: passed; existing application routes preserved.
- Browser acceptance: **4 checks passed** across two terminal runs: the five-sample/source-page check (1.6 minutes), followed by the three saved-history/synthetic-motion/error-state checks (3.9 minutes). No test failures remain. The long combined invocation was interrupted after its first check; the remaining checks were completed separately.
- Python suite not repeated: no backend/extraction interfaces changed, as requested for this presentation task.

New coverage includes backend plan ordering, pending/running/completed transitions, timestamp-derived elapsed time, absent timestamp behavior, all held/error/review states, no fabricated progress bars, expandable safe reader metadata, stable live announcements, status explanations, structured values, keyboard tabs and reduced-motion rules. Existing tests continue to cover all-five sample discovery, extraction-button availability, duplicate-click prevention, exact submission contract, polling/partial results, history separation and all-four-rotation coordinate transforms.

## Real browser review and screenshots

Chrome/Playwright uses the production frontend and actual FastAPI workspace factory. For this task only, a temporary launcher passes an explicitly disabled `VisualService`, a fresh empty job root and the existing authenticated archive. This avoids loading the normal owner-approved live policy. The temporary launcher is outside the repository; production launch behavior is unchanged.

All external browser traffic and API writes are blocked in the new visual tests. No extraction POST, OCR inference, Gemini call or whole-document OCR was initiated. Authentic source-page preview rendering and saved-result validation are local read-only operations.

Before screenshots: `outputs/demo_ui_polish_01/before/`:

- `overview.png`, `library.png`, `workspace.png`, `historical.png`, `mobile.png`.

After screenshots: `outputs/demo_ui_polish_01/after/`:

- `overview-desktop.png` — real counts and authentic crops.
- `library-{1440,1280,1024,768,390}.png`.
- `workspace-desktop.png`, `workspace-{1440,1280,1024,768,390}.png`, `workspace-mobile-evidence.png`.
- `completed-evidence.png`, `partial-results.png`, `historical-doctr.png`, `historical-gemini-source.png`, `historical-mobile.png`, `backend-unavailable.png`.
- `library-mobile-viewport.png` and `workspace-mobile-viewport.png` retain native mobile viewport scale for readability review.
- `source-grounded-evidence-viewport.png` and `source-grounded-evidence-full.png` show genuine San Gabriel v1 records and source-citation navigation.
- `synthetic-running-{1440,1280,1024,768,390}.png` and `synthetic-reduced-motion.png` are **isolated synthetic component tests**, explicitly labelled on-screen. They are not real extraction runs and contain no engineering evidence.

The synthetic fixture is generated only with the explicit `TRACE_C_VISUAL_FIXTURES` environment variable. It is static test markup, not a production route or source of application data. Its running-state screenshot does not claim a fresh model call. Unit tests separately verify elapsed-time updates.

The first browser pass exposed a stopped QA backend and a strict-mode selector collision with Next.js's own route-announcer alert. The QA server was restarted in a separate terminal and the test selector narrowed to the application's error notice. No engine workaround or lowered validation was used.

## Integrity, performance and limitations

No animation library, external font, image asset library or new dependency was added. Stage clocks rerender only their own small child; the source viewer's geometry and React identity stay stable during polling. Preview resolution limits and backend source validation are unchanged. Tables scroll within their own container. No frontend speedup or engineering-accuracy claim is made.

A preservation comparison verified 200 existing owner/source/historical files unchanged, including `.env`, original sources, curated artifacts and prior Gemini admissions. The owner-approved current Gemini policy is also checked unchanged. Generated screenshots/test artifacts remain ignored locally and are not intended for Git.

Remaining limitations:

- This is a local supervisor workspace, not a public multi-user deployment.
- Real pending extraction motion was reviewed through a clearly isolated synthetic component; no fresh real inference was performed for this milestone.
- Historical/source validation can take time. The frontend displays actual loading rather than inventing progress or bypassing integrity checks.
- Engineering drawing glyphs remain small in a bounded full-page overview; focus/zoom and the magnified authentic crop are necessary.
- Existing reader errors, ambiguity and the historical Gemini localization defect are preserved.
- No formal screen-reader, contrast certification or broad browser-engine audit was performed.
- Fresh OCR/Gemini throughput and end-to-end inference readiness were not re-evaluated by a UI-polish task.

## Final review outcome

The Chrome walkthrough passed at 1440×900, 1280×800, 1024×768, 768×1024 and 390×844. No page-wide horizontal overflow was found in the library, workspace, saved reader review or isolated running fixture. All five sample pages retain a usable primary action; source polygons match independently calculated mappings from the actual source-page API metadata. The Oaks annotation sample is verified as page 23, rotation 270°.

Authentic saved runs reviewed:

- Completed OCR job: `job-3083cf17b8daa357253e0f3f`. The timeline correctly preserves the historical NOT_AUTHORIZED Gemini stage rather than showing it as successful. No canonical v1 evidence was established in that run.
- Partial run: `job-25422744689219d014b9c987`. Partial processing remains explicit.
- Historical Gemini run: `job-fa670b7af5600328c6128a2b`. Backend-validated reader observations show PaddleOCR/docTR `5%` and Gemini `4.5%`. The proposal remains REVIEW_REQUIRED. Its PDF polygon was compared numerically to the rendered overlay using the real overview transform; its pre-existing incomplete glyph enclosure was retained and visually inspected.

A further read-only San Gabriel review opened `job-712a4132237e861239c5fb2a` and inspected three authentic v1 cards: one ABSTAIN and two FOUND. A source-citation click selected the original-page/crop overlays. The original-page PNG returned HTTP 200 and finished downloading before the final capture. Smooth pan completion timing was not benchmarked. These are saved, authenticated results, not new inference. See `after/evidence-review.json` and the source-grounded evidence screenshots.

Local review records: `after/source-pages.json`, `after/saved-review.json`. There were zero attempted API writes in the browser tests and zero job directories created in the fresh QA store. The active pulse is present only on the isolated fixture's RUNNING stage and is disabled under reduced-motion emulation. Complete/skipped stages do not animate.

Recommendation: **GO for owner review of the polished local UI**, with the documented history-validation latency and existing model/source-interpretation limitations. This does not certify fresh inference availability, engineering correctness or production readiness. No new cloud authorization is created by this milestone.

Final cleanup: both QA servers were stopped and ports 3000/8000 were verified free. Final preservation checks again passed for all 200 tracked-in-the-preservation-snapshot owner/source/historical files and the current owner-approved provider policy. The separate QA job store contains zero extraction jobs. `git diff --check` passes; nothing is staged or committed. The three pre-existing untracked owner documents remain untouched.
