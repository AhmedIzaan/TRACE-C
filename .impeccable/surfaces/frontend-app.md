---
version: 1
slug: "frontend-app"
primary_target: "frontend/app"
related_targets: []
---

# Surface brief: reviewer workspace (frontend/app)

Scope: all pages of the reviewer app. Mode: Operate. World pinned by the user: the Cohere-derived system in DESIGN.md (adopted 27 Nov; it replaces every earlier system). Build path: code-first (no image generation).

Task: a reviewer opens a project, sees what the extraction is unsure about, and checks each item against the page image with its box drawn. Frequency: long daily sessions, wide monitors. Important states: loading, running job, failed step, empty (step not run), low/medium confidence, flags, unresolved links.

## Direction contract

THESIS: The checking list and the page stay on screen together. Doubt (low confidence, flags, unresolved) is sorted and marked first; nothing else competes. Refuses the dashboard-of-cards arrangement.

OWN-WORLD: the DESIGN.md system for product UI. White canvas, white cards and fields with 1px #d9d9dd hairlines, 8px cards and 4px fields, soft-stone #eeece7 surfaces, Inter (400 body at 16px, 500 labels and buttons, light headings), Source Code Pro for sheet numbers, page refs and box coordinates. The one action is the near-black pill (#17171c, white text). Coral #ff7759 marks what was found and where you are; links are ink and underlined; the action blue #1863dc shows on hover only. Status colours (green, yellow, red, purple) are state only, always with a word or icon.

STORY: The reviewer sees which items need a look, clicks one, sees the exact box on the drawing, marks it as seen, moves to the next with the keyboard.

FIRST VIEWPORT: 56px white top bar (product, project breadcrumb, search). 240px side-nav (Overview, Sheets, Reports, References, Notes) with count of items needing review per section. Main: page title at 32px/400, a one-line summary, a dense table. Selecting a row opens a right-hand viewer panel (about 45% width) with the page image, drawn boxes and an "On this page" list.

FORM: DESIGN.md product UI shell (white canvas, hairline cards) with side-nav and split list/viewer. Seed: pinned by user, no roll.

MOTION: productive timing (110-240ms, ease-out). Viewer panel slides in; box outlines draw in on selection and pulse once; table rows fade in on first load with short stagger; skeletons while loading; progress bar for jobs. Respect prefers-reduced-motion.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
