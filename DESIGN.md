# TRACE-C design system

IBM Carbon is the rulebook; TRACE-C is the identity on top of it. The long Carbon analysis we started from is kept in `docs/design/ibm-carbon-reference.md`. Tokens live in `frontend/app/styles/base.css`, the identity layer in `frontend/app/styles/identity.css`, brand components in `frontend/components/brand/`.

## Surfaces

| Surface | Mode | Who | Notes |
|---|---|---|---|
| Applicant portal (`/[county]/...`) | Persuade at the county landing, Operate in the form and status pages | Architects, engineers, owners; often on a phone | The county's name and logo lead. TRACE-C sits in the footer. |
| Review workspace (`/`, `/projects/...`) | Operate | County reviewers at a desk, long sessions | Dense and calm. The drawing and the checking list stay on screen. |
| County admin and platform screens | Operate | County admins, platform staff | Plain forms and tables; identity shows in details. |
| Sign-in, invitation, reset | Persuade (briefly) | Anyone | Form on the left, the drawn idea on the right at 1000px and up. |
| Platform landing page (`/welcome`) | Persuade | A county building official deciding whether to try it | An ink hero, one idea (a Monday morning changing), one action repeated, plain words. Everything shown is made up and labelled so. |

## The idea we draw

A finding is traced to a box on a sheet. That is the whole product, so it is the whole identity: viewfinder corner marks, a straight trace line, a blue square where it lands. The blue is used **only** on the thing that was found, the thing you can act on, or where you are.

- **Mark** (`Mark.tsx`): four corner marks, a trace line, a blue square. `draw` animates it once (sign-in).
- **Lockup**: mark + `TRACE-C` (600, +0.08em tracking) + `Plan review` descriptor in muted ink, divided by a hairline. Hidden word at 560px and below; descriptor hidden at 1100px and below.
- **County badge** (`CountyBadge`): the county's logo, or a square monogram tile (initials) when it has none. Counties are never shown as TRACE-C.
- **Illustration kit** (`Illustration.tsx`): scenes `trace`, `sheets`, `done`, `error`, `search`, `approved`. Drawn from what we handle (sheets, grid bubbles, dimension lines, callout leaders). One stroke weight, ink and grey, the one blue. No people, no gradients, decorative only (`aria-hidden`); the meaning is always in text beside it.

## Rules (kept from Carbon)

