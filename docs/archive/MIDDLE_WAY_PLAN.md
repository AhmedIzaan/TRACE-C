# Middle-way plan: a small verified map, and agents that read on demand (2026-11-04)

> Update 2026-11-04: storage is now PostgreSQL + object storage in a FastAPI + Next.js web app, not a SQLite file. See `PHASE_A_SPEC.md`.

Builds on `docs/DESIGN_DIRECTION.md`. Idea: extract a cheap, reliable **map** of every document plus
a small set of **verified key values**. Review agents use the map to navigate and read the real
documents (text sections, image crops) only when needed. Anything an agent reads must point to a box
and pass the same verification rules before it can be used as evidence.

## Flow

```
PDFs ──► 0 Ingest ──► 1 Map ──► 2 Key values ──► 3 Brief ──► 4 Agents ──► 5 Finding check ──► 6 Reviewer
          (rules)     (rules,     (find + Gemini    (auto,      (tools,      (code)              (HTML page)
                      little AI)   read + verify)    ~2 pages)   Gemini)
                 └────────────── all stored in one SQLite file per project ──────────────┘
```

## Stage 0: Ingest

- Per file: hash, page count, page sizes and rotation, text layer yes/no per page.
- Document kind (drawing set / geotech report / calcs / other): rules first (sheet sizes, title
  blocks, "Project No.", section numbering); one cheap Gemini call only if rules disagree.
- Page renders cached on disk for crops.

## Stage 1: Map (no or little AI)

Drawings:
- Words and phrases with boxes (`pipeline/phrases.py`).
- Sheet identity (`sheets.py`, `title_block.py`; vision only for sheets with no text).
- Views/regions with titles and detail numbers (Test 7: one Gemini call per sheet, cached).
- Tables (`tables.py`), references (`references.py`), notes as statements.

Reports:
- Split into reports (`reports.py`; must be generalised beyond GeoTek header style).
- Section tree (5 → 5.3 → 5.3.1.1) and paragraphs; tables (`report_tables.py`); citations.

Both:
- **Coverage** per page and region: read by text / read by vision / unreadable.

## Stage 2: Key values (verified)

Only values that checks compare or calculate with: project basics (code editions, risk category,
materials, design loads), report details and citations, bearing and foundation recommendations,
seismic values, seals, foundation elements by mark (size, top/bottom, reinforcement), schedules.

How, for each value type:
1. **Find**: keyword/FTS search over the map picks candidate paragraphs, tables, notes, views.
   No fixed page numbers or sheet names.
2. **Read**: rules where the layout is regular; otherwise Gemini, batched over candidates.
3. **Verify**: quote contains the value, unit fits type, box exists. Fail → "needs reviewer".
4. Not found anywhere → stored as an explicit gap, not silence.

Each value carries: raw and normalised value, unit, role (requirement / provided / info),
conditions as fields, location (doc, page, box), read_by, verification status, revision.

## Stage 3: Project brief

Generated from the database, about two pages, read first by every agent: sheet index, documents and
dates, code editions, loads and materials, list of foundation elements, key values table, coverage
gaps. Nothing in it is new; it is a summary with ids the agent can follow.

## Stage 4: Review agents

A few focused agents, each with a checklist of review questions (not open-ended "find problems"):

| Agent | Checks (examples) |
|---|---|
| Completeness | cited reports present, sheet index matches sheets, deferred submittals listed, seals present and valid |
| Geotech vs structural | bearing, footing depth/width, setbacks, seismic values, slab and moisture recommendations followed |
| Drawing integrity | references resolve, revision marks consistent, same element same size on plan/schedule/detail |
| Code (later) | values against the governing code edition, with section quoted |

Run in sequence; no orchestrator needed for the FYP. Each agent loop:
1. Read the brief and its checklist.
2. Use tools to look up facts, read sections, look at crops.
3. Record any value it read itself with its box (goes through stage-2 verification).
4. Call `report_finding` for each issue, or record "checked, no issue" per checklist item.

### Tools

