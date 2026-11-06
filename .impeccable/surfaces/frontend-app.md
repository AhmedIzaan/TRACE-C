---
version: 1
slug: "frontend-app"
primary_target: "frontend/app"
related_targets: []
---

# Surface brief: reviewer workspace (frontend/app)

Scope: all pages of the reviewer app. Mode: Operate. World pinned by the user: IBM Carbon (DESIGN.md). Build path: code-first (no image generation).

Task: a reviewer opens a project, sees what the extraction is unsure about, and checks each item against the page image with its box drawn. Frequency: long daily sessions, wide monitors. Important states: loading, running job, failed step, empty (step not run), low/medium confidence, flags, unresolved links.

## Direction contract

THESIS: The checking list and the page stay on screen together. Doubt (low confidence, flags, unresolved) is sorted and marked first; nothing else competes. Refuses the dashboard-of-cards arrangement.

OWN-WORLD: Carbon product UI. White canvas, #f4f4f4 side-nav and panels, 1px #e0e0e0 hairlines, 0px radius, IBM Plex Sans (300 for page titles, 400/600 body), Plex Mono only for sheet numbers, page refs and box coordinates. IBM Blue #0f62fe only for primary actions, links, focus, current selection. Status uses green/yellow/red with a shape and a word, never colour alone. No shadows.

STORY: The reviewer sees which items need a look, clicks one, sees the exact box on the drawing, marks it as seen, moves to the next with the keyboard.

FIRST VIEWPORT: 48px top bar (product, project breadcrumb, search). 256px side-nav (Overview, Sheets, Reports, References, Notes) with count of items needing review per section. Main: page title at 32px/300, a one-line tab-free summary, a dense table. Selecting a row opens a right-hand viewer panel (about 45% width) with the page image, drawn boxes and an "On this page" list.

FORM: Carbon UI shell with side-nav and split list/viewer. Seed: pinned by user, no roll.

MOTION: productive Carbon timing (110-240ms, ease-out). Viewer panel slides in; box outlines draw in on selection and pulse once; table rows fade in on first load with short stagger; skeletons while loading; progress bar for jobs. Respect prefers-reduced-motion.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
