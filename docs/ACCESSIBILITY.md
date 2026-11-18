# Accessibility (T10.4)

Target (M3, recommended): **WCAG 2.1 AA habits**, not a certified audit. Written 2026-11-18.

## Checked by a tool

`validation/a11y_scan.cjs` runs axe-core (WCAG 2.0 and 2.1, A and AA, plus best practice) in Chrome on 18 screens at 1440 px and 390 px (36 scans), as the demo applicant and the review lead: the county page, the applications list and two applications, the apply form, the staff project list, My work, Reports, AI usage, Members, New project, the four settings pages, and the review workspace (Overview, Comments, Intake, Versions, Setup, Sheets, References, Values, Compare, Reports, Notes, Search).

First run found, and this ticket fixed:
- **Side-nav links** had an `aria-label` that did not contain their visible text (a screen-reader user hearing "Findings, 3 to check" while sighted users see "Findings 3"). Now the name comes from the visible text plus a hidden "to check".
- **Compare table rows** carried `aria-expanded`, which is not allowed on a table row. The state is now spoken as hidden text in the first cell ("details shown" or "details hidden").
- **The project search form** was a search landmark with no name, next to another; it is now "Search this project".

After the fixes: **0 violations in 36 scans**. (Two URLs without a page of their own, `/settings` and `/demo/apply`, show the not-found page, which has no main landmark; no link leads to them.)

## Already in place (read in code, not retested)

Labels wrap every input; visible focus ring (`:focus-visible`); skip link to `#main`; one `<h1>` per page; tables use real table markup; dialogs trap focus and return it; rows open with Enter and move with arrow keys (`lib/rows.ts`); colour is never the only signal (status tags carry words); the viewer has keyboard shortcuts; motion respects `prefers-reduced-motion`; text sizes use the Carbon scale (14 px body, 12 px helper).

## Keyboard mark-up (added 2026-11-18)

In the viewer, the **Mark up** button turns the mode on and puts the focus on the page. **Arrow keys** move a crosshair (Shift: ten times as far), **Enter** starts a box and **Enter** again finishes it (press Enter twice in a row to mark a single spot), **Escape** cancels the box, or turns the mode off when no box is started. The page announces where the cursor is. Opening the comment dialog and cancelling it were checked in a real browser (the same path a pointer takes).

## Not covered (needs a person)

- Keyboard-only walk through the whole applicant journey and the review flow, including the mark-up dialog and the page viewer (a keyboard way to place a mark-up is built, see below).
- A real screen reader (NVDA or VoiceOver) on the finding list, the viewer and the wizard.
- Page images: drawings are pictures; their text is not available to a screen reader except through the findings and comments.
- Contrast was not measured beyond axe's checks (helper text is #636363, documented in `base.css` as 4.5:1 or better on the greys used).
- Zoom to 200% and 400% on the viewer.
- The emails (plain text and HTML) were not checked.