- Square corners. No shadows except the overflow menu panel. Hairlines (`--hairline` #e0e0e0) separate things.
- IBM Plex Sans 14/1.43 for the workspace; light (300) display weight for page and hero titles; IBM Plex Mono for record numbers, sheet numbers and counts.
- One accent: `--primary` #0f62fe. **Blue means exactly three things: the primary action, where you are (current node, current tab, selected nav), and what was found (the box on a page, the thumbnail box).** Links, secondary buttons and ghost buttons are ink (links underlined with a grey hairline that turns ink on hover). One blue primary per view. Status colours (green, yellow, red) are for state only and always come with a word or icon.
- Body text 14px minimum; helper text `--ink-helper` #636363 (4.5:1 on white and on the grey surfaces). Touch targets 40px+ on the portal.
- Tabular numerals for every count, date and number column.

## Components added by the pass

- **Journey strip** (`JourneyStrip.tsx`): five square nodes on a rail (Draft, Submitted, County check, Review, Decision). Done = ink with a check, current = blue square in a 2px blue frame, todo = empty. A glow ring says "your turn". `compact` shows only the current word, for lists. It is an `<ol>` with `aria-current="step"` and screen-reader words.
- **Form step list** reuses the square node (done, current, needs-fixing).
- **Evidence thumbnail** (`EvidenceThumb.tsx`): the boxed region of the page a finding points at, cut from the page preview; loads only when scrolled near; decorative.
- **Confidence meter**: three bars plus the word (high 3 green, medium 2 amber, low 1 red). Never colour alone.
- **Checking bar**: one cell per finding (up to 60), ink when checked.
- **Certificate** on the approved tab: the `approved` scene, the record number, the date, and the count of stamped sets.
- **Overflow menu** (`NavMenu.tsx`): the "More" disclosure in the top bar (Esc, outside click and navigation close it).
- **Project Overview** (`projects/[id]`): facts, the review as four steps on a vertical rail (Intake, Findings, Corrections, Decision), and below it the decisions (`DecisionPanel`: release a round, approve). One step is current at a time and carries the only primary button.
- **Sidebar groups**: Review (Overview, Intake, Findings, Corrections) and Evidence (Sheets and the rest); Files and processing at the foot with a badge only when a step failed.
- **Account** (`AccountForm`): name and password, for staff (`/account`) and applicants (`/[county]/account`); reached from the user's name in the bar.
- **First-run card** (`FirstRun`): a county admin's four setup steps, read from real county state, dismissable.
- **Bars in reports**: proportional 8px bars beside counts, with the number always shown.

## Motion

- One easing for entrances, `--ease-expo` (cubic-bezier .16, 1, .3, 1), 280–600ms. Pages rise 8px once on arrival. Rows stagger in. The trace line draws once on the sign-in and landing drawings; the blue node lands with a short overshoot.
- State changes (a ticked row, a menu) ease 180–280ms. Nothing loops except loading sweeps.
- `prefers-reduced-motion: reduce` turns all of it off.

## Page system

- Three page widths only: Reading 720 (forms, account), Standard 1056 (lists, settings, project pages), Wide 1400 (Compare, platform). A table never clips: it scrolls inside its wrapper or hides `data-col` columns.
- Table header: white with a 2px ink rule, 12px/600. Read-only fields have no fill and a hairline, in full ink. An intro line has 24px before what it introduces.
- A finding row (Findings page): status (a small square in the severity colour plus ink text) above the sentence (4 lines, then Show more), one primary action (Make comment) and a menu for the rest, evidence links capped at two plus a count, a 160x100 thumbnail, and Where beside it. About 6 findings per screen.
- Permit-type document slots are stacked rows (document, kind, help, required rule, if missing, several files), with the key behind a disclosure.

## Responsive

- Workspace tables hide `data-col="low"` columns below 1040px and `data-col="mid"` below 760px of the main area (container query), with a viewport fallback on pages outside the workspace. Tables scroll sideways rather than clip.
- Top bar: search hides at 560px, the user's name at 1100px, "Log out" shrinks to the icon at 860px.
- Portal: single column; hero art appears at 1000px and up; the county name wraps to two lines on phones.

## Landing page (/welcome)

- **Rhythm**: ink bar and hero, white, grey (Your first Monday), white, grey (county), white (questions), ink close, white footer. Plex Sans 300 at display size on ink; hairlines and squares everywhere else.
- **Hero**: three short beats as the headline (up to 68px), one sentence, one blue primary (the pilot request when the pilot address is set, else the demo county), an outlined second action on ink, a risk-reversal line. A tilted drawn sheet beside it with three blue boxes landing in turn, each with a plain note; viewfinder corner marks sit behind the sheet (the identity's own device; no decorative grids).
- **Your first Monday**: the drawing is pinned (sticky) while four steps scroll past; the step nearest the middle sets its state: a pile of sheets, laid out and scanned, a short list with boxes, decided with the corrections letter. Step text is always readable; the drawing is `aria-hidden`.
- **Conversion**: one primary action repeated (hero, sticky bar after the hero that hides at the close, closing form), low-friction second action (demo county), objections answered in a native `details` accordion, a four-field form that opens the visitor's own email app. No testimonials, customers or numbers until real ones exist.
- **Scroll effects**: sheet drift in the hero, headings and rows rise once as they enter (`Reveal`; visible by default), the active step brightens. Reduced motion shows end states.
- **County colors are data.** The made-up counties in the switcher carry their own brand colors on a swatch and a 3px bar rule only, never on text, controls or links. They are not tokens and never blue.

## Do not

- Do not use the TRACE-C mark as a county's logo, or put county branding in the product's footer.
- No gradient text, glass, rounded cards, side-stripe accents, icon-over-heading card grids.
- No progress rings standing in for content; use the segmented bar.
- No new colour for a one-off: use a token.