| Tool | Returns | Cost |
|---|---|---|
| `get_brief()` | project brief | text |
| `find_facts(type, applies_to?, doc?)` | verified values with ids and locations | text |
| `search_text(query, doc?)` | matching blocks with locations | text |
| `read_section(doc, section)` | full section text | text |
| `list_views(sheet)` / `get_entity(mark)` | views, or everything known about one element | text |
| `follow_references(id)` | linked callouts, details, cited reports | text |
| `show_region(page, box)` | high-resolution crop | image (budget-capped per agent) |
| `record_value(type, value, unit, page, box, quote)` | verified id or rejection | text |
| calculators (bearing for size, unit conversion, seismic formulas) | computed number | free |
| `report_finding(...)` | finding id or rejection | text |

`report_finding` fields: title, issue, reasoning, evidence ids (facts, statements, regions),
location, severity, code section (later), model confidence. Rejected if any evidence id does not
exist or a cited number is not in its evidence.

All tool calls are logged as a trace: auditable, replayable, and cacheable to save credits.

## Stage 5: Finding check (code, not AI)

- Evidence ids exist; quoted numbers appear in the evidence; arithmetic re-done by calculators.
- Duplicates across agents merged.
- **Confidence from evidence**: high = verified values from two sources; medium = one verified
  source; low = agent-read or vision-only evidence. Model's own confidence stored but secondary.

## Stage 6: Reviewer

Extend `pipeline/review.py` HTML: each finding with reasoning, evidence crops, confidence, and
agree / not a problem / unsure. Reviewer decisions are saved and become evaluation labels.

## What already exists vs new

| Stage | Existing | New |
|---|---|---|
| 0 Ingest | page reading, renders | doc kind detection, ingest table |
| 1 Map | phrases, sheets, title blocks, regions, tables, references, report split | section tree, statements, coverage, SQLite storage |
| 2 Key values | facts, seals, footings, seismic rules | find step instead of hardcoded locations, project basics, schedules |
| 3 Brief | none | generator |
| 4 Agents | none | tools layer, agent loop, checklists |
| 5 Finding check | checks.py logic | evidence validation, confidence rules |
| 6 Reviewer | findings HTML | reasoning and confidence display, decision export as labels |

## Build order and tests

1. **Schema + loader** (Test 18): load Oaks from cached results into SQLite, no Gemini. Counts and
   key values match Tests 14–17.
2. **Generalise the map** (Test 19): remove Oaks hardcoding, add find steps and coverage. Run on
   the second dataset; measure what is found and what is honestly marked missing.
3. **Tools layer** (Test 20): every tool tested without any model.
4. **Brief generator**.
5. **First agent: geotech vs structural** (Test 21) on Oaks. Must find the known issues (missing
   addendum, site class conflict, older-report differences) with no invented evidence.
6. **Experiment**: documents-only agent vs map + tools agent on Oaks (and dataset 2): issues found,
   false alarms, cost in calls and tokens.

## Rough Gemini cost per project

- Map: mostly 0; region finding about 1 call per drawing sheet (cached); vision title blocks only for
  textless sheets, batched.
- Key values: about 1 call per report plus a few batched calls for drawings.
- Agents: roughly 10–30 calls per agent run; crops are the expensive part, so capped.
Always state the count before running.

## Agent framework (recommended 2026-11-04, pending user confirmation)

Future goal: an **agent builder** for custom human-in-the-loop review workflows. Recommendation:

- **LangGraph (core library only)** as the workflow runtime: workflows are graphs of nodes; built-in
  pause/resume for human steps (`interrupt`) with saved state (SQLite now, Postgres later), so a
  workflow can wait days for a reviewer; model-agnostic; MIT licence.
- **Our own workflow spec (JSON/YAML)** compiled into LangGraph graphs. Node kinds: extract,
  agent (checklist + allowed tools), check (code), human review (gate), branch. The future builder
  UI edits this spec, never code.
- **Tools and Gemini calls stay plain Python** (`pipeline/`, cached `gemini.py`), called inside
  nodes. No LangChain chains. The framework stays a thin layer and can be swapped.
- Alternatives considered: Google ADK (Gemini-native, less mature for long pauses), CrewAI (less
  control), visual builders such as Langflow/Dify (weak for our verification rules), Temporal (strong
  durability, more infrastructure).

## Decisions to make

- Confirm LangGraph + own workflow spec.
- Exact first checklist questions for the geotech vs structural agent.
