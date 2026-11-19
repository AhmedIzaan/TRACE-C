# UI/UX and beautifying pass: plan (draft for confirmation)

Written 2026-11-19 with the `impeccable` skill (`shape`). Planning only: no code has been written. Decisions of the founder, 2026-11-19: **Carbon base plus our own identity; expression on both the portal and the review workspace equally; design a mark for TRACE-C.**

## 1. Job and audience

Two audiences, one product.
- **Applicants and their engineers** (public face; often on a phone, rarely logged in, anxious about "did it go through?"). They must understand where their application is, whose turn it is, and what to do next. Mode: Operate, with a first-impression moment on the county page.
- **County reviewers, leads, admins** (desk, wide monitors, hours a day, drawings open). They must see what needs a decision, open the evidence, decide, move on. Mode: Operate. A human confirms every finding.
- The **platform root** (us) sees counties and usage: a small, plain surface.

## 2. What is true today (looked at, 2026-11-19, at 1440 and 390 px on the demo county)

What works: a consistent Carbon base (square, Plex, hairlines, one blue), dense useful tables, a real viewer, keyboard flow, status never by colour alone, a clean accessibility scan.

What is wrong or missing:
1. **No identity.** The product mark is a generic Carbon square icon; the name "Plan Review Structural and geotechnical" overflows the 48 px bar and is clipped. A county with no logo had nothing to show (the "blue block" seen at first was the demo county's flat-blue uploaded logo); the pass adds a monogram tile as the fallback.
2. **Layout bugs in the workspace at 1440.** The top navigation (seven items) runs off the right edge ("Log out" is lost on project pages); wide tables (Findings, Sheets) are clipped on the right (Source, Seal columns); the "Start reviewing" button touches the edge.
3. **The applicant side is bare.** The county page is a text document: no hero, no sense of whose site this is, permit types as plain lists; the application page does not show a journey, only a tag and a sentence; large empty areas on desktop; on a phone the county name is truncated to "Demo County Buildin…".
4. **No motion system.** A few reveals exist; nothing ties state changes together (accepted, released, approved, failed).
5. **Empty, loading, error and success states are generic** (one small wireframe icon; skeletons are grey bars).
6. **Evidence is hidden.** A finding is a sentence and a link; the reviewer must open the viewer to see the place. The product's whole idea (every finding traced to a box on a page) is not visible in the lists.
7. **Seeded demo data leaks "Test value"** into list sub-lines (a seed script issue, not a design one).
8. `PRODUCT.md` is out of date (describes only the reviewer app, port 3001, "no UI library"); `DESIGN.md` is the IBM marketing analysis, not our product's system. Both need refreshing as part of this pass (reported, not changed).

## 3. Outcome and proof

Success = a stranger sees a **recognisable product** in the first ten seconds (county page, login, project list), an applicant can say where their application is without reading, a reviewer finds the next thing needing attention faster and with the evidence in view, nothing is clipped or overflows at 1280, 1440 and 390 px, motion helps and never delays, and the accessibility scan stays at zero. The proof is screenshots at three widths before and after, the axe scan across the same 36 pages, and a keyboard-only run of the review flow.

## 4. Selected direction (to confirm)

**Name of the idea: "traced to the page".** The product's truth is a line from a claim to a box on a drawing. The identity and the motion are built from that one gesture: a thin trace line that runs to a square, a corner bracket on a sheet, a box that draws in.

- **Visual authority: Carbon**, kept as the rules: square corners, IBM Plex Sans (300 display, 400/600 body), Plex Mono for sheet numbers and coordinates, hairlines instead of shadows, IBM Blue as the one accent, semantic colours only for status. The identity layer sits on top and never breaks them.
- **The mark.** A square viewfinder corner around a drawing-sheet corner with a trace line leaving it: ink and IBM Blue only, SVG, readable at 16 px (favicon) and 320 px (login). A wordmark in Plex 600 with tight tracking. A **fallback tile** for counties with no logo: a square with the county's initials in Plex Mono on a hairline-bordered tile (never a solid blue block).
- **Illustration system (code-first SVG, no stock photos).** One drawn language built from what the product handles: sheet outlines, title blocks, grid bubbles, dimension lines, callout leaders, a box with corner marks. Used for: county hero, empty states, errors, success moments, login, onboarding. One stroke weight, ink and a single blue highlight. No people, no clip-art, no gradients.
- **Applicant side.** County landing with a clear hero (county name, what it takes, "start" and "see what you need"), permit types as tiles with a drawn glyph, the **journey strip** on every application (Draft, Submitted, Checking, Intake, In review, Corrections, Approved) showing where it is and whose turn, the approved set as a **certificate-style card**, a phone-first apply flow (one question group per screen, a progress rail, a save indicator).
- **Review workspace.** A compact **product bar** (mark, county, one primary nav, overflow menu, user), a project **case header** (readiness ring and the three numbers that matter), **findings with their evidence** (a cropped thumbnail of the boxed place beside the sentence, a confidence meter instead of a word), a **sheet strip** (thumbnails) on the Sheets page, the viewer's box **drawing in** with its leader line, status rails instead of repeated tags, and a command-palette-style search. The data region stays as dense as today: the identity lives in the chrome, states, motion and the components around the data, not inside the table cells.
- **Motion (CSS only; 110 to 240 ms; one easing).** Page-to-page transitions with the View Transitions API where the browser has it; box draw-in; journey strip step change; list item resolve (a decided finding settles and the next one rises); success moments (released round, approved) as one short, quiet sequence; skeleton shimmer replaced by structure-shaped skeletons. Everything off under `prefers-reduced-motion`.
- **New custom components** (all square, Carbon-token based): Logo and monogram tile, JourneyStrip, ConfidenceMeter, EvidenceThumb, ReadinessRing, StatTile, Illustration (a set), EmptyState and ErrorState (illustrated), Toast, Command search, SheetStrip, SectionHeader with count, FieldGroup for long forms.

## 5. Scope and boundaries

- **Fidelity and breadth:** production code across the whole app, in phases (section 7). Each phase is browser-checked at 1440, 1024 and 390 px and committed on its own.
- **Untouched:** the API and database; the viewer's geometry and keyboard shortcuts; the density of tables; text through `t()` (new copy is added to `messages/en.ts`); accessibility fixes already made; the demo county's data (except the seed's "Test value").
- **Anti-goals:** gradients, glass, shadows soup, rounded pills, decorative stock photography, mascots, anything animated that makes work slower, dark mode (not now), a second accent colour.

## 6. States and ranges to design for

Titles from 1 to 200 characters (counties are long: "San Gabriel River Center and Water Conservation Demonstration Gardens (SGRCG)"); 0 to 600 findings; 1 to 160 sheets; an application at each of its eleven states; a county with and without a logo; a phone at 390 px; a failed run; a held budget; an overdue task; first-time applicant with no applications; reviewer with nothing assigned.

## 7. Phases (each ends with screenshots, an axe scan and a commit)

0. **Foundations and defects.** Tokens for motion and a few additions (spacing, one elevation of hairline); fix the top-bar overflow, the table clipping, a responsive nav with an overflow menu; the fallback tile; the seed's "Test value". *Size: small.*
1. **Identity.** The mark, wordmark, favicon, app icon, login and loading screens, the illustration kit (6 to 8 scenes), the product bar. *Size: medium.*
2. **Applicant portal.** County landing, login and sign-up, apply flow, applications list, application page with the journey strip, approved card, mobile pass. *Size: large.*
3. **Review workspace.** Product bar and side nav, project case header, findings with evidence thumbnails and meters, sheets strip, intake, comments, My work, viewer motion. *Size: large.*
4. **Admin and platform.** Settings, permit types, members, queues, reports and usage with proper small charts (the dataviz skill), the platform pages. *Size: medium.*
5. **States and motion system.** Illustrated empty/error/success states everywhere, toasts, page transitions, skeletons shaped like their content, reduced-motion check. *Size: medium.*
6. **Close.** Responsive and keyboard walk, axe across all pages, performance check (no new heavy dependencies), `DESIGN.md` rewritten for our product, `PRODUCT.md` refreshed, before/after screenshot set for the poster and report. *Size: small.*

## 8. Constraints and decisions still open

- **No image generation is available here**, so imagery is hand-built SVG (consistent and sharp, but not photography). If you want photographs later, they must be supplied.
- **The mark** will be designed as a first proposal (two directions to choose from) before it is used everywhere.
- **The name** shown with the mark: TRACE-C, or "TRACE-C Plan Review"? (decide with the mark).
- **Dark theme:** out of scope unless you ask.
- **Risk to name:** "both equally expressive" pulls against product principle 4 ("dense and calm, no decoration"). The plan resolves it by putting expression in the chrome, the states, the motion and the components around the data, never in the data. `PRODUCT.md` principle 4 will be reworded to say this.


## Status (2026-11-19)

Phases 0 to 6 are built. Where the plan and the build differ: a segmented checking bar replaced the progress ring; the landing lists permit types as rows, not cards; no toast system was added (results stay inline notices). The design system as built is in `DESIGN.md`.
