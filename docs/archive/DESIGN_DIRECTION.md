# Design direction (as of 2026-11-04)

> Update 2026-11-04: storage is now PostgreSQL + object storage in a FastAPI + Next.js web app, not a SQLite file. See `PHASE_A_SPEC.md`.

Read this first if you are a new agent or contributor. It records what this project is trying to do,
what exists, what is known to be weak, and the agreed direction. Test details live in
`validation/TEST_PLAN.md`; code lives in `pipeline/`.

## 1. Goal

A platform for US county construction plan reviewers. It checks a construction application, mainly
**structural drawings** and **geotechnical reports**, against itself (drawings vs reports, sheet vs
sheet) and later against the building codes. A human reviewer always makes the final call.

Core principle: **the model reads and points; code does maths and decides what is verified.** Every
value must trace back to a place on a page.

## 2. Plan in two phases

1. **Extraction layer (current phase).** Extract everything relevant from the documents and store it
   in structured, verifiable, located form. No code compliance checking yet.
2. **Review agents (later).** AI agents reason over the stored data and flag issues. Each finding
   carries: the issue, the reasoning, a confidence, the code section violated, and where it is
   (document, page, box). Agents never edit extracted data; they write findings.

## 3. What exists now (Oaks Stairway & Overlook project only)

Chain: PDF → readings (words, phrases, tables, regions) → facts → checks → findings → reviewer.

- `pipeline/` modules: geometry, phrases, tables, sheets, references, title_block, reports,
  report_tables, facts, checks, seals, footings, gemini (cached client), review.
- Fact format: type, value, unit, raw text, applies_to, conditions, source (doc, page, section,
  quote), read_by (rule / gemini), status. Gemini reads report paragraphs; rules verify every answer
  (number must appear in the quote, type from a fixed list, unit fits type) or it goes to the reviewer.
- Validation tests 1–17 pass on Oaks (see `validation/TEST_PLAN.md`).
- `make_findings.py` builds `output/findings_oaks.html` from the cache (0 Gemini calls): 11 problems,
  5 to review, 6 checks passed, each with cropped pictures and reviewer agree/disagree/note controls.
  Key findings: missing 2019-10-22 geotech addendum; newer 2020 report says site class C vs B on
  S-101; expired civil, structural and landscape seals; 6 broken drawing references.
- These hand-written checks are a **baseline and test set** for the future agents, not the final
  reviewer.

## 4. Honest assessment: it does not generalise yet

Works on Oaks only. Known Oaks-specific assumptions:

- Fixed page numbers (report pages 93, 95) and sheet names (S-101, S-201..S-203) in `pipeline/review.py`.
- Exact table title "ALLOW SOIL BEARING PRESSURES"; report splitting relies on GeoTek's
  "Project No." header style.
- Civil seal crop location guessed for this title block; footing check needs Test 7 view boxes.
- Many regexes match Oaks wording; on other projects they would miss things **silently**.

Not handled: scanned PDFs without text layer, Word/CAD inputs, combined PDFs, other foundation and
structure types (piles, retaining walls, mats, steel/wood design), expansive or settling soils.

Direction: replace every hardcoded "where to look" with a **find step** (Gemini or search locates the
page/table/note; rules still verify), and turn "not found" into an explicit "could not read" item.
Test on a second project from a different firm (user is sourcing one) before adding features.

## 5. Storage design for the extraction layer (agreed direction)

One **SQLite** file per project. Agents access it only through tools, never raw tables.

**Document structure (primary navigation)**
- `documents` (kind, firm, date, revision, file hash)
- Reports as a tree: report → sections (5 → 5.3 → 5.3.1.1) → paragraphs.
- Drawings as a tree: set → sheets → views/regions (view, table, note block, title block, seal) →
  objects inside views (dimensions with end points, grid lines, marks like F1 / W6X25, leaders).
- `text_blocks` with page, box, text; full-text indexed (FTS5).

**Content**
- **Statements**: every printed note sentence or recommendation, with location and a rough topic tag.
  This is how "extract everything" is stored without a type for everything.
- **Typed facts**: only for values agents must compare or calculate with, strictly verified.
  Conditions as fields where common (bearing material, footing type, depth range).
- **Derived facts**: computed from several facts (e.g. depth below floor = thickness − TOF), storing
  input fact ids and the formula.
- **Entities keyed by drawing mark** (F1, a seal, a site), listing every place they appear (plan,
  schedule, detail). Hardest part of extraction.
- **Links**: references (callout → detail), cites (drawing → report), defers_to, supersedes.
  Judgements like same_as / contradicts are NOT stored here; they belong to the review layer.
- **Coverage**: each page/region marked read / partly read / unreadable.

**Rules**
- Every fact and statement traces to a box on a page. No source, no fact.
- Raw and normalised values side by side ("3'-6"" and 42 in).
- Never overwrite; resubmittals are new document revisions.
- Extraction and review are separate; findings live in their own table.

**Separate code database** (later): code text by edition and jurisdiction (2019 vs 2022 CBC, county
amendments), section number, title, parents, cross-reference links, tables as rows. The project's
governing code edition is itself a fact read from the drawings' general notes.

## 6. Agent tools (planned)

`read_section`, `search_text`, `find_facts(type, applies_to?, doc?)`, `get_entity`,
`follow_references`, `show_region(page, box)` (returns the picture; agents must be able to look),
calculators (footing bearing, unit conversion, seismic formulas: agents never do arithmetic
themselves), and `report_finding(issue, reasoning, evidence fact ids, location, code section,
confidence)`. Findings may only cite fact ids and locations that exist.

Confidence should come from evidence (extraction verified, two sources agree), not from the model's
self-reported number.

## 7. Retrieval (RAG) strategy

- **Project documents:** no naive chunk-and-embed (breaks tables, weak on numbers, drawings are
  pictures). Use hybrid search over the stored structure: keyword (FTS5) for exact terms like "TOF",
  "F1", "1809.4"; embeddings over statements and sections only if tests show keyword search misses
  differently worded content. Results return locations, then the agent reads the section or looks at
  the region. Whole reports (~60k tokens) can often be read directly.
- **Code books:** where RAG matters most. Section-based units, section-number lookup, cross-reference
  links, tables as structured rows, hybrid search. Start with CBC chapters 16 and 18. Licensing: ICC
  codes and ASCE 7 are copyrighted; store only what is permitted for the FYP (confirm with supervisor).
- **County correction checklists / past review comments:** searchable store so agents learn what
  reviewers usually flag.
- Measure retrieval with 20–30 labelled questions (Tests 14–17 labels are a start).

## 8. Next steps

1. Get a second project dataset (different firm, ideally scanned) and run the current pipeline to see
   what breaks.
2. Define the project database schema above and load Oaks into it from cached results (no Gemini).
3. Replace Oaks-specific lookups with find steps plus verification; add coverage tracking.
4. Later: agent tools, code database, review agents, using the Oaks findings as test cases.

## Working constraints

- Gemini credits are limited: state call count before any run, prefer the on-disk cache, batch calls.
  Model: `gemini-3.8-flash`. API key only via `.env` (never printed).
- PDFs are not stored in the repo.
