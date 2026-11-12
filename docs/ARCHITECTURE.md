# Architecture

Status: **starting design, 2026-11-12.** It comes from `DECISIONS.md` (Part 5) and `ARCHITECTURE_REVIEW.md`.
It is the default, not a contract. Each ticket explores its part in depth and may change it (see `TICKETS.md`, "How we
work a ticket"). When a ticket changes something here, update this file in the same change.

Related:
- `docs/AGENTS.md`: how check agents are written;
- `docs/SYSTEM_DESIGN_V2.md`: the extraction engine in detail;
- `docs/TICKETS.md`: the work.

---

## 1. What the system does
County and city building departments receive building-permit submissions (commercial buildings and houses).
1. The platform reads every drawing and report.
2. It checks them against each other and against the building codes.
3. It hands reviewers prepared, evidence-backed findings.
4. Reviewers confirm the findings, send corrections, take resubmittals and approve.
5. Each county maps the work to its own team through workflow templates (phase 1) or a visual builder (phase 2).

## 2. Layers
```
┌──────────────────────────────────────────────────────────────────────────────┐
│ 1. Input        applicant portal · forms · document slots · contacts · submit │
├──────────────────────────────────────────────────────────────────────────────┤
│ 2. Extraction   pages → … → facts → agents                     (per version,  │
│                 shared by every county, never configured per county)          │
├──────────────────────────────────────────────────────────────────────────────┤
│ 3. Assistant    workflow run (county template) → check agents → findings      │
├──────────────────────────────────────────────────────────────────────────────┤
│ 4. Review       tasks · findings → comments · notes · rounds · PDF · approval │
└──────────────────────────────────────────────────────────────────────────────┘
 Cross-cutting: tenancy · auth · config · activity log · outbox (email/SSE) · usage
```
Rules:
- Each layer reads only the stored output of the layer above it.
- Agents never open the raw PDF.
- Missing data is an extraction fix.

## 3. Components (one deployable app)
| Component | Tech | Notes |
|---|---|---|
| API | FastAPI (`backend/app`) | REST + OpenAPI; modules per layer (see §10) |
| Worker | RQ on Redis | Short machine steps: extraction steps, agent runs, PDF jobs, outbox sending |
| Scheduler | rq-scheduler or cron | Timeouts, due dates, retries, nightly backup |
| Database | Postgres 17 | All state, including workflow state; row-level security per county |
| Files | S3-compatible (SeaweedFS in dev) | Keyed by content hash; signed upload URLs |
| AI | Gemini through `pipeline/gemini.py` adapter | Cache keyed on prompt + data; every call logged |
| Frontend | Next.js + IBM Carbon (`frontend/`) | Portal and staff areas in one app |
| Engine | `pipeline/` | Extraction steps and agents; pure Python, no web code |

## 4. Data model (starting point)
Every table has `jurisdiction_id` unless marked *global*.

**Tenancy and people**
| Table | Purpose |
|---|---|
| `jurisdictions` *(global)* | A building authority (county or city): name, slug for the URL, settings, adopted codes |
| `users` *(global)* | Email, password hash, name, MFA later |
| `memberships` | User × jurisdiction × role (`county_admin`, `review_lead`, `reviewer`, `outside_reviewer`) plus the disciplines or applications they are limited to |
| `platform_roles` *(global)* | `platform_root` users |
| `support_grants` | County-granted, time-limited support access (C11) |
| `sessions` *(global)* | Server sessions (httpOnly cookie) |

**Configuration** (versioned JSON, seeded from YAML in `config/`)
| Table | Purpose |
|---|---|
| `permit_types` | e.g. commercial building, house; holds the current version pointers |
| `config_versions` | Form schema, document slots with JSONLogic conditions, workflow templates, comment templates, numbering format. Immutable once used |
| `code_sections` *(global)* | Code, edition, section, title, our summary, key values |

**Applications**
| Table | Purpose |
|---|---|
| `applications` | Record number, permit type, form answers, address (+ lat/long when geocoded), state (§5), pinned config versions, owner user |
| `contacts` | Name, email, role (owner, engineer of record, contractor…) |
| `versions` | A file set of a project: `number` (1, 2…), `status` (`open`: files can change; `frozen`: extraction started, files fixed), `created_at`, `frozen_at` |
| `files` | `sha256`, name, slot, size, storage key `files/<sha256>`; belongs to a version. A new version copies the previous version's rows (same stored object); previews are stored by content too (`previews/<sha256>/<n>.jpg`) |
| `rounds` | A review cycle on one version: opened, released, outcome |

**Extraction output** (per version, append-only)
- Tables: `pages`, `blocks`, `documents`, `sheets`, `regions`, `sections`, `tables`, `statements`, `links`, `facts`.
  These are today's tables, plus `version_id` (indexed FK). Each version has its own full set of rows; a run only replaces
  the rows of its own version, so other versions are never changed.
- Runs: `extraction_runs` (today's `jobs`, which also carry `version_id`) records each run, its steps and its progress.
  Steps that use Gemini report `gemini_cache_misses`.
- `corrections` (built, T0.11): a reviewer's fix to one extracted value: `project_id`, `version_id` (where it was made),
  `target` table, `row_id`, `match_key` (JSON), `field`, `old_value`, `new_value` (JSON), `who` (free text until accounts
  exist), `reason`, `created_at`, `withdrawn_at`. Never edited: withdraw it and add a new one. Extraction rows are never
  changed; `Context` applies corrections and adds `corrected: {field: {old, new, by, at, id, reason}}` to the row.
  - Allowed (one list, `backend/app/corrections.py`): `sheets` (`number`, `title`, and the seal fields the seals agent
    reads, `seals.name`, `seals.expiry`, `seals.license_number`: they live in `sheets.sources.read.seals`, not in
    `regions`) and `facts` (`value_text`, `value_num`, `unit`).
  - Match key (from extraction values, never ids, pages or boxes): sheet = number as read + document kind (no number:
    title; neither: file and page); seal = the sheet's key + the seal's name as read; fact = topic + document (kind,
    number, firm) + condition + quote. Text is upper-cased with spaces collapsed.
  - Applied for a version: corrections made on it apply to their row (by match key if that row was extracted again),
    corrections from earlier versions by match key; withdrawn ones are ignored; the newest wins per row and field.
  - API: `POST /projects/{id}/corrections`, `GET /projects/{id}/corrections?version=` (those that count for the version,
    withdrawn ones included), `POST /corrections/{id}/withdraw`.

**Assistant and review**
| Table | Purpose |
|---|---|
| `workflow_runs` | Application × version × template version; state |
| `step_runs` | One per step: agent or human, state, attempts, timings |
| `tasks` | Human work: queue (discipline), assignee, due date, state |
| `findings` | The format in `AGENTS.md` §3; belongs to a run and a round; carries a `fingerprint`. Built (T0.5) with `project_id` and `version_id`; round and step run come with T5/T6 |
| `comments` | From a finding or written by hand; text, code ref, evidence, round, status (open/resolved/withdrawn), visibility (internal note or applicant) |
| `comment_responses` | Applicant's answer per comment (optional box, I6) |
| `decisions` | Every confirm/edit/dismiss on a finding: who, when, reason |
| `approvals` | Per discipline and final, plus the stamped file |

**Cross-cutting**
| Table | Purpose |
|---|---|
| `activity` | Append-only log: who, what, when, on which record |
| `outbox` | Emails, server-sent events and later webhooks; written in the same transaction, sent by the worker |
| `llm_calls` | One row per Gemini ask: project, version, job, step (agent ids later), label, model, cache hit, tokens in/out, seconds, error (key hidden). No cost column: compute it from tokens and model. Jurisdiction comes with tenancy |

## 5. Application states
```
draft → submitted → processing → intake ─┬→ returned (→ draft)
                                         └→ in_review(round n) → corrections_sent → resubmitted → processing → …
                                                               └→ approved → (closed)
any open state → withdrawn ;  draft/corrections_sent idle too long → expired
```
- The state decides "whose turn": the applicant in draft, returned and corrections_sent; staff otherwise.
- `processing` = extraction for the new version. A workflow run starts only when extraction is finished.

## 6. Versions, rounds and carry-over
- Each submit or resubmit creates a **version**. Files whose hash matches the previous version are reused (same stored
  object and previews). Extraction re-runs on all files of the new version, but costs nothing for unchanged pages:
  Gemini answers and OCR output are cached by content (`cache/gemini`, `cache/ocr`). Starting extraction freezes the
  version. Reads default to the newest frozen version (`?version=n` for another).
- Each version under review has one **round**. Findings and comments belong to the round.
- **Carry-over:** when a round opens on version n+1, every open comment from round n is copied forward.
  - If the agent finding behind a comment no longer appears (same fingerprint missing), it is marked "may be resolved"
    for the reviewer.
  - Decisions on findings with the same fingerprint carry over.

## 7. Tenancy and access
- **Isolation:** every query filters by jurisdiction. Postgres row-level security uses the request's jurisdiction
  (`SET app.jurisdiction`) as a second guard.
- **Authorization:** one function, `can(user, action, resource)`, backed by a role × action table. Endpoints call it;
  nothing checks roles inline.
- **Outside reviewers:** limited to the applications and disciplines they are given.
- **Platform root:** manages jurisdictions and sees usage, but not application data without a support grant.
- **Passwords and sessions:** argon2; login rate limit; reset tokens hashed and expiring; server sessions in an
  httpOnly cookie.

## 8. Workflow runner
- **Templates** are our own JSON graph: steps with an agent id and config, or a human step with a queue, plus edges.
  The phase 2 React Flow builder edits the same format.
- **Starting a run:** a `workflow_run` is created when extraction for a version finishes.
- **Machine steps** are enqueued to RQ and are safe to retry. They write findings and a `step_run` result.
- **Human steps** create `tasks` in a discipline queue. Completing the task advances the run.
- **The scheduler** handles timeouts, due dates and stuck steps.
- **Side effects** (emails, SSE events) go through the `outbox`.

## 9. Engine (`pipeline/`)
- **Extraction steps:** today's steps, changed to write per version and to reuse by file hash. Design:
  `SYSTEM_DESIGN_V2.md`.
- **Agents:** `pipeline/agents/`, interface in `AGENTS.md`. They read through a read-only `ctx` (extraction +
  corrections + application + code sections).
- **The Gemini adapter** (`pipeline/gemini.py`) has no database or Redis code. The backend passes in an `on_call(record)`
  callback (`jobs._gemini` writes an `llm_calls` row in its own short session, so a failing step keeps its rows) and a
  `limiter` (`pipeline/ratelimit.py`, Redis INCR per clock minute, shared by all workers, `GEMINI_RPM` in
  `backend/dev.env`, default 60, 0 = off). A cache hit or offline miss is logged but never waits on the limiter; each real
  request (every retry) waits and is logged. Scripts without Redis pass no limiter.
- **Workers:** `docker-compose.yml` runs the `worker` service with 2 replicas (no `container_name`); RQ names each one itself.

## 10. Backend modules (`backend/app`)
| Module | Holds |
|---|---|
| `tenancy` | jurisdictions, memberships, the authorization function |
| `auth` | users, sessions, password reset |
| `config` | permit types, config versions, templates |
| `applications` | applications, contacts, versions, files, states |
| `extraction` | runs and read APIs for extraction data |
| `workflows` | runs, steps, tasks |
| `review` | findings, comments, decisions, rounds, approvals, PDFs |
| `platform` | usage, support grants, root admin |
| `shared` | activity, outbox, storage, db |

## 11. Frontend
- **Route groups:**
  - `(portal)/[county]/…`: permit types, wizard, my applications, application page;
  - `(staff)/[county]/staff/…`: queue, intake, review workspace, admin;
  - `(platform)/…`: root admin.
- **Auth:** checked on the server (middleware plus server components).
- **API types:** generated from OpenAPI (`openapi-typescript`).
- **Reuse:** today's viewer, findings list, sheets, references and values pages move into the review workspace.

## 12. Operations
- **Phase 1:** Docker Compose locally (L1).
- **Backups:** nightly `pg_dump` and a storage copy; one tested restore.
- **CI:**
  - unit tests;
  - county isolation tests;
  - the Oaks score run (no drop allowed);
  - type check.
- **Tests run without API keys,** because the Gemini cache is used as fixtures.
- **Secrets** only in `.env`, never in images or code.
