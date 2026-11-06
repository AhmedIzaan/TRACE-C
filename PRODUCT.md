# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
US county plan reviewers. They receive a construction application (structural drawings plus geotechnical reports) and must check it against itself. They work at a desk on wide monitors, for long sessions, with drawings open. A human reviewer always makes the final call.

## Product Purpose
Extract everything relevant from the submitted PDFs into structured, located, verifiable data, then let the reviewer see and check it. Core principle: the model reads and points; code does the maths and decides what is verified. Every value must trace back to a place on a page. This phase is the extraction layer; review agents and code checking come later.

## Positioning
Every extracted item is tied to a box on a page and shows how sure the system is (confidence, source, flags), so the reviewer's job is to check what the system is unsure about, not to re-read everything.

## Operating Context
Inputs are drawing sets and geotechnical reports as PDFs, sometimes scanned. Extraction steps: pages, documents, sheets, reports. Output: documents per file, drawing sheets (number, title, seal, confidence, flags, sources), sheet-to-sheet references, report outlines, report citations, drawing notes. Boxes are in PDF points, origin top-left; scale by preview_width / page.width.

## Capabilities and Constraints
- Frontend: Next.js 16.4.5 + React 19.3 (breaking changes; read frontend/AGENTS.md and node_modules/next/dist/docs/ first). Runs on port 3001. No UI library yet.
- API: FastAPI (backend/app/main.py); shapes in backend/app/schemas.py; client in frontend/lib/api.ts.
- Pages: project overview (files, documents, flags, step status and re-run); sheet index; report outline; shared page viewer with overlays; references and citations; notes.
- Desktop-first (1280px+), usable down to tablet.
- Sample projects are test data only; never hardcode names, page numbers or phrases. Tide is held out.

## Brand Commitments
Visual system is IBM Carbon, as described in `c:\Users\User\Downloads\DESIGN-ibm.md` (square corners, IBM Plex Sans, IBM Blue as the one accent, hairlines instead of shadows). Binding.

## Evidence on Hand
Extracted projects in the local DB: Oaks (4 files, 44 sheets, 3 reports), SGRCG (89 sheets, 1 report). No invented data.

## Product Principles
1. Point, don't claim: every item links to its page and box.
2. Surface doubt: low confidence, flags and unresolved links come first.
3. Keep the checking list visible while inspecting the page.
4. Dense and calm: reviewers want a lot on screen, with no decoration.
5. The reviewer decides; the UI never implies the system is final.

## Accessibility & Inclusion
Keyboard-operable lists and viewer; status never conveyed by colour alone (icon + text label); visible focus.
