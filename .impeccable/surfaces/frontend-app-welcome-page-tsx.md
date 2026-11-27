---
version: 1
slug: "frontend-app-welcome-page-tsx"
primary_target: "frontend/app/welcome/page.tsx"
related_targets: []
---

# Surface brief: platform landing page (frontend/app/welcome)

Scope: the public page for the platform itself, not a county's page. Mode: Persuade. World: the founders' PostHog-derived system plus the TRACE-C identity (DESIGN.md), adopted app-wide on 27 Nov. Build path: code-first (no image generation); drawn sheets carry the art. Redo of the first build, which read as too technical, too cluttered and weak at converting.

Audience and job: a county building official or plan-review lead, not a developer. They should understand in one breath what they get (the mismatch found, the re-reading skipped, the decision kept), believe that staff stay in charge, and take one low-friction action: ask about a pilot (short form that opens a prefilled email to NEXT_PUBLIC_PILOT_EMAIL, shown only when set) or open the demo county (no sign-up).

Proof and content: only what exists today (docs/TICKETS.md). No customers, logos, prices, benchmarks, certifications, accuracy or time-saved numbers, because none exist. Every sheet, finding and county shown is synthetic and labelled so. Plain words first; technical detail (the checks, data, access) lives behind questions.

Conversion devices: a three-beat benefit headline; one primary action repeated (hero, sticky bar after the hero, closing form); risk-reversal microcopy under the buttons; a lower-commitment second action (demo county); objections answered in a short accordion; a 3-field form; a signature scroll sequence that shows the result instead of describing it.

Unresolved: no testimonials or customer proof exist; add real ones when they do. Pilot address not known.

## Direction contract

THESIS: Show a Monday morning changing: a stack of PDFs becomes a short list of boxed findings, a person decides, a letter goes out. Refuses the feature tour (rows of capabilities, a dashboard screenshot, equal icon cards) and the demo-first technical desk of the first build.

OWN-WORLD: the DESIGN.md system: warm cream canvas (#eeefe9), white cards with 1px olive hairlines and 6px radii, IBM Plex Sans 700 headlines, one yellow-orange action (#f7a501), no shadows. Colour in the sections comes from flat soft tints (blue, green, purple, yellow) on bands and tiles, never gradients; blue (#2c84e0) is reserved for what was found; the close is the system's dark (#23251d). The product (sheets, findings, letters) is drawn SVG/CSS, never photographed; people are shown only in a few stock photographs (professional settings, no readable third-party marks, credited, never as customers; see public/welcome/SOURCES.md).

STORY: "I can see what it finds and I stay in charge, and trying it costs nothing." The visitor watches the pile resolve into a list, reads three plain answers to worries, and asks for a pilot or opens the demo.

FIRST VIEWPORT: The system's cream bar, then a cream hero: three short beats at up to 68px / 700, one supporting sentence, a yellow primary button and an outlined second one, a line of risk reversal. A tilted drawn sheet on a soft blue panel sits in the right column, three blue boxes landing on it one after another with a plain-language note beside each. Below, four soft coloured tiles with the product's counted numbers.

FORM: The roll's lead, 'your first Monday' (position 7 of the ordered list); the dealt alternates were a set travelling through stations and the stamp scrolled backward. seed:5acc4c36ddcdf331 (the composition itself was chosen by the user from three offered)

MOTION: hero sheet rises and the three boxes land in sequence, once; the sheet drifts slower than the scroll; the Monday section pins its drawing while four steps scroll past and the drawing changes state (pile, read, list, decided); headings and rows rise once as they enter; a slim sticky action bar appears after the hero and leaves at the form. Reduced motion shows end states.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
