---
version: 1
slug: "frontend-app-welcome-page-tsx"
primary_target: "frontend/app/welcome/page.tsx"
related_targets: []
---

# Surface brief: platform landing page (frontend/app/welcome)

Scope: the public page for the platform itself, not a county's page. Mode: Persuade. World: established (IBM Carbon plus the TRACE-C identity, DESIGN.md). Build path: code-first (no image generation); the page's own drawn sheet carries the art, stock photography stays subordinate and sourced.

Audience and job: a county building official or plan-review lead deciding whether to run a pilot (secondary: an applicant who typed the bare domain). They should believe that every finding comes with a place and that their staff stay in charge, and then open the demo county or write about a pilot.

Proof and content: only what exists today (docs/TICKETS.md). No customers, prices, benchmarks, certifications or accuracy numbers. Every sheet and finding shown is synthetic and labelled so. The pilot address comes from NEXT_PUBLIC_PILOT_EMAIL; unset means only the demo-county button.

Unresolved: the user has not picked between compositions; "the live review desk" is built because the handoff recommends it. Alternates not built: one drawing sheet with one trace; the stamp.

## Direction contract

THESIS: A finding is traced to a box on a sheet, so the page proves it by doing it: the first viewport is the product working, not a screenshot of it. Refuses the split hero (copy left, screenshot right) and the row of equal icon cards.

OWN-WORLD: Carbon white and grey with ink hairlines, IBM Plex Sans 300 for display at large size, Plex Mono only for sheet codes and counts. The one blue appears only on the box that was found, where you are, and the primary action. Sections read as a drawing set: a 2px ink rule with a title-block code (G-101, G-102) at its right end, definition-style rows, no cards. A full-bleed ink close.

STORY: The visitor sees a finding selected, a blue box land on the exact place, confirms it and watches the checking bar fill and a corrections letter become ready. They learn that a person decides every finding, then that applicants and counties each get a plain, real set of tools, and they act.

FIRST VIEWPORT: Slim bar (lockup left, section links and staff log in right). Headline across the top, light and large (up to 76px), one supporting sentence, the primary action and a quiet second. Below, full width, the desk: findings list on the left (3 rows, doubt first), a synthetic drawing sheet on the right with the box and a straight trace line from the selected row to it, and a segmented bar reading "2 of 3 left to check". First finding selects itself after about a second; user input stops that.

FORM: The roll's lead, "the live review desk" (position 1 of the ordered list). seed: 5a704d4335b79f87

MOTION: the trace line draws, the box slides to the next place and lands; rows settle when decided; when all are decided the sheet turns into the corrections letter; each section rule draws in as it enters (scroll-scrubbed, so it also reverses on scroll back). Reduced motion shows the end states.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
