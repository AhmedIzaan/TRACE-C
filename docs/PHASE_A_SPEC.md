# Phase A spec: extraction layer (2026-11-04, revised: web app)

Part of `docs/FINAL_PLAN.md`. The platform is a web app: **FastAPI backend, Next.js (React)
frontend, everything stored in databases**, no local project folders.

## 1. System parts

```
Next.js frontend ──HTTP──► FastAPI API ──► PostgreSQL (all data, search, later agent state)
   upload, progress,          │        └─► Object storage (S3-compatible, MinIO in dev): PDFs, page renders
   viewer, findings           │
                              └─queue──► Worker(s) (Redis queue) ──► pipeline/ code + Gemini (cached)
```

| Part | Choice | Why |
|---|---|---|
| Frontend | Next.js (React, TypeScript) | upload, live progress, PDF viewer with boxes drawn over pages (PDF.js), findings review |
| API | FastAPI | Python, same language as `pipeline/`; async; typed with Pydantic (already used) |
| Database | PostgreSQL | JSONB for flexible fields, built-in full-text search, pgvector later for embeddings, and LangGraph's Postgres checkpointer for paused human-in-the-loop workflows in Phase B |
| File storage | S3-compatible object storage (MinIO locally, S3 or similar when deployed); DB stores the key and hash | 40 MB PDFs and hundreds of page images do not belong in table rows; still not "local folders" |
| Background jobs | worker processes with a Redis queue (RQ or Arq) | extraction takes minutes; the API must answer at once and report progress |
| ORM and migrations | SQLAlchemy 2 + Alembic | schema changes tracked as code |
| Dev setup | docker compose: postgres, redis, minio, api, worker, web | one command to run everything |

`pipeline/` stays a plain Python library. Workers call it; it no longer reads file paths or writes
JSON results, it gets a document from storage and writes rows through a small repository layer.

## 2. How documents come in

1. Reviewer creates a **project** (name, jurisdiction, permit number) in the UI.
2. Reviewer **uploads files** (drag and drop, several at once). The API stores each file in object
   storage, records it in `files` with its sha256 (same hash = already have it), and returns at once.
3. Reviewer can set or correct each file's kind (drawings / geotech / calcs / other) and mark a file
   as replacing an earlier one (resubmittal → new revision, old kept).
4. API queues an **extraction job**. The worker runs the steps below, writing progress to `jobs`;
   the frontend shows it live (polling or server-sent events).
5. When done, the project page shows documents, sheets, key values, coverage gaps and the brief.

| Input | Phase A handling |
|---|---|
| PDF with text layer | full |
| Scanned PDF / image pages | marked "no text"; title blocks and key regions read by Gemini vision; rest recorded as gaps |
| Several documents in one PDF | split by detected boundaries |
| Word, images | converted to PDF in the worker |
| CAD (DWG/DXF) | rejected with a message asking for PDF |

### Standard intake (agreed 2026-11-04)

Follows common US e-plan review practice (ProjectDox, Accela, EPIC-LA style); confirm per county.

- **Project form**: address, parcel, permit type, scope, occupancy/risk category, claimed code
  edition, engineer of record (name, license), submission type (initial / resubmittal), cycle.
- **Labelled slots**: drawings (always), geotech report(s) + addenda (new foundations), structural
  calcs (structural work), correction response (resubmittal), other.
- **Blocked**: not PDF, encrypted, corrupt, over size limit, required slot empty.
- **Warnings (reviewer may accept)**: scanned/no text, no bookmarks, mixed page sizes or rotations,
  sheet numbers not found or not matching the sheet index, no stamp or expired stamp, cited reports
  not uploaded, resubmittal without clouds or response letter, duplicate file.
- Output: an **intake report** (the county completeness check) before extraction starts.
- Test fixtures: our three projects restated as standard packages in `fixtures/submissions/`.

## 3. Extraction job steps

| Step | What it does | Gemini? | Existing code |
|---|---|---|---|
| 1 Ingest | pages, size, rotation, text layer, renders to object storage | no | geometry |
| 2 Classify | kind per file and per page range | only if rules unsure | reports, sheets |
| 3 Map | text blocks with boxes, sheets, views/regions, tables, report sections, references, citations | regions: 1 call per drawing sheet; title blocks for textless sheets | phrases, sheets, title_block, tables, references, reports, report_tables |
| 4 Key values | find candidates in the map, read, verify | yes, batched | facts, seals, footings |
| 5 Coverage and gaps | read / partly / unread; expected items not found | no | new |
| 6 Brief | project brief stored in the DB | no | new |

Gemini answers are cached in a `gemini_cache` table (key = hash of model + prompt + inputs), so
reruns cost nothing. Each job records Gemini calls made.

## 4. Database (PostgreSQL)

### Platform

