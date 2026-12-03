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
| Scheduler | Own loop, compose service `scheduler` (`backend/app/scheduler.py`) | Every 30 s runs its task list. Built (T1.5): enqueues `send_outbox`. Later: timeouts, due dates, stuck steps. Backups have their own service |
| Database | Postgres 17 | All state, including workflow state; row-level security per county |
| Files | S3-compatible (SeaweedFS in dev, signed requests only) | Keyed by content hash; browsers PUT to a signed URL at `incoming/<file id>`, the intake job moves it to `files/<sha256>` (T3.4) |
| AI | Gemini through `pipeline/gemini.py` adapter | Cache keyed on prompt + data; every call logged |
| Frontend | Next.js + IBM Carbon (`frontend/`) | Portal and staff areas in one app |
| Engine | `pipeline/` | Extraction steps and agents; pure Python, no web code |

## 4. Data model (starting point)
Every table has `jurisdiction_id` unless marked *global*. **Built (T1.1)** on all 17 tables that existed then (projects, versions, files, jobs, llm_calls, pages, blocks, documents, sheets, regions, sections, tables, statements, links, facts, findings, corrections), and on every county table added since (memberships, invitations, activity, support_grants, permit_types, config_versions): `String(36)` FK to `jurisdictions`, NOT NULL, indexed, row-level security (§7). A new table must add it (model mixin `Tenant` in `backend/app/models.py`) and the migration must enable and force RLS with the standard policy; `validation/test26_isolation.py` fails if a table is missed.

**Tenancy and people**
| Table | Purpose |
|---|---|
| `jurisdictions` *(global)* | A building authority (county or city): `id`, `name`, `slug` (unique; URLs and the `X-Jurisdiction` header), `state`, `settings` JSONB, `adopted_codes` JSONB, `created_at`. **Built (T1.1)**: the migration makes "Demo County" (slug `demo`) and puts all existing rows in it. The app role can read it, not write it: the platform root creates and renames counties through two `SECURITY DEFINER` functions (T1.4, §7 "Platform root"). `projects.jurisdiction` (free text) stays as the authority name shown on the form. The `settings` and `adopted_codes` columns stay unused (the app role cannot write this table): a county's settings are in `jurisdiction_settings` (T2.7, §7b) |
| `users` *(global)* | Email, password hash, name, MFA later; `is_platform_root` (T1.4: set only by `scripts/make_root.py` as the owner, the app role has no privilege on that column) |
| `memberships` | User × jurisdiction × role (`county_admin`, `review_lead`, `reviewer`, `outside_reviewer`) plus the disciplines or applications they are limited to, and an optional end date (built, T1.3 and T1.6) |
| `invitations` | A county admin's emailed, single-use invitation to a role (hashed token, 7 days; built, T1.6; §7 "Members and invitations") |
| `support_grants` | County-granted, time-limited, read-only support access for a platform root (C11; built, T1.4; row-level secured; §7 "Platform root") |
| `platform_events` *(global)* | The platform audit log: logins, password changes, accepted invitations, the root's own acts. Append-only (built, T1.4; §7) |
| `user_mfa`, `mfa_recovery_codes` *(global)* | A platform root's TOTP second factor (encrypted secret, last accepted step) and its hashed one-time recovery codes (built, T1.8; §7 "Platform root") |
| `sessions` *(global)* | Server sessions (httpOnly cookie) |

