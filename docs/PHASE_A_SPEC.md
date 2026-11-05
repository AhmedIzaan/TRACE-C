# Phase A spec: extraction layer (2026-11-04, revised 2026-11-05: web app, no hardcoding)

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

## 3. Ground rules (agreed 2026-11-05)

1. **No hardcoding.** Code never names a project: no page numbers, sheet names, firm names or
   phrases taken from a sample. This is a real product; our three projects are only samples.
2. **Domain knowledge lives in data files, not code.** Example: the fact catalog says "allowable
   bearing pressure is written as *allow. soil bearing*, *qa*… in psf/ksf, range 500–20,000". It
   applies to any project.
3. **Samples are for testing only.** Each sample gets a human-checked **answer key** (correct values
   and where they are). Each step is scored against the keys (found, correct, missed).
4. **Held-out sample.** Build on Oaks and SGRCG; **Tide stays unseen** and is only used to test. A big
   drop on Tide means we overfitted. New samples join the same way.
5. **Gemini only where needed.** Before any step that calls Gemini, estimate calls per project and
   ask first. Answers are cached so reruns cost nothing.

## 4. Extraction job steps

| # | Step | What it does (general for any project) | Gemini |
|---|---|---|---|
| 0 | Clean-up | Audit `pipeline/` for project-specific code and list each spot; remove the Oaks demo (`pipeline/review.py`, `make_findings.py`) | none |
| 1 | Pages, text, OCR | every page in the DB: size, rotation, render in object storage, text blocks with boxes, full-text search. Pages without text get local OCR (Tesseract) so search and coverage see them | none |
| 2 | Document type | what each page range is (drawing sheet, report, letter, calcs); rules first | only when rules unsure |
| 3 | Drawing structure + statements | title block found on any layout: sheet number, title, seal, revision; sheet index; cross-references ("see 5/S-201"); every general-note sentence stored as a **statement** with location, topic tagged by catalog keywords (not by LLM) | sheets without text |
| 4 | Report structure | sections from bookmarks, heading fonts and numbering; tables; citations of other reports | none |
| 5 | Views and tables on sheets | split a sheet into details, schedules, notes (number, title, scale). **Structural and foundation sheets only up front**; other sheets on demand when an agent opens them (result cached) | 1 per structural sheet |
| 6 | Key values | driven by the **fact catalog** (section 5): search the map → Gemini reads candidates in batches → rules verify (number in quote, unit sane, value in range) | batched |
| 7 | Coverage and gaps | what was read / partly / not read; expected catalog items not found, with where we searched | none |
| 8 | Viewer and brief | frontend page viewer with boxes, facts list, gaps; project brief stored in the DB | none |

Each step ends with: score against answer keys (Oaks, SGRCG), then run on Tide.

### Step 1 as built (2026-11-05): `pipeline/ingest.py`, `backend/app/jobs.py` `step_pages`

- **Tables:** `pages` (size, rotation, PDF word count, OCR mode and words, image cover, preview key,
  full text + `tsvector`, notes on what could not be read) and `blocks` (source pdf / annotation / ocr,
  text + `tsvector`, box, lines with their own boxes; OCR lines carry a confidence 0–100).
- **Text layer:** PDF lines with stacked CAD fractions rebuilt (`phrases.lines`), grouped by PDF block;
  annotations as their own blocks.
- **OCR:** Tesseract 5 run directly (TSV output gives a confidence per word). Whole page when the
  PDF has under 30 words; only large images (≥10% of the page, ≤5 PDF words over them) otherwise.
  Lines with mean confidence < 60, or with no real token, are dropped and counted. OCR lines that
  repeat PDF words in place are dropped. Layout mode psm 3 (sparse psm 11 made far more junk on
  drawings). Render ≤ 7000 px long side, 150–300 dpi. Pages are OCR'd in parallel processes.
- **Previews:** one JPEG per page, 1600 px long side, in object storage. Detail images are rendered
  on demand from the PDF (step 8 and agents), not stored for every page.
- **Search:** `GET /projects/{id}/search?q=` — Postgres full-text (`websearch_to_tsquery`, English
  stemming, quoted phrases), block-level hits with the matching lines' boxes, plus page-level hits for
  words that match only across blocks.
- **Speed fixes found on the samples** (general, kept): text extraction without image bytes (4 s → 0.1 s
  on photo sheets); word-direction lookup with plain comparisons (100 s → 2 s on a dense sheet).
  Old and new line/phrase output compared on 74 sheets: identical.
- **Known limit:** text drawn as vector outlines on a page that also has real text is not detected
  (no OCR is triggered); coverage (step 7) must report it.

Gemini answers are cached (key = hash of model + prompt + inputs), so reruns cost nothing. For now
the existing on-disk cache folder is mounted into the worker; a `gemini_cache` table comes when we
deploy. Each job records Gemini calls made.

## 5. Preparing for code checks (Phase C) now

No code text, rules or checking engine in Phase A. But these are extracted now, or checks can't run
later:

1. **Which code applies:** code editions cited on drawings and reports ("2022 CBC", "ASCE 7-16",
   "ACI 318-19") stored as facts; jurisdiction and permit application date (the date decides the
   adopted edition).
