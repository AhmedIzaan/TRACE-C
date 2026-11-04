# Final plan (2026-11-04)

The single plan of record. Background and reasoning: `docs/DESIGN_DIRECTION.md` (why) and
`docs/MIDDLE_WAY_PLAN.md` (how the middle way works). Test results: `validation/TEST_PLAN.md`.

## 1. What we are building

A platform that helps US county plan reviewers check construction applications, mainly structural
drawings and geotechnical reports, against each other and later against the building codes. AI
agents prepare findings with reasoning, evidence and confidence; a human reviewer decides. Later, an
**agent builder** lets counties assemble their own human-in-the-loop review workflows.

## 2. Principles (fixed)

1. The model reads and points; code does maths and decides what counts as verified.
2. Every value and every finding traces to a box on a page. No source, no evidence.
3. Unread is not the same as fine: coverage gaps are recorded and shown.
4. Extraction stores what is printed; judgements belong to agents and reviewers.
5. Never overwrite: resubmittals are new revisions.
6. Gemini credits are scarce: cache everything, batch calls, state the count before running.

## 3. Architecture

```
PDFs ─► Ingest ─► Map ─► Key values ─► Project brief ─► Review agents ─► Finding check ─► Reviewer
        rules     rules   find+read      generated       LangGraph +       code            HTML page,
                          +verify                         tools                            decisions
        └──────────────── PostgreSQL + object storage (web app: FastAPI + Next.js) ────────────────┘
                                         separate code database (later)
```

| Layer | What it holds | Built with |
|---|---|---|
| Map | document structure (report sections; sheets → views → objects), all text with boxes, tables, references, citations, coverage | rules, little Gemini |
| Key values | verified values with role (requirement / provided / info), conditions, location, revision | find step + rules or Gemini + verification |
| Project brief | ~2-page summary every agent reads first | generated from the database |
| Agents | focused checklists, tools to read sections and crops, findings with reasoning | LangGraph + plain Python tools + Gemini |
| Finding check | evidence exists, numbers match, maths redone, confidence from evidence | code |
| Reviewer | findings with crops, reasoning, confidence; agree / not a problem / unsure | HTML page, decisions saved as labels |

**Framework:** LangGraph core as the runtime. Our own workflow spec (JSON/YAML: extract, agent,
check, human review, branch nodes) compiles into LangGraph graphs; the future builder edits the spec.
Tools and Gemini calls stay plain Python in `pipeline/`.

**Retrieval:** keyword search (PostgreSQL full-text) over the map; embeddings only if tests show misses. Code
books later as a section-based store by edition and jurisdiction.

## 4. Phases

### Phase A: Extraction layer (now)

| Step | Deliverable | Test |
|---|---|---|
| A0 | Web app skeleton: docker compose (Postgres, Redis, MinIO), FastAPI (projects, upload, jobs), worker, Next.js upload + progress page | upload Oaks, no-op job shows progress |
| A1 | Worker runs existing pipeline on uploaded files, writes rows to Postgres; Gemini cache in DB (see `PHASE_A_SPEC.md`) | 18: 0 new Gemini calls; values match Tests 14–17 |
| A2 | Remove Oaks hardcoding: find steps, report section tree, statements, coverage | 19: run on dataset 2; found vs honestly missing |
| A3 | Project basics (code editions, loads, materials), schedules, foundation elements by mark | labels on Oaks + dataset 2 |
| A4 | Project brief generator | brief correct for both datasets |

### Phase B: Review agents

| Step | Deliverable | Test |
|---|---|---|
| B1 | Tools layer (`find_facts`, `search_text`, `read_section`, `show_region`, `record_value`, calculators, `report_finding`) | 20: every tool tested with no model |
| B2 | Workflow spec + LangGraph runner with a human review pause | a workflow pauses, saves, resumes |
| B3 | Geotech-vs-structural agent | 21: finds known Oaks issues, no invented evidence |
| B4 | Completeness and drawing-integrity agents | Oaks issues: seals, references, missing report |
| B5 | Finding check + confidence rules; reviewer page shows reasoning | rejected findings logged |
| B6 | Experiment: documents-only agent vs map + tools | issues found, false alarms, calls and tokens |

### Phase C: Codes (later)

Code database by edition and jurisdiction (start with CBC chapters 16 and 18, licence permitting),
code agent that quotes sections, county correction checklists as a searchable store.

### Phase D: Agent builder (future)

UI that edits the workflow spec: choose steps, agents, checklists, tools, and where humans approve.

## 5. Status at time of writing

- Done: pipeline parts 1–4 on Oaks, Tests 1–17 passed, findings page (`output/findings_oaks.html`,
  11 problems, 5 to review, 6 passed).
- Known weakness: Oaks-specific assumptions (fixed pages, sheet names, table titles, report header
  style). Scanned PDFs and other formats not handled.
- Waiting on: second project dataset from the user.

## 6. Open items

- First checklist questions for the geotech-vs-structural agent.
- Which code text may be stored (check with supervisor).
- Scanned PDF support: OCR vs Gemini vision fallback, decide after dataset 2.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Extraction breaks on new firms' layouts | find steps + coverage; test every new dataset |
| Agents invent evidence | findings must cite existing ids; numbers checked in code |
| Gemini credit runs out | cache, batch, crop budgets, count before running |
| Framework churn | thin LangGraph layer behind our own workflow spec |
| Code licensing | store only permitted text; confirm with supervisor |