**Configuration** (versioned JSON in the database, edited in the app; starter templates in `config/templates/`; "Configuration" below)
| Table | Purpose |
|---|---|
| `permit_types` | **Built (T2.1).** A kind of permit a county accepts: `key` (snake_case, unique per county), `name`, `active`, `current_version_id`. Never deleted by the app role |
| `config_versions` | **Built (T2.1).** One version of a permit type: `number`, `state` (`draft` or `published`), `content` JSONB, `content_sha256`, who and when created, published and first used. Content today: form (JSON Schema + UI hints), document slots with JSONLogic conditions, `settings` (open; later tickets add workflow templates, comment templates, due days, numbering format). Immutable once published (trigger) |
| `code_sections` *(global)* | **Built (T2.6).** The code library (decision P11: no code text): `code` (`IBC`, `CBC`, `ASCE7`, `IRC`), `edition` (`2021`; `7-16` for ASCE 7), `section` (as numbered, e.g. `1613.2.5`, `Table 1.5-2`), `title`, `summary` (ours, at most 400 characters), `key_values` JSONB (facts only: thresholds, table references, formulas, `fact_topics` that link it to extracted facts), `related` (refs `"<CODE> <edition> <section>"`; a CBC entry's first ref is the IBC section it follows), `source_note`, `updated_at`; unique (code, edition, section). No `jurisdiction_id`, no row-level security; the app role has SELECT only (migration `d6f2a8c41b95`). Seeded from `config/code_library/<code>-<edition>.yaml` (JSON Schema `config/schemas/code_library.schema.json`; `editions.yaml` says which editions exist, which ASCE 7 each adopts and what a state code is based on) by `scripts/load_code_library.py` (idempotent, as the owner). Read through `ctx.code` / `ctx.code_search` (`AGENTS.md` §2) and `GET /code-library`, `GET /code-library/{code}/{edition}/{section}`, `GET /code-library/editions` (action `code.read`: every role but applicants; global data, still needs a session and a county). Helpers in `backend/app/codelib.py` (`parse_edition`, `adopted_asce7`, `based_on`, `entry_for`). Held now: IBC 2018 and 2021 (97 each), CBC 2016 (96), 2019 and 2022 (97), ASCE 7-10 (35) and 7-16 (37), IRC 2018 and 2021 (26 each); scope in `docs/research/code_library_scope.md` |
| `jurisdiction_settings` | **Built (T2.7).** One saved version of a county's settings: `number` (1, 2, ...; unique per county), `content` JSONB (branding, adopted codes, numbering, due days, email wording; `config/schemas/jurisdiction_settings.schema.json`), `content_sha256`, `changed` (the parts that differ from the previous version), `created_by` (a plain user id: the history outlives the user), `actor_kind` (`user` or `platform`), `created_at`. Row-level security (forced). **Immutable**: the app role has INSERT and SELECT only and a trigger refuses UPDATE, DELETE and TRUNCATE (the owner may DELETE only with `app.purge_settings = 'on'`, test clean-up). The current settings are the highest `number` (migration `a8c3e5b17d94`) |
| `record_counters` | **Built (T2.7).** The sequence behind record numbers: `stem` (the number with its sequence left out, e.g. `BLD-2026-#`; unique per county), `last_value`. Row-level security (forced); the app role may INSERT, SELECT and UPDATE, never DELETE |

**Applications**
| Table | Purpose |
|---|---|
| `applications` | Record number (**built, T2.7**: `projects.record_number`, nullable, unique per county, given from the county's numbering format when a permit type is pinned), permit type, form answers, address (+ lat/long when geocoded), state (§5), pinned config versions, owner user |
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
| `activity` | Append-only log: who, what, when, on which record (built, T1.7; §7 "Activity log") |
| `outbox` | Emails, server-sent events and later webhooks; written in the same transaction, sent by the worker. Built (T1.5) as a platform table: no row-level security, nullable `jurisdiction_id` for reporting. Columns: id (also the idempotency key), kind, payload, status (`pending`, `sending`, `sent`, `failed`), attempts, next_attempt_at, claimed_at, last_error, created_at, sent_at. `app/outbox.py` |
| `llm_calls` | One row per Gemini ask: project, version, job, step (agent ids later), label, model, cache hit, tokens in/out, seconds, error (key hidden). No cost column: compute it from tokens and model |

## 5. Application states
```
draft → submitted → processing → intake ─┬→ returned (→ draft)
                                         └→ in_review(round n) → corrections_sent → resubmitted → processing → …
                                                               └→ approved → (closed)
any open state → withdrawn ;  draft/corrections_sent idle too long → expired
```
- The state decides "whose turn": the applicant in draft, returned and corrections_sent; staff otherwise.
- Built so far (T3.3): `projects.state` is `draft` or `in_review`. A draft is the applicant's only: staff, support, outside reviewers and
  agents do not see it and it cannot be extracted (`authz.can`, `authz.project_filter`, `main.extract`). T3.6 (done) adds the others: `app/states.py` holds the allowed moves; submit goes draft → submitted → processing, and the worker moves processing → intake when extraction ends. Submit stores the typed-name certification (time, IP) and the county record number.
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
- **Isolation (built, T1.1):** Postgres row-level security is the guard. Every table with `jurisdiction_id` has
  `ENABLE` + `FORCE ROW LEVEL SECURITY` and one policy
  `USING (jurisdiction_id = current_setting('app.jurisdiction', true)) WITH CHECK (same)`: with no variable set a query
  returns no rows, and a row for another jurisdiction cannot be inserted or moved.
  - **Roles.** The owner `fyp` runs migrations and backups (`MIGRATION_DATABASE_URL`; in dev it is a superuser, so it
    bypasses RLS: with a non-superuser owner it needs `BYPASSRLS` for `pg_dump`). The API and worker connect as the
    login role `fyp_app` (`DATABASE_URL`): not owner, not superuser, no `BYPASSRLS`; SELECT/INSERT/UPDATE/DELETE on the
    tables (default privileges cover future ones), SELECT only on `jurisdictions`. The migration creates the role;
    its password comes from `APP_DB_PASSWORD` (`fyp_app` in dev).
  - **Setting the variable.** `backend/app/db.py`: a contextvar `current_jurisdiction` (the jurisdiction id). A SQLAlchemy
    `after_begin` event runs `set_config('app.jurisdiction', id, true)` (transaction-local, so a pooled connection never
    keeps it, and it is set again in each new transaction). New rows get `jurisdiction_id` from the contextvar as a column
    default (`jurisdiction_default`), for ORM and core inserts alike; it is never read from a request body. No context
    set: writing raises, reading returns nothing.
  - **API.** The dependency `access` (`main.py`, `async` so the value reaches the endpoint) takes the user from the session
    cookie (401), the county slug from the `X-Jurisdiction` header (or `?jurisdiction=`, for an `<img>`; 400 without),
    resolves it to an id, sets the contextvar and looks up the user's role there (see Authorization). Unknown county, or no
    role in it: the same 404. A project or any other row of another jurisdiction is simply not found (404). There is no
    dev default county any more (T1.3); scripts and tests that open their own database session use `SCRIPT_JURISDICTION`.
  - **Worker.** A job row carries `jurisdiction_id`; the id is also passed to the RQ function
    (`run_intake(job_id, jurisdiction_id)`, `run_extraction(...)`) because the worker cannot read the job row before the
    jurisdiction is set. `_run` sets the contextvar before opening a session; Gemini call logging, which runs in
    threads, sets it again.
  - **Shared stored files.** Objects are keyed by content hash across all jurisdictions, so "is another file using this
    hash?" (deleting a file) must see every jurisdiction: the function `file_hash_in_use(hash, except_id)` runs
    `SECURITY DEFINER` and returns only true or false. Same-content files of two counties therefore share one object; whether to
    separate them per county is open (T1.x / production storage layout).
  - Checks: `validation/test26_isolation.py` (catalog, database, API).
- **Authorization (built, T1.3; `backend/app/authz.py`):** one function, `can(who, action, project)`, backed by the table
  `PERMISSIONS` (role -> set of `<thing>.<verb>` actions). `who` is the logged-in user, the county and the role there.
  Endpoints get the check from a dependency `need("<action>")` (`main.py`); no role is tested anywhere else. A test
  (`test29_authz.py`) lists the app's routes and fails when one but `/health`, `/auth/*` and `/platform/*` (those have `need_root()`) lacks `need(<known action>)`.
  - **Memberships.** Table `memberships` (user, jurisdiction, role, `limits` JSONB, `ended_at`, `expires_at`; row-level security by county
    like the other county tables; one active membership per user and county). Roles: `county_admin`, `review_lead`,
    `reviewer`, `outside_reviewer`. **Lookup:** `access` first sets the contextvar from the slug (the `jurisdictions` table
    is readable and a slug is not a secret), then reads the user's active membership *under row-level security*, so only that
    county's memberships can be seen. No membership function with elevated rights is needed. No membership: if the user owns a
    project there (`projects.owner_user_id`) the role is `applicant`, else 404.
  - **Role x action** (a dot means allowed). Staff = county admin, review lead, reviewer: they have the same actions today
    (review lead and admin differ once workflow exists); only the county admin has `member.manage` (the member and invitation
    endpoints, T1.6), `support.manage` (support grants, T1.4) `config.manage` (permit types and their configuration, T2.1; staff and `support` have `config.read`) and `settings.manage` (the county's settings, T2.7; staff and `support` have `settings.read`). `support` is not a membership: it is a platform root under an
    active support grant of that county ("Platform root" below): everything to read, nothing to write. An ended membership, or an outside reviewer's one past `expires_at`, gives no role (the lookup skips it).

    | Action | admin | lead | reviewer | outside | applicant | support |
    |---|---|---|---|---|---|---|
    | `slots.read` | . | . | . | . | . | . |
    | `project.create` | . | . | . | | | |
    | `project.list`, `project.read`, `version.read`, `job.read` | . | . | . | . | . | . |
    | `project.update` | . | . | . | | . | |
    | `version.create`, `file.upload`, `file.delete` | . | . | . | | . | |
    | `extract.run` | . | . | . | | | |
    | `extraction.read` (pages, documents, sheets, links, notes, regions, facts, sections, search, previews) | . | . | . | . | | . |
    | `finding.read` | . | . | . | . (own disciplines) | | . |
    | `correction.read` | . | . | . | . | | . |
    | `correction.create`, `correction.withdraw` | . | . | . | | | |
    | `activity.read` | . | . | . | | | . |
    | `member.manage` (members and invitations, below) | . | | | | | |
    | `support.manage` (support grants and the support log, below) | . | | | | | |
    | `config.read` (permit types, versions, YAML export; T2.1) | . | . | . | | | . |
    | `config.manage` (create, edit drafts, publish, import, switch off; and the starter-template list) | . | | | | | |
    | `settings.read` (county settings, their history, adopted editions, number preview; T2.7) | . | . | . | | | . |
    | `settings.manage` (save settings, upload the logo) | . | | | | | |
    | `code.read` (the code library, T2.6) | . | . | . | . | | . |
    | `access.read` (`GET /me/access`: own role, limits, actions and the county's branding; also the logo) | . | . | . | . | . | . |
  - **Resource limits.** An outside reviewer reaches only the projects in `limits.applications` and sees only findings whose
    `discipline` is in `limits.disciplines` (empty or missing: nothing; no wildcard). An applicant reaches only projects with
    `owner_user_id` = them, and gets no extraction, findings or corrections (what an applicant sees of the review is decided
    with the portal, step 3; applicants cannot create projects yet). Lists (`GET /projects`) are filtered the same way.
  - **Refusals.** A project the user may not read is 404 (as if it did not exist); an action the role lacks on a project it can
    read is 403. Extracted data discipline-filtering beyond findings (sheets by discipline) is not done yet.
- **Activity log (built, T1.7; `backend/app/activity.py`, table `activity`):** one county table (`jurisdiction_id`, row-level
  security like the others) that is append-only in the database: `fyp_app` has INSERT and SELECT only, and a trigger refuses
  UPDATE, DELETE and TRUNCATE for everyone (the owner may DELETE only inside a transaction that sets
  `app.purge_activity = 'on'`: retention purges (M4) and test clean-up; never UPDATE). Columns: `project_id`, `version_id`,
  `actor_user_id` (plain ids, no foreign keys: the log outlives the rows it names), `actor_kind` (`user`, `system`,
  `support`; a user or support row must have an id), `event`, `target_type` + `target_id`, `payload` JSONB (small, at most
  2000 characters when written, no secrets, tokens or file contents), `created_at`.
  - **Writing.** One helper, `activity.record(session, who, event, project_id=, version_id=, target=(type, id), payload=)`.
    It only adds the row to the caller's session, so it commits or rolls back with the change it describes. `who` is the
    request's `Access`, or None for the system. Every endpoint that changes data calls it; `validation/test30_activity.py` lists
    the app's routes with an unsafe method, calls each as a county admin and fails if one writes no activity (or has no
    entry in its test), unless the route is in a short allow-list with a reason (today only `/auth/*`).
  - **Events** (`<thing>.<past tense>`): `project.created`, `project.updated` (field names; `warnings_accepted` value),
    `version.created`, `file.upload_started`, `file.uploaded` (payload `direct: true` for signed uploads), `file.deleted`, `extraction.requested` (by a user), `extraction.started`,
    `extraction.finished`, `extraction.failed`, `intake.finished`, `intake.failed`, `agents.run` (by the system, from the
    worker), `correction.created`, `correction.withdrawn`. `permit_type.created`, `permit_type.updated`, `config.draft_saved`, `config.draft_discarded`, `config.published` (T2.1; about a permit type or a version, so no project; the payload has the key, version number and a 12-character hash prefix, never the content). `member.invited` (also a resend, `resent: true`, or a replacing invitation, `replaced: true`),
    `member.invite_revoked`, `member.joined` (the joiner is the actor), `member.role_changed`, `member.ended` (T1.6; about a person, so
    no project; the payload has the email and role, never a token or link), `support.granted`, `support.revoked` (T1.4; the
    grantee, hours and reason), `support.accessed` (T1.4, written by `main.access` for every request under a grant, see "Platform root"),
    decisions and comments with their tickets: each new endpoint adds its events and a step in test30. `actor_kind` is `user`,
    `system`, `support` (a platform root under a grant) or `platform` (the root's own act in a county: `member.invited` for an admin, and the `permit_type.*` / `config.*` events of the root's configuration work).
  - **Auth events are not in `activity`** (login, failed login, logout, password reset and change): users have no county, so a
    row would have no jurisdiction. They go to the platform audit log `platform_events` (T1.4, "Platform root" below).
  - **Reading.** `GET /projects/{id}/activity?limit=50&offset=0` (action `activity.read`: admin, review lead, reviewer; an
    outside reviewer or applicant who can read the project gets 403) returns `{items, total, limit, offset}`, newest first;
    each item has the actor's current name (`actor_name`, null for the system) and the version number.
  - `Correction.who` is now the logged-in user's name (a `who` in the request body is ignored); the activity row carries the
    user's id.
- **Members and invitations (built, T1.6; `backend/app/members.py`, accept in `auth.py`):** a county admin (`member.manage`)
  invites by email with a role (C3, C8). A separate county table `invitations` (row-level secured; `fyp_app` has no DELETE),
  not `auth_tokens`: a token of `auth_tokens` belongs to an existing user and has no county, while an invitation is for an email
  that may have no account, is about one county and carries a role, limits and an end date. `token_hash` (sha256 of a random
  token), `valid_until` (7 days), `accepted_at`, `revoked_at`; one pending row per email and county (a unique partial index; a new
  invitation revokes the old one). The mail is the `invite` template through the outbox, with `secret: true` (the link is removed
  once sent). Redis counter `invite_rate:<county>`: 50 invitations (new or resent) per county per hour, then 429.
  - **Accepting** has no county context yet, so the function `invitation_jurisdiction(hash)` (`SECURITY DEFINER`, like
    `file_hash_in_use`; it returns only the county id of a pending, unexpired token) says which county, and the rest runs with that
    county set (row-level security applies). `POST /auth/invite/preview` {token} says what the invitation is for and whether the
    email has an account; `POST /auth/invite/accept` {token, name, password}: an email with no account gets one (verified: the link
    reached its mailbox; name and password required), an existing account must be logged in as that email (401 not logged in, 403
    someone else; the token stays valid after any failure, because the use is one `UPDATE ... RETURNING` in the same transaction
    as the membership). Unknown, used, revoked, replaced and expired tokens are one 400. An expired outside-reviewer membership
    is ended and replaced; a current one is 409.
  - **Admin endpoints** (all `member.manage`, in the request's county, 404 for another county's ids): `GET /members` (members
    not ended, with `expired`, and pending invitations with `expired`), `POST /members/invitations` {email, role, limits,
    expires_at}, `POST /members/invitations/{id}/resend` (new token and 7 days; the old link stops), `DELETE
    /members/invitations/{id}` (revoke), `PATCH /members/{id}` {role, limits, expires_at}, `POST /members/{id}/end`. Ending sets
    `ended_at`; sessions stay but the access check finds no membership. An outside reviewer needs `limits` with at least one
    application of this county and one discipline (free text, lower-cased), may have `expires_at` (UTC, in the future) and no other
    role may have either. The last active county admin cannot be ended or demoted (409; the admin rows are locked, so two admins
    cannot remove each other at once).
  - **Frontend.** `/accept-invite?token=` (name and password, or "log in first" when the account exists) and `/members` (admin
    only: members, pending invitations, an invite dialog with a role select and, for outside reviewers, applications, disciplines
    and an end date; change, end access, resend, revoke). The top bar shows a Members link only when `GET /me/access` lists
    `member.manage`. Checks: `validation/test31_invites.py` (plus test29 and test30).
- **Outside reviewers:** limited to the applications and disciplines they are given (above).
- **Platform root (built, T1.4; `backend/app/platform_root.py`, `support.py`, `audit.py`):** our own staff account (P6, B4, C11). It
  creates counties, invites their admins, may manage their configuration (T2.1) and sees usage; it opens a county's data only inside a grant the county gave.
  - **The flag.** `users.is_platform_root` (default false). Set only by `scripts/make_root.py <email>` (or `seed_dev.py` for the dev
    root) as the database owner: the migration took table-wide INSERT and UPDATE on `users` from `fyp_app` and gave them back per
    column without this one, so no API can set it (test32 tries). A root is never a county member by being root: `access`
    ignores a root's memberships, an invitation to a root's email is refused (409), and a root cannot accept one.
  - **`/platform/*`** (`need_root()`: 401 without a session, 404 for a user who is not a root, as if the page did not exist, 403
    `mfa_required` / `mfa_setup_required` for a root session that has not passed the second factor, below):
    `GET /counties` (usage per county: members, admins, applications, versions, files, pages, findings, Gemini calls and tokens,
    active grants, last activity, this root's own grant window: counts only, no names or content), `POST /counties` {slug, name,
    state} (409 when the slug exists), `PATCH /counties/{id}`, `POST /counties/{id}/admins` {email} (the T1.6 invitation with the
    county set, role `county_admin`; **at any time** since T2.1, founders' decision: it was only while the county had no admin in T1.4; a root's own email is still refused, 409, so a root cannot become a county member; the county's activity records `member.invited` with `actor_kind` `platform` and the audit log `admin.invited`), and the county's configuration routes `/counties/{id}/permit-types...` ("Configuration" below), `GET /counties/{id}/grants`
    (grant metadata), `GET /events` (the audit log). The app role cannot write `jurisdictions` or read across counties, so three
    `SECURITY DEFINER` functions do exactly that: `platform_usage(root id)`, `platform_create_jurisdiction`,
    `platform_update_jurisdiction` (execute for `fyp_app` only; the API calls them only for a root).
  - **Platform audit log** (`audit.py`, table `platform_events`: actor, event, target `type:id`, payload, ip, time; no county, no
    RLS; no foreign keys). Append-only like `activity`: `fyp_app` has INSERT and SELECT, a trigger refuses UPDATE, DELETE and
    TRUNCATE, the owner may DELETE only with `app.purge_platform_events = 'on'` (retention, tests). Events: `login.ok`,
    `login.failed` (the sha256 of the email only, never a password; the actor when the account exists), `logout`, `signup`,
    `password.reset`, `password.changed`, `invite.accepted`, `jurisdiction.created`, `jurisdiction.updated`, `admin.invited`,
    `root.promoted`/`root.removed`, `mfa.reset` (the owner script), `mfa.enrolled`, `mfa.verified`, `mfa.failed`, `mfa.recovery_used`,
    `invitations.purged` (T1.8). `audit.record(session, ...)` joins the caller's transaction; `audit.log(...)`
    writes in its own, for a failed login. Everything the root does that writes goes here.
  - **Support grants** (`support_grants`, a county table, RLS forced; `fyp_app`: SELECT, INSERT, UPDATE of `revoked_at` only): the
    county admin (`support.manage`) creates a grant for a platform root by email: 1-72 hours (a check constraint), a reason, from
    the database clock; the grantee must be an active root (API and trigger); one active grant per root and county (409).
    `GET /support/grants` (status, uses, last use), `POST /support/grants`, `POST /support/grants/{id}/revoke`,
    `GET /support/log` (every visit and grant, county-wide); activity `support.granted`/`support.revoked`.
  - **Access under a grant** (`main.access`): a root with no membership role goes through `support.active_grant` in the request's
    county (RLS). No grant, an expired, revoked or not-yet-started one: the same 404 `Unknown jurisdiction` as for a stranger. An
    active one gives the role `support` (the table above: read only). **Every request under a grant, GET included, writes the
    activity row `support.accessed`** (actor_kind `support`, the grant id, method and path without the query string, and the
    application's id when the path names one, so it shows in that application's activity), in its own transaction inside `access`,
    so a request that is then refused or fails is logged too. Writes under a grant are 403 (still logged).
  - **Frontend.** `/platform` (roots: counties with usage, New county, Invite first admin; login of a root lands here; the top bar
    shows a Platform link when `/auth/me` says `is_platform_root`) and a Support access section on `/members` (grants with hours
    and reason, list with status and use count, End now). The county the UI works in now comes from the user's roles (T3.1, §11),
    so a root picks any county in the top bar.
  - **Mails about a grant** (built, T1.8): the county always knows. When a grant is made, every active county admin (membership
    `county_admin`, not ended, user not disabled) gets the mail `grant_created` (who, the root, reason, end time, link to End now).
    The scheduler task `support.notify_expiring` sends `grant_expiring` once per grant (`support_grants.expiry_notice_sent_at`,
    claimed by one UPDATE in the same transaction as the outbox rows, so two schedulers or a retry never send it twice) when the
    grant is active and has `GRANT_NOTICE_HOURS` (2) or less left. A grant made shorter than 2 hours is therefore announced
    right after it starts, together with `grant_created` (so every grant gets exactly one expiry mail, and a 1-hour grant is not
    announced only when it is nearly over); a revoked grant never gets one. The task goes county by county under RLS (no
    cross-county function needed). Templates `config/email/grant_created.*`, `grant_expiring.*`.
  - **Two-factor sign-in for roots** (built, T1.8; `backend/app/mfa.py`, `auth.mfa_status`): TOTP (RFC 6238, `pyotp`: 6 digits,
    30 s, one step of drift either side). County roles are never asked (not offered; their `/auth/mfa/*` calls are 404).
    - **Tables** (global, no RLS): `user_mfa` (user, `secret_enc`, `enabled_at` null while enrolment is pending, `last_step`) and
      `mfa_recovery_codes` (user, sha256 of each code, `used_at`); `sessions.mfa_at` marks a session that passed the second factor. The
      secret is Fernet-encrypted with `MFA_SECRET_KEY` (without it the three calls answer 503) and never returned again after
      setup; the audit log never holds a secret or a code. `fyp_app` can SELECT, INSERT and UPDATE only the columns enrolment and
      verification change and has no DELETE on either table; the `users` grants did not change.
    - **Enrol** (logged-in root): `POST /auth/mfa/setup` -> `{secret, otpauth_uri}` (shown as text; a replaced pending secret stops
      working); `POST /auth/mfa/confirm {code}` -> turns it on, verifies this session and returns **10 recovery codes** once.
      **Each login:** `POST /auth/mfa/verify {code}` or `{recovery_code}` sets `mfa_at` on that session only. One accepted code
      works once (`last_step` only moves forward, in one UPDATE, so the same code cannot pass twice, even in two sessions). A
      recovery code works once. Wrong or malformed codes: 400 and `mfa.failed`; 5 per account or 20 per address in 15 minutes give
      429 (Redis `mfa_fail:*`; 503 when Redis is down).
    - **Gate.** `/auth/login` and `/auth/me` carry `mfa`: `none` (not a root), `ok`, `required` or `setup_required`. A root session
      that is not `ok` gets **403 `{"detail":"mfa_required"}`** (or `mfa_setup_required` when not enrolled) in `need_root()` on every
      `/platform/*` route and in `main.access` on every county route, so also under a support grant, before the grant is looked up:
      nothing is logged for it. Not gated: `/auth/*` (so a root can log out, enrol and verify) and `/health`.
    - **Turning it off** is not an API: `scripts/make_root.py --reset-mfa <email>` as the DB owner deletes the secret and the codes,
      clears `mfa_at` on that account's sessions (they are `mfa_setup_required` at once) and writes `mfa.reset`; the root enrols
      again at its next login. Platform events: `mfa.enrolled`, `mfa.verified`, `mfa.failed` (method and stage only),
      `mfa.recovery_used` (codes left), `mfa.reset`. Dev: `seed_dev.py` turns it on for the dev root with the fixed
      `DEV_ROOT_TOTP_SECRET` (`backend/dev.env`, base32, a multiple of 8 long), so scripts and tests can compute codes.
    - **Frontend.** After the password a root with `mfa` `required` or `setup_required` goes to `/mfa` (the API client also sends
      a 403 `mfa_*` there): a code page (with "Use a recovery code"), or setup (secret text, the otpauth link, a code field, then the
      recovery codes once). No QR image yet.
    - Not done / decided: the second-factor mark lasts as long as the session (7 days absolute, 12 h idle); no mail when a recovery
      code is used; setup needs only the password session, so a root account should be enrolled right after it is made (the dev
      seed and the runbook do); the key is one Fernet key, rotation is not built.
  - **Clean-up of invitations** (built, T1.8): the scheduler task `members.purge_old_invitations` deletes invitations that were
    accepted, revoked, or expired (`valid_until`) more than `INVITATION_KEEP_DAYS` (30, at least 7) ago, in every county, and writes
    the platform event `invitations.purged` (a count) when it deleted any. `fyp_app` has no DELETE on `invitations` (and should
    not), and the rows are in every county, so the job calls the `SECURITY DEFINER` function `purge_invitations(keep_days)`: it sets
    `app.jurisdiction` county by county itself (so it works whether or not the owner bypasses RLS), deletes only rows that old, refuses
    fewer than 7 days, restores the setting, and returns the count. Running the job as the owner instead would put owner credentials
    in the scheduler container; the function keeps the app role's rights narrow.
  - Checks: `validation/test32_platform.py` (plus test29's role table with the `support` column, test30 and test26) and
    `validation/test33_mfa.py` (second factor, grant mails, invitation clean-up).
  - Not done: a retention job for `platform_events` and `activity` (M4).
- **Accounts, passwords and sessions (built, T1.2; `backend/app/auth.py`):** three global tables, no row-level security
  and no `jurisdiction_id`: `users` (email unique lower-case, argon2id `password_hash`, `email_verified_at`,
  `disabled_at`), `sessions` (id = sha256 of the cookie token; `last_seen_at`, `expires_at`, ip, user agent) and
  `auth_tokens` (sha256 of an emailed token, purpose `reset`/`verify`, `expires_at`, `used_at`). What a user may do in a
  county comes from memberships (T1.3).
  - **Endpoints** `/auth/signup` (applicants; staff join by invite, T1.6), `login`, `logout`, `me`, `password/forgot`,
    `password/reset`, `password/change`, `verify`. Passwords: argon2id, 12-128 characters, refused when in the common list
    (`common_passwords.txt`, also with digits/symbols stripped from the end) or made of two characters. Errors never tell
    whether an email has an account: wrong email and wrong password are one 401 (an unknown email still costs one hash),
    forgot-password and signup always answer 202 (signup of an existing email emails that person `account_exists`).
    Both are also limited per hour in Redis (`mail_rate:*`): 5 per email and 20 per client address; over the limit they answer the
    same 202 and do nothing (no mail, no account), so the limit does not show either; Redis down: 503 whatever the email.
  - **Demo logins (T10.8; writable; off unless `DEMO_LOGIN=1`).** `GET /auth/demo` lists the buttons the sign-in page shows (and
    `county`, the portal the applicant opens); `POST /auth/demo {account}` logs in without a password. Only accounts named in
    `DEMO_ACCOUNTS` (`key:email`, in order; default applicant, reviewer, lead, admin), only `.invalid` addresses, never a platform root.
    The session token starts with `demo.` (it cannot be removed: the session is found by the whole token's hash) and `/auth/me` carries
    `demo`. The accounts are shared by every visitor, so `demo_guard` (`app/main.py`) refuses what would spoil them for the next one:
    every `/auth/*` change but login, logout and demo (name, password, second factor, invitations), `/members` and `/support/grants`.
    Everything else works as for a password login. A demo session uploads only the sample files (`app/demo_samples.py`,
    `DEMO_SAMPLES_DIR` with `manifest.json`): a multipart upload is hashed at once, a direct upload must have a sample's size to start
    and is hashed at completion; anything else is kept as a blocked file (`not_a_sample`). The samples' model answers are all in the
    cache, so with `GEMINI_OFFLINE=1` they are processed with no model call. **Sample shortcut** (`app/demo_replay.py`): when a
    version's stored files are exactly the (sample, slot) set of a snapshot (`replay.json.gz`, made with `python -m app.demo_replay
    save <project>` from a full extraction of the samples), `run_extraction` copies the results of steps 1-5 from it (new ids, every
    reference and id inside JSON remapped, files' outlines set) and runs only the checks: seconds instead of minutes (drawing 44
    large sheets for OCR, previews and cache keys was the cost, not the model). A run that asks for steps never takes it.
    `DEMO_PROCESSING_SECONDS` makes an all-sample run wait, to feel like a real one. The sign-in page with demo logins on is only the buttons. Test: `validation/test82_demo_login.py`; on a
    server: `scripts/demo_check.py`.
  - **Sessions.** Cookie `session` = 32 random bytes, `HttpOnly; SameSite=Lax; Path=/`, `Secure` unless
    `COOKIE_SECURE=0` (dev.env). Idle timeout 12 h, absolute 7 days; each login makes a new token; logout, password change
    and reset end the other sessions (reset: all). The `access` dependency (T1.3, `main.py`) answers 401 without a valid
    session on every route but `/health` and `/auth/*`. The scheduler deletes expired sessions and old tokens.
  - **Tokens and mail.** Reset tokens: 1 h, single use (one `UPDATE ... RETURNING`), a new request voids older ones; verify
    tokens 48 h. Mails go through the outbox (`password_reset`, `verify_email`, `account_exists` in `config/email/`); the
    link base is `APP_URL`. An outbox payload with `"secret": true` loses its `context` (the link) when sent.
  - **Login limit.** Redis counters of failed logins: 5 per email and 20 per client address per 15 minutes, then 429
    (also counts wrong current passwords at `password/change`); a success clears the email's counter; Redis down: 503.
  - **CSRF.** `main.py` `csrf_origin_check`: POST/PUT/PATCH/DELETE with an `Origin` not in `CORS_ORIGINS` is 403; with no
    `Origin` it is 403 only when a `session` cookie is sent. CORS allows credentials for the listed origins only.
  - Checks: `validation/test28_auth.py` (accounts), `validation/test29_authz.py` (roles, scopes, counties, every route).
  - **Frontend.** `lib/api.ts` sends every request with `credentials: "include"` and `X-Jurisdiction: <the active county>` (T3.1: from
    `/me/counties`, §11; there is no build-time county any more); a 401 goes to `/login?next=...` (`/<county>/login?next=...` on a county's pages). Pages
    `/login` (with "forgot password"), `/reset-password?token=`, `/verify-email?token=` (the emailed links, `APP_URL`); the top
    bar shows the user and a log out button. Page previews (`<img>`) name the county in `?jurisdiction=`.

## 7a. Configuration (built, T2.1, T2.2 and T2.3; `backend/app/permit_config.py`, `configcontent.py`, `jsonlogic.py`, `formschema.py`, `slots.py`, `config/`)
A county is set up **in the app**, not in files: the database is the source of truth (B3, D2, F8).
- **Permit types and versions** (§4 tables). A permit type has at most one **draft** (a partial unique index) and any number of **published**
  versions, numbered 1, 2, ... A draft already carries the number it will get. Publishing turns the draft into the next version and moves
  `permit_types.current_version_id`; publishing a draft whose hash equals the current version is refused (409 "No changes"). A trigger makes
  a published row immutable: content, hash, number, state and owners cannot change and it cannot be deleted (the owner only inside
  `app.purge_config = 'on'`, for test clean-up); `used_at` is set once, when an application first pins the version. Drafts can be updated
  and deleted. `content_sha256` is the sha256 of canonical JSON (sorted keys, no spaces).
- **Content** `{form: {schema, ui}, slots: [{key, label, kind (drawings|report|other), multiple, required_if, help?, if_missing? (blocked|warning, default blocked)}], settings}`, described by
  `config/schemas/permit_type.schema.json` and checked with `jsonschema` (errors come back as `{path, message}`, 422). Also checked: `form.schema` is a
  valid JSON Schema (draft 2020-12) with local `$ref`s only; slot keys are snake_case and unique; each `required_if` (`true`, `false` or a
  JSONLogic rule) is valid and every `var` in it is a field of `form.schema.properties`. JSONLogic is our own small evaluator
  (`==`, `!=`, `in`, `and`, `or`, `!`, `var`; no type conversion; depth limit): a county types these rules, so the language is kept to what a
  checklist needs. `settings` is open for later tickets.
- **Starter templates** `config/templates/<key>.yaml` (`commercial_building`, `house`), maintained by us and generic (no county data, no sample-project values). The
  commercial one (T2.4, built from three public sets of forms compared in `docs/research/commercial_permit_forms.md`) has 43 questions in six sections (project,
  building, work included, design professionals, people, submission) and ten slots: drawing set; geotechnical report with new foundations; structural calculations with
  structural work; statement of special inspections with special inspections; energy compliance with heated or cooled space; shoring plans with deep excavation; fire
  sprinkler/alarm plans with fire protection work; truss drawings with prefabricated trusses; response to corrections on a resubmittal; other. All are JSONLogic over the form; the
  YAML comments name the department forms that ask for each. It is also the **default** for applications that pin no version (below): the form columns of the old applications keep
  their names as questions, and every slot added in T2.4 reads only questions those columns do not have, so those applications see the slots they always had. `GET /config-templates`
  lists them; "new from template" copies one into a new draft. **Export** `GET /permit-types/{key}/versions/{n}/export` gives YAML (`key`, `name`, `version`,
  `content`); **import** `POST /permit-types/import` (YAML body, no anchors or aliases, 500 KB) makes a new permit type with a draft, or a new draft on the
  county's permit type with that key (409 when it already has a draft). No per-county YAML files.
- **Endpoints** (county: `config.read` for reads, `config.manage` for writes): `GET /config-templates`, `GET|POST /permit-types`, `POST /permit-types/import`,
  `GET|PATCH /permit-types/{key}`, `PUT|DELETE /permit-types/{key}/draft`, `POST /permit-types/{key}/publish`, `GET /permit-types/{key}/versions/{n}`,
  `GET /permit-types/{key}/versions/{n}/export`. The same routes exist for the platform root under `/platform/counties/{id}/...` (`need_root()`, second
  factor required): the root may manage **any** county's configuration at any time (founders' decision: configuration is not application data), but
  still opens no application without a support grant; under a grant it is `support` and only reads (`config.read`). Every root write goes to the
  platform audit log and to the county's activity (`actor_kind` `platform`).
- **Pinning.** `projects.permit_type_id` and `config_version_id` (nullable; existing projects keep null). `POST /projects` with `permit_type` equal to the key of one of
  the county's permit types pins that permit type's current published version (and marks it used); a free-text `permit_type` that names no permit type is stored as
  before and pins nothing; an inactive permit type or one with nothing published is 409. A pinned application keeps its version when later ones are published.
- **Slots and conditions (T2.3; D3, D4; `backend/app/slots.py`).** One function, `slots.slots_for(session, project)`, gives an application's slots: those of
  its pinned config version, else (every application made before configuration existed, e.g. Oaks and SGRCG) those of the starter template named by
  `config.DEFAULT_TEMPLATE` (`commercial_building`), read from `config/templates/`; no slot list is written in code. Each slot comes back with `required`
  (its `required_if`, evaluated by `jsonlogic.py`, the one evaluator, over the application's answers), `reason` ("Required because New foundations is Yes": the rule
  in plain words), `condition`, and `fields` (the answers the rule reads). **Answers** are `projects.answers` (JSONB, nullable; migration `c4d7a9e25b81`) when the
  application has them, else its form columns (`new_foundations`, `structural_work`, ...) as a dict; they pass through the version's form first
  (`formschema.resolve`), so an answer to a field the form hides (`show_if` false) counts as unanswered. `POST /projects` and `PATCH /projects/{id}` accept `answers`,
  checked with `formschema.validate` against the pinned form (422 with paths; refused when no permit type is pinned). `if_missing` says what an empty required slot
  does at intake: `blocked` (default) stops the submission, `warning` lets a person accept it. Consumers: `GET /projects/{id}/slots` (replaces `GET /slots`; action
  `slots.read`), the upload route (only that application's slot keys, 422 listing them; a slot with `multiple: false` refuses a second usable file with 409 until the
  first is removed), the intake report (`intake.project_checks(files, slots)`), the file and document checks (by slot `kind`, not by key) and the `completeness`
  agent through `ctx.slots()`. An application keeps its version's slots when newer versions are published (F8). `jsonlogic.py` is imported by `slots.py` and
  `formschema.py`; the engine reaches it only through `Context`, so it did not need to move.
- **Not yet:** the other settings parts (workflow template, comment templates; due days and numbering are built, §7b); the applicant form that stores `answers` when an application is
  created (step 3; the API accepts them now); finer document types than drawing set / report.

### Forms (T2.2; D2: JSON Schema + UI hints, one renderer, one rule set)
`content.form = {schema, ui}`. Our own small renderer over a narrow subset, not react-jsonschema-form (it has no maintained Carbon theme and
accepts far more than we want a county typing JSON to be able to build). `backend/app/formschema.py` is the rule set (checking a form,
hiding fields, checking answers); `frontend/lib/forms.ts` is its port, so the browser reacts as you type; `frontend/components/FormRenderer.tsx`
draws it. **The server decides**; the browser's copy only saves a round trip.
- **Schema subset** (anything else is refused when the content is saved, with its path and a message; the content validator, `configcontent.check`, calls
  `formschema.check`). The form is `{type: "object", properties, required?, title?, description?}`; property names are `[A-Za-z_][A-Za-z0-9_]*`. A property is:
  - `string`: `title description default enum format(date|email) minLength maxLength pattern`. With `enum`: a select or radio. `format: date`: a date box (`YYYY-MM-DD`).
    A string with no `maxLength` is limited to 10 000 characters. A `pattern` needs a `maxLength` of 1000 or less, is at most 200 characters, may escape only
    `d D w W s S . - / \ [ ] ( ) { } * + ? | ^ $`, and cannot use look-arounds, named groups, back-references or a repeated group (the same text must
    mean the same in Python and JavaScript, and a county's regex must not hang the server); it is matched as ASCII.
  - `number`, `integer`: `title description default minimum maximum`.
  - `boolean`: `title description default`. A checkbox, a toggle, or Yes/No radios (the radios tell "no" from "not answered").
  - `array` of choices: `items: {type: string, enum: [...]}`, `minItems maxItems`; checkboxes. Each option once.
  - `object` (a group, one level): `title description properties required`; its properties are the types above, not another group.
  - Not supported, so refused: `$ref`, `$defs`, `oneOf anyOf allOf not if/then/else`, `additionalProperties`, `patternProperties`, `const`, `exclusive*`,
    `uniqueItems`, a list of types (`["string","null"]`), arrays of anything but choices, `enum` on numbers, formats other than date and email, and any keyword
    not listed above (the message names the keywords the field accepts).
- **`ui`** `{order, sections, fields}` (unknown keys refused). `sections: [{title, description?, fields: [names]}]` (a field in at most one section; fields in
  none follow in an untitled section); `order` lists field names (the order of fields outside sections); `fields` maps a field name, or `group.field`, to
  `{widget, help, placeholder, show_if, labels}`. `widget` must fit the field: text `text|textarea`; options `select|radio`; date `date`; number `text`;
  yes/no `checkbox|toggle|radio`; choices `checkbox`. `labels` maps an option to its display text. `help` and `placeholder` are plain text.
- **`show_if`** is JSONLogic (`app/jsonlogic.py`) over the answers. It may read only fields that come **earlier** in the form (display order: sections,
  then the rest), so a follow-up comes after its question and conditions cannot loop; it cannot read a group. A group's fields are conditioned on top-level
  fields before the group. A hidden field is dropped from the answers and is never required; a hidden group hides its fields; what depends on a hidden
  field is hidden too (the condition sees the field as unanswered).
- **Answers** `{field: answer, group: {field: answer}}`. `null`, `""` and `[]` mean "not answered". `validate(form, answers)` returns `[{path, message}]` (empty:
  good): unknown fields, then for each field that is on screen, in display order: required (`This field is required.`), else the first failing rule, checked with
  `jsonschema` (type, options, format, length, pattern, minimum, maximum, choices); an option error has the path `field/index`. Messages are plain sentences
  and identical in the browser. Paths are `field` or `group/field`.
- **Endpoints** (`config.read`, county and platform root): `POST /permit-types/{key}/validate-answers` and `POST /permit-types/{key}/versions/{n}/validate-answers`,
  body `{answers, form?}`, answer `{ok, errors: [{path, message}], source: {state, number} | null}`. Without `form` it uses version `n`, else the draft, else the
  current version; with `form` (the Form tab's unsaved edit) it checks that form first (422 with the problems and paths) and uses it, `source` is null.
  Writes nothing. A stored form outside the subset (saved before T2.2) is 422 "outside what forms support" until it is fixed.
- **Parity.** `validation/forms_parity.json` holds cases `(form, answers) -> shown fields, errors` and JSONLogic rules `(rule, answers) -> result`; both
  `validation/test35_forms.py` (Python) and `validation/test35_forms_ts.cjs` (runs `frontend/lib/forms.ts` as it is) must pass it. Change a rule in one place and the
  other fails.
- **Renderer** `FormRenderer` `{form, answers, onChange, errors, focusSummary}`: sections with headings, labels tied to inputs, help text and errors tied with
  `aria-describedby`, `aria-invalid`, optional fields marked "(optional)", an error summary at the top that takes focus and links to each field, native
  keyboard behaviour, one column from phone width up. It validates nothing itself. The permit type page's **Form tab** is the JSON editor beside a live preview
  (answers stay in the browser); "Check answers" sends the answers and the edited form to the server and shows the browser's and the server's errors, and
  says so when they disagree.
- Templates (`commercial_building`, `house`) have sections, help text, option labels and follow-up questions (foundation type when there are new
  foundations; the commercial one also: change of use for alterations, excavation depth, special inspection company, fire protection systems, grease interceptor, and the note
  shown for a resubmittal). Generic fields only. In a YAML flow mapping (`{help: ...}`) quote a help text that contains a comma.
- **Frontend.** Top bar link "Permit types" (needs `config.read`): `/settings/permit-types` (list, New from template, Import YAML) and
  `/settings/permit-types/[key]` with tabs Slots (table editor: add, remove, reorder, label, kind, several files, condition as "field equals value" or raw
  JSONLogic), Form and Settings (JSON editors that show parse errors and the server's path-and-message errors), Versions (list, YAML export, line diff between two
  versions or the working copy) and the buttons Save draft, Discard draft, Publish. Read only for `config.read`.
- Checks: `validation/test34_config.py` (with test26, test29, test30, test32 updated); `validation/test35_forms.py` and `validation/test35_forms_ts.cjs` (forms, T2.2).

## 7b. County settings (built, T2.7; `backend/app/county_settings.py`, `settingscontent.py`, `config/schemas/jurisdiction_settings.schema.json`)
What a county sets about itself (B3: core set + email templates, due days, numbering format; H4, H7, D8, I9), edited **in the app**, every change logged.
- **Storage.** `jurisdiction_settings` (§4): every save is a new immutable row, the current settings are the highest `number`. (`jurisdictions.settings` cannot be
  used: the app role cannot write `jurisdictions`.) `PUT /settings` takes `{content, base_version}`: 422 with every problem and its path, 409 when nothing changed or
  `base_version` is not current any more; one save at a time per county (advisory lock), so numbers have no gaps. A county with no row has empty settings and the platform
  defaults apply. Saving is publishing: there is no draft step (the history is the safety net). `GET /settings/history`, `GET /settings/versions/{n}`.
- **Content** (all parts optional): `branding` {display_name, primary_color (white text on it must reach 4.5:1), contact_email, contact_phone, address, logo}; `codes`
  [{code, edition, effective_from, effective_to?, amendments_note (our own short words), amendments_url?}]; `numbering` {format, types: {key: {prefix?, format?}}};
  `due_days` {default, types: {key: {first_review, resubmittal}}, holidays: [{date, name?}]} with each round {days, calendar: business|calendar}; `emails`
  {template: {subject?, intro?}}. Checked by the JSON Schema and by `settingscontent.check` (real dates, no two editions of one code in force at once, a known code with an
  unknown edition is an error, a known edition we hold no entries for is a warning, an unknown code is a warning, number formats, contrast, email placeholders).
- **Adopted codes.** `settingscontent.adopted_on(content, date)` is a pure function: the edition of each code in force on the date (both ends included; no end: still in force).
  `GET /settings/adopted?date=` serves it. `ctx.application["adopted_codes"]` is the result for the day the application was created, and `ctx.code(code, section=...)` without an
  edition uses it (`AGENTS.md` §2). Storing the edition on the application with a staff override and reason is T8.1 (H7).
- **Record numbers.** Format tokens `{type}` (the permit type's prefix; default: first three letters of its key), `{yyyy}`, `{yy}`, `{mm}` and exactly one `{seq}` / `{seq:N}`;
  default format `{type}-{yy}-{seq:4}` (D8). `county_settings.next_record_number(session, county, permit_type)` is called by `POST /projects` when a permit type is pinned. The counter is
  a row in `record_counters` per stem (the number with its sequence left out: `BLD-2026-#`), raised by one `INSERT ... ON CONFLICT DO UPDATE` in the create's own transaction: the row
  lock makes parallel creates take turns, a rolled-back create gives its number back (no gaps), and a new year (when the format has one) or another prefix or format is another stem,
  so the sequence restarts and two permit types printing the same stem share one counter (no repeated number). `projects.record_number` is unique per county as a second guard.
  The year is UTC today. `GET /settings/numbering/preview?permit_type=&format=&prefix=` shows the next number (also for an unsaved format) without using it.
- **Due days.** `settingscontent.due_date(start, days, calendar, holidays)` ("business": Mon-Fri except the holidays; the start day is not counted), `due_days_for`, `due_date_for(content,
  permit_type_key, round, start)`: for the review steps to come (nothing reads them yet; no default is invented: a county with none gets `None`).
- **Branding.** The logo (PNG or JPEG, 500 KB, 16-4000 px, no SVG; decoded to check it) is uploaded with `POST /settings/logo` (a new settings version), stored at
  `logos/<county id>/<sha256>` and served by `GET /settings/logo` to every role of the county (`access.read`; an `<img>` passes `?jurisdiction=`). A save can keep or remove the logo, never point
  it elsewhere. `GET /me/access` carries `branding` for the top bar.
- **Email wording.** `mailer.OVERRIDABLE` lists the templates a county may reword (`invite`, `grant_created`, `grant_expiring`: mails sent in a county's name; password and
  verification mails are the platform's) and the `{placeholders}` each offers. `outbox.add` copies the county's override into the mail when it is queued (a queued mail keeps its
  wording); `mailer.render` fills only the offered placeholders and passes the result to the template as a value (`{{ intro }}`, escaped in HTML), so nothing a county writes is ever
  evaluated as a template; a subject or intro is one line without control characters.
- **Who.** `settings.read` (admin, lead, reviewer, support) and `settings.manage` (admin). The platform root may read and write any county's settings at any time through the same
  routes under `/platform/counties/{id}/settings` (second factor required); its writes go to the platform audit log and to the county's activity (`settings.saved`, `actor_kind`
  `platform`). Every save writes `settings.saved` {version, changed, sha}.
- **Demo county.** Set up through the app (T2.7 check): display name, a colour and a generic logo, CBC 2019 (2020-01-01 to 2022-12-31) and CBC 2022 (from 2023-01-01), numbering
  `BLD-{yyyy}-{seq:5}`, due days 10 / 5 business days with two holidays, an `invite` wording, and the permit type `commercial_building` published from its template. These are generic demo values (the
  public California adoption dates), not read from any sample project.
- Checks: `validation/test39_settings.py`.

## 8. Workflow runner
- **Templates** are our own JSON graph: steps with an agent id and config, or a human step with a queue, plus edges.
  The React Flow builder in the permit type editor (T11.1) edits the same format. Template choices resolve from the
  starter plus agent/queue overrides. A topology edit saves the full graph in the permit configuration's JSONB
  `settings.workflow.graph`, with its commercial starter key in `settings.workflow.template`. The starter identifies the required
  human steps and their dependencies. The server checks the graph when saving and publishing. The canvas derives layout from
  dependencies in the browser. A new run takes its graph from the pinned configuration unless an explicit starter was requested.
- **Check conditions (T11.2):** a root `condition` node holds a JSONLogic rule over the pinned permit form and points to automatic checks. One condition can control multiple checks, and each check can have one condition. At run start, TRACE-C records whether the rule matched. A false result skips its checks once their other predecessors finish. If an answer is missing or hidden, the checks still run. The extraction agent pass uses the same evaluator for condition-controlled checks. Skipping does not remove earlier findings or change human review dependencies.
- **Custom AI checks (T11.3):** county admins can add review-only `custom` nodes (`custom_<uuid>`, `title`, `instruction`, approved `reads` over `sheets`, `facts`, and `references`) to a permit workflow and optionally gate them from a root `condition` node (ignored by the extraction `step_agents` pass). At workflow step execution, `custom_checks.collect()` reads revision- and tenant-scoped rows via `Context` (honoring reviewer corrections and sheet number/box fallbacks) with a balanced quota up to `MAX_ROWS = 60`; after checking `GEMINI_VISION=1` and county budget limits (`budget.check_before_run`), `custom_checks.evaluate()` makes one bounded structured model call and validates returned evidence indices before writing findings (`discipline="building"`). Findings and supervisor reports resolve human-readable titles from `StepRun.title` via `FindingOut.agent_label` and `findings.agent_labels`.
- **Notify blocks (T11.4):** `notify` nodes (`notify_<uuid>`, `title`, `target` in `applicant` / `leads` / `queue`, `queue`, `subject`, `message`) send a templated email when all their predecessors are done or skipped. `workflow.advance()` resolves them inline in a loop (so followers advance in the same pass): `workflow_notify.send()` resolves recipients (the queue's members, else the leads and admins for an open queue; active `county_admin` and `review_lead` staff; the owner account or the typed applicant email), fills the offered `{placeholders}` without template execution, queues one `workflow_notify` outbox row per address in the caller's transaction, and the step is `done` with `{target, queue?, queued, reason?}`. An activity row `workflow.notify_sent` is written. A notification never blocks review; "Run again" sends again. A root `condition` may gate a notification; the extraction `step_agents` pass ignores them.
- **Test runs (T11.5, F12):** `workflow_test.py` runs the builder's working copy (validated by `workflow_editor.problems` through the preview path) on any county application whose newest version is frozen, without touching that application. It walks the graph in dependency order with the real code: `workflow_conditions.outcomes`, registered agents through `jobs.collect_findings` (dedupe and evidence rule, no storing), custom checks through `custom_checks.collect`/`evaluate` (one budget-guarded model request, logged as step `workflow_test`), and `workflow_notify.emails` (recipients and filled subject, nothing queued). Human steps are `would_wait` and count as passed; a failed step's followers are `blocked`; findings are compared with the live ones by fingerprint. Results live in `workflow_tests` (last 10 per permit type, one running per permit type, 15-minute timeout), run as an RQ job on the workflow queue, and are recorded once as `workflow.tested` on the permit type. Routes: `/permit-types/{key}/workflow-tests` (`samples`, `estimate`, start, list, read), county admins only (`config.manage`); not offered to the platform root.
- **Starting a run (built, T5.1):** a `workflow_run` is created when staff accept a submission into review (extraction has finished by then), or by "run again" (the running run is cancelled). It keeps a snapshot of the template graph. One running run per version.
- **Machine steps** (built) are enqueued to RQ (queue `workflow`) and are safe to retry: the job runs only if its step is `queued`, and an agent replaces its own findings for the version in one transaction. They write findings (stamped with `step_run_id`) and a `step_run` result. Three attempts, then `failed`; `workflow.recover_stale` (scheduler) re-queues a step whose worker died or whose job was lost.
- **Human steps** create `tasks` in a discipline queue. Completing the task advances the run.
- **The scheduler** handles timeouts, due dates and stuck steps. Built (T1.5): the `scheduler` service runs a loop every
  30 s over a task list (`TASKS` in `backend/app/scheduler.py`); today the only task enqueues `send_outbox`. New periodic
  work is one more function in that list.
- **Side effects** (emails, SSE events) go through the `outbox` (built, T1.5). `outbox.add(session, kind, payload)` only
  adds a row to the caller's transaction, so a rolled-back change sends nothing. After a commit that added rows the
  session enqueues `send_outbox` (queue `outbox`, first in the worker's list; skipped if one is already waiting); the
  scheduler enqueues it too, so rows are never stuck. The job claims due rows with `FOR UPDATE SKIP LOCKED`
  (`pending` -> `sending`), sends, and marks `sent`. A failed send goes back to `pending` with backoff of 1, 5, 30 min,
  2, 6, 12, 24 h and is `failed` after 8 attempts. A row in `sending` for over 10 min (worker died) is recovered to
  `pending`. The row id is the idempotency key: the log mailer writes `cache/mail/<id>.eml` (one file per id, so a resend
  after a crash is not a second mail); a provider's mailer passes it as its idempotency header. `MAILER=log` is the only
  mailer until the founders pick a provider. Templates: `config/email/<name>.txt` (first line `Subject: ...`) and
  `<name>.html`, Jinja2, a missing variable is an error. Payload of an email row:
  `{"to": ..., "template": ..., "context": {...}}`.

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
| `config` | permit types, config versions, templates (built, T2.1: `permit_config.py`, `configcontent.py`, `jsonlogic.py`) |
| `settings` | county settings: adopted codes, record numbers, due days, branding, email wording (built, T2.7: `county_settings.py`, `settingscontent.py`) |
| `applications` | applications, contacts, versions, files, states |
| `extraction` | runs and read APIs for extraction data |
| `workflows` | runs, steps, tasks |
| `review` | findings, comments, decisions, rounds, approvals, PDFs |
| `platform` | usage, support grants, root admin (built, T1.4: `platform_root.py`, `support.py`, `audit.py`) |
| `portal` | public county data (`/public/counties/...`, no login) and `/me/counties` (built, T3.1: `portal.py`) |
| `shared` | activity, outbox, storage, db |

## 11. Frontend
- **The county comes from the address or from the user's roles, never from the build** (T3.1; K2: one Next.js app, B2: a path per county).
  Route groups under `frontend/app/` (all URLs are as before except the county pages):
  - `[county]/…` (public portal, applicants): `/<county>` landing page (no login), `/<county>/login` (log in, create account, forgot
    password), `/<county>/apply/<permit type>` (where Start leads; checks the session and sends a visitor to `/<county>/login?next=…`; then
    starts a draft or offers to continue one), `/<county>/applications/<id>/edit` (the wizard: a step per form section, then a review;
    autosaved, T3.3). The county page lists the user's applications there. Later: the application page.
  - `(staff)/…` (the review workspace, URLs unchanged): `/` (projects), `/projects/…`, `/members`, `/settings/permit-types`,
    `/settings/county`, `/platform`, `/mfa`. The county is the user's active county: `GET /me/counties` lists the counties where the user has a
    role (a root: every county, with whether a support grant is active); one is the active one (remembered in this browser), a switcher shows in
    the top bar when there is more than one, and its short name is sent as `X-Jurisdiction`. Switching reloads the page. A platform root's
    configuration and settings calls (`/settings/permit-types`, `/settings/county`) go to `/platform/counties/<id>/…` (config is allowed at any
    time); its applications open only under a support grant, otherwise the page says so.
  - `(auth)/…`: `/login` (staff; after it, the workspace), `/reset-password`, `/verify-email`, `/accept-invite`. Mails sent from a county page
    carry `&county=<short name>` so these pages lead back to `/<county>/login`.
  - A county's short name is the first path segment, so the top-level names of the site are reserved (`portal.RESERVED_SLUGS`; refused when a
    county is created).
- **Public portal data** (`backend/app/portal.py`, test40): `GET /public/counties/{slug}` (name, branding, contact), `/permit-types`,
  `/permit-types/{key}` (name, description from the published version's `settings.description`, form section titles, slots as "What you'll need":
  label, help, required / conditional with the reason in words / optional), `/logo`. No login, read only, only active permit types with a
  published version, nothing about applications or people; an unknown county and one with nothing open answer the same 404 (the page shows one
  friendly "not found"). Limited per address (`PUBLIC_RATE_PER_MINUTE`, default 120, 429 over it).
- **Applicants** have no membership: signing up (`/auth/signup`) grants no county role; a user is an `applicant` in a county only when it owns an
  application there. One account can be staff in one county and applicant in another; the portal bar then links to the staff workspace.
- **Design:** Carbon (K3) on both sides; the portal uses the same tokens and components as the workspace (hairlines, square corners, IBM Blue for
  actions); a county's colour is only the 3 px line under the top bar. Applicant pages work from 390 px (A8); staff pages are tuned for 1280 px+.
- **Auth:** checked on the server (API); pages ask `/auth/me` and the API's 401/403 send the browser to the right login.
- **County settings page (T2.7):** `app/(staff)/settings/county/page.tsx`, tabs Codes, Numbering, Due days, Branding, Emails, History (read only for `settings.read`); the top bar shows the county's display name, logo and colour (`/me/access` `branding`); an application's record number shows in the project list and the project sidebar.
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