2. **Code inputs** (decide which sections apply): occupancy, construction type, risk category,
   seismic design category, site class, wind speed and exposure, snow load. Catalog items; missing
   ones become gaps.
3. **Shared vocabulary:** fact catalog keys (e.g. `allowable_bearing_psf`, `site_class`) are the same
   keys code rules will use. Start small (~30 fact types), add when a check needs one. Versioned.
4. **Usable numbers:** value + normalised unit + raw text. Conditions: keep the quote, parse only
   common patterns ("for footings ≥ 18 in deep"); agents read the rest.
5. **Exact location** for every fact (page, box, quote) so a finding can point at the violation.

## 6. Database (PostgreSQL)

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

## 7. API (first version)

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

## 8. What Phase A extracts

| Group | Items | Role |
|---|---|---|
| Project basics | name, address, parcel, scope, code editions, risk category, design loads, materials, special inspections, deferred submittals, sheet index | info / provided |
| Every sheet | title block, seal (name, license, discipline, expiry, signed), views with number/title/scale, notes as statements, references | info |
| Geotech reports | firm, date, project no, citations, supersedes; borings, groundwater; seismic values; foundation recommendations; slab, wall, grading recommendations; required observations | requirement |
| Foundations on drawings | footings, grade beams, piers by mark: size, top/bottom, reinforcement; schedules; details with dimensions | provided |

Not in Phase A: framing and lateral system, calcs, civil beyond title blocks, code text.

## 9. What the agents receive (Phase B, designed now)

Agents run in the worker, inside LangGraph, with its Postgres checkpointer (human review pauses are
stored in the same database). They get:

1. The **project brief** from `briefs` (about two pages; every line carries ids).
2. **Read-only tools** that query Postgres and object storage: `find_facts`, `search_text`,
   `read_section`, `list_views`, `get_entity`, `follow_references`, `show_region` (crop from the
   stored render), calculators.
3. **Checked write tools**: `record_value` (must point to a box and pass verification) and
   `report_finding` (evidence ids must exist).

Never the raw database or whole PDFs.

## 10. Build order

| Step | Deliverable | Test |
|---|---|---|
| A0 ✅ | docker compose (postgres, redis, SeaweedFS S3), models, Alembic, FastAPI (projects, slot upload, intake, jobs), RQ worker, Next.js upload + intake + progress (commit ac466c1) | 3 packages uploaded via API, intake matches local runs |
| A1 | steps 0–1: clean-up audit; pages, text blocks, OCR, search | page counts right on all 3; search finds known phrases with page |
| A2 | steps 2–4: document type, drawing structure + statements, report structure; answer keys drafted (Claude) and checked (user) | scores on Oaks + SGRCG, then Tide |
| A3 | steps 5–6: views on structural sheets, fact catalog + key values | scores; Gemini calls estimated and approved first |
| A4 | steps 7–8: coverage, gaps, viewer, brief | gaps list and brief checked by eye |

Replaces the earlier order (A1 "run existing Oaks pipeline, import cache to DB"), dropped because it
kept Oaks hardcoding.

## 11. Consider later (discussed 2026-11-05, not in Phase A)

| Idea | Why it was postponed | When to revisit |
|---|---|---|
| **Entities by mark** (footing F1 linked across plan, schedule, detail) | full-text search already finds "F1" everywhere; the agent can join | Phase B, if agents struggle to join elements |
| **Correction comments** parsed one by one (number, text, code section cited, response, sheets) | only for resubmittals; letters are still stored and searchable | Phase B, as test data (real reviewer comments citing code sections, e.g. Tide) |
| **Changes between cycles** (revision clouds, changed values vs previous set) | needs two versions of one project; we have none | when a sample with two cycles is found |
| **Views on all sheets up front** | ~1 Gemini call per sheet (Tide alone 157 sheets); non-structural sheets are not our focus | if on-demand splitting is too slow for agents |
| **`gemini_cache` table in Postgres** | mounting the on-disk cache is enough in development | at deployment / multiple workers |
| **LLM topic tagging of statements** | keyword tagging from the catalog is free | if keyword tags miss too much |
| **Full condition parsing** | hard; quote + common patterns is enough | when code rules need structured conditions |
| **Large ontology for the catalog** | over-design risk; start ~30 fact types | grows with Phase C checks |
| **OCR accuracy** (discussed 2026-11-05): decide OCR by area (ink not covered by PDF text) instead of the 30-word / image rules; check the PDF text layer against the render (broken encodings, hidden or white text); detect text direction and OCR rotated text upright; pick resolution from text height; keep low-confidence lines (flagged, out of search) instead of dropping; per-page "ink explained" share for coverage | step 1 is good enough to build steps 2–6 on; accuracy work needs text answer keys first | after A2, with text answer keys (character error rate, phrase recall, junk from linework) |
| **Two independent readers for key values** (PDF/OCR text and Gemini on the crop; disagreement goes to a person) | belongs with fact extraction | step 6 |
| **Source crop for every fact** (one click to confirm) | needs facts first | steps 6 and 8 |

## 12. Decisions

1. PostgreSQL (not SQLite) for all data; object storage for PDFs and images, keys in the DB.
2. Redis queue + worker for extraction jobs.
3. Next.js frontend; viewer draws boxes over page renders.
4. Login and multiple counties: tables ready now, real authentication later.