| Table | Holds |
|---|---|
| `organizations`, `users` | county, reviewers, roles (later: login) |
| `projects` | name, jurisdiction, permit no, status, created by |
| `files` | project, original name, object key, sha256, size, mime type, uploaded by, time |
| `jobs` | project, kind (extraction, later review), status, step, progress, error, Gemini calls, times |
| `gemini_cache` | key, model, response JSON, time |

### Map (what is printed)

| Table | Holds |
|---|---|
| `documents` | project, file, page range, kind, title, firm, date, project no, revision, replaces |
| `pages` | document, page number, sheet number, width, height, rotation, has_text, render key |
| `regions` | page, kind (view, table, notes, title_block, seal, legend, schedule), box, number, title, scale, read_by |
| `blocks` | page, region, box, text, kind; full-text index (tsvector) |
| `sections` | reports: document, number, title, parent, pages, text |
| `tables` | region, rows (JSONB, cells with boxes) |
| `statements` | note sentence or recommendation, location, topic tag, role |

### Meaning (verified values)

| Table | Holds |
|---|---|
| `facts` | type, value, unit, raw, role (requirement / provided / info), conditions (JSONB), entity, location (document, page, box, quote), read_by, status, derived_from + formula, revision |
| `entities` | kind (footing, grade beam, column, seal, report, site), mark, name |
| `entity_places` | entity, page, region, box, how found |
| `links` | from, to, kind (references, cites, defers_to, supersedes, detail_of) |

### Honesty

| Table | Holds |
|---|---|
| `coverage` | page or region, status, method, note |
| `gaps` | expected item not found, where searched |
| `briefs` | project, version, markdown, created by job |

Every row belongs to a project. Boxes are stored in display coordinates (as the page is seen).

## 5. API (first version)

| Endpoint | Does |
|---|---|
| `POST /projects`, `GET /projects`, `GET /projects/{id}` | create, list, view |
| `POST /projects/{id}/files` | upload one or more files |
| `PATCH /files/{id}` | set kind, mark as replacing another file |
| `POST /projects/{id}/extract` | queue extraction job |
| `GET /jobs/{id}` (+ event stream) | progress |
| `GET /projects/{id}/documents`, `/pages/{id}`, `/pages/{id}/render` | browse, page image |
| `GET /projects/{id}/facts`, `/entities`, `/coverage`, `/gaps`, `/brief` | extracted data |
| `GET /projects/{id}/search?q=` | full-text search |

## 6. What Phase A extracts

| Group | Items | Role |
|---|---|---|
| Project basics | name, address, parcel, scope, code editions, risk category, design loads, materials, special inspections, deferred submittals, sheet index | info / provided |
| Every sheet | title block, seal (name, license, discipline, expiry, signed), views with number/title/scale, notes as statements, references | info |
| Geotech reports | firm, date, project no, citations, supersedes; borings, groundwater; seismic values; foundation recommendations; slab, wall, grading recommendations; required observations | requirement |
| Foundations on drawings | footings, grade beams, piers by mark: size, top/bottom, reinforcement; schedules; details with dimensions | provided |

Not in Phase A: framing and lateral system, calcs, civil beyond title blocks, code text.

## 7. What the agents receive (Phase B, designed now)

Agents run in the worker, inside LangGraph, with its Postgres checkpointer (human review pauses are
stored in the same database). They get:

1. The **project brief** from `briefs` (about two pages; every line carries ids).
2. **Read-only tools** that query Postgres and object storage: `find_facts`, `search_text`,
   `read_section`, `list_views`, `get_entity`, `follow_references`, `show_region` (crop from the
   stored render), calculators.
3. **Checked write tools**: `record_value` (must point to a box and pass verification) and
   `report_finding` (evidence ids must exist).

Never the raw database or whole PDFs.

## 8. Build order

| Step | Deliverable | Test |
|---|---|---|
| A0 | docker compose (postgres, redis, minio), SQLAlchemy models, Alembic migration, FastAPI skeleton (projects, upload, jobs), worker skeleton, minimal Next.js upload + progress page | upload Oaks PDFs, job runs a no-op, progress shows |
| A1 | worker runs existing pipeline on uploaded files and writes rows; Gemini cache moved to DB (import existing on-disk cache) | 18: Oaks extracted with 0 new Gemini calls; values match Tests 14–17 |
| A2 | remove Oaks hardcoding: find steps, section tree, statements, coverage, gaps | 19: Oaks + dataset 2, found vs gaps |
| A3 | project basics, schedules, foundation elements by mark | labels |
| A4 | brief + frontend pages: documents, page viewer with boxes, facts, gaps | brief checked by eye |

## 9. Decisions

1. PostgreSQL (not SQLite) for all data; object storage for PDFs and images, keys in the DB.
2. Redis queue + worker for extraction jobs.
3. Next.js frontend; viewer draws boxes over page renders.
4. Login and multiple counties: tables ready now, real authentication later.
