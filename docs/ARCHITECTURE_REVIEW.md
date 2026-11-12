# Architecture and plan review (2026-11-12)

> Status: done. Its outcomes were accepted on 2026-11-12 and are built into `ARCHITECTURE.md`, `AGENTS.md` and `TICKETS.md`.

Scope: the plan (`DECISIONS.md` Part 5, phase 1) checked against the code as it is today:
- `backend/app`: 9 tables plus jobs, 23 endpoints, RQ steps;
- `pipeline/`: about 25 modules;
- `frontend/`: Next.js with Carbon.

Verdict: **the layered design and the stack are right; keep them.** Five things in the current core must change
before phase 1 features are built on it. Several smaller ones should be set as rules from the first ticket.

---

## 1. What is right and should stay
| Area | Why it holds |
|---|---|
| Four layers (input → extraction → assistant → review) | Clean boundaries. Extraction is shared and stable; counties configure only the assistant layer. |
| Agents work on stored data with evidence | Repeatable, cheap, auditable; it is our differentiator. |
| FastAPI + Postgres + RQ + Redis + S3 storage in one app (modular monolith) | Right size for a small team. Python is the best fit for PDF and AI work. No microservices needed. |
| Gemini behind one adapter, with a cache keyed on prompt + data | Cost control and reproducibility already exist. |
| Next.js + Carbon | Fine for both the portal and staff. Accessibility comes mostly free. |
| Templates instead of the builder in phase 1 | Removes the biggest risk from phase 1. |
| Score runs on answer keys | Keep it as the release gate. |

---

## 2. Must change before building phase 1 features

### 2.1 🔴 Extraction rewrites the whole project in place
- **Today:** each step deletes and re-inserts rows for the whole project (`jobs.py:64,122,150,290,331`:
  `delete(...).where(project_id == ...)`).
- **Phase 1 needs:**
  - versions and rounds (P4);
  - comments that carry over;
  - reviewer corrections that survive re-runs (E6);
  - an audit trail;
  - "what changed between versions".
- **Why that breaks:** in-place rewrites destroy all of these. Row ids change on every run, so nothing can point at
  them.
- **Change:**
  - extraction output belongs to a **submission version** (`version_id` on pages, sheets, regions, links, facts and the
    rest);
  - a new version gets new rows;
  - old versions are never changed;
  - unchanged files are reused through a content hash (2.5), so a resubmittal costs only the changed files.

### 2.2 🔴 Findings are computed in the browser
- **Today:** findings are built in `frontend/lib/findings.ts`, `refs.ts` and `seals.ts` (grouping, statuses, seal
  states, sentences). Reviewer ticks live in localStorage.
- **Why that breaks:** findings must be **stored records** for everything that consumes them:
  - comments (I1);
  - the corrections PDF (I5);
  - decisions (I10);
  - metrics (J5);
  - accuracy scoring (G5);
  - carry-over (P4).
- **Change:**
  - check agents run in the worker and write `findings` rows in the P2 format;
  - the frontend only displays them;
  - the grouping and wording rules in `findings.ts`, `refs.ts` and `seals.ts` move to Python agents.
- **Note:** the earlier frontend crash on new reference statuses happened because the status list lived in two
  places. This change removes that class of bug.

### 2.3 🔴 Stable finding identity (fingerprint)
- **The problem:** carry-over, merging (F14) and "is the issue gone in v2?" (I7) all need the *same* issue to have the
  same identity across runs and versions.
- **Change:** `fingerprint = hash(kind + meaningful keys)`. Example for a reference: source sheet number + target
  sheet + detail.
  - Never use database ids, page indexes or boxes, which all change between versions.
  - Each agent defines its own fingerprint keys in code, with a test.

### 2.4 🔴 Reviewer corrections as a separate layer
- **E6** lets reviewers fix misreads.
- **Change:**
  - a `corrections` table: target record, field, old value, new value, who, when;
  - agents read an **effective view** (extraction + corrections);
  - extraction output stays untouched, so re-runs and scoring stay honest.
- Corrections then also double as test data.

### 2.5 🔴 Files identified by content hash
- **Change:** store `sha256` on every file.
  - The storage key, the extraction reuse (2.1) and the cache are keyed on it.
  - A resubmittal that re-uploads an unchanged 100 MB set costs nothing.
  - We can also show "these files changed" exactly.

---

## 3. Rules to set from the first ticket (cheap now, costly later)

### 3.1 Multi-tenancy
- **Today:** `Project.jurisdiction` is a free-text string.
- **Change:**
  - a `jurisdictions` table, with `jurisdiction_id` (foreign key) on **every** table, including child tables;
  - Postgres **row-level security** with the jurisdiction set per request (`SET app.jurisdiction`), as a second guard
    behind the query filters;
  - one automated test per endpoint: a user from county A gets 404 on county B's data.
- **Why on every table:** row-level security that has to join to a parent table is slow and easy to get wrong.

### 3.2 Authorization in one place
- One `can(user, action, resource)` function with a table of roles × actions. Endpoints call it; nothing checks roles
  inline.
- Outside reviewers (A11) and the platform root (P6) are the risky paths: test them first.
- **Passwords:** argon2; rate-limit login; reset tokens stored hashed and expiring in 1 hour.

### 3.3 Workflow runner design
- **Workflow state lives in Postgres:** `workflow_run`, `step_run`, `task` (human work items with queue, assignee, due
  date).
- **RQ only runs short machine steps.** A human step is a `task` row; finishing it advances the run.
- **Steps are idempotent:** safe to retry after a crash.
- **A scheduler** (rq-scheduler or a cron job) handles timeouts and due dates.
- **An outbox table** for emails, server-sent events and later webhooks: written in the same database transaction,
  sent by the worker, so nothing is lost or sent twice.
- **Templates are stored as our own JSON graph.** The phase 2 builder (React Flow) edits the same format; the runner
  never depends on the editor.

### 3.4 One way to write an agent
- **The shape:** each agent is a Python class. It has an id, a version, a config schema (what a template can switch),
  `run(ctx) -> findings`, and a fingerprint.
- **`ctx` is a read-only data API** over the effective view (2.4): sheets, refs, facts, seals, code sections, the
  application.
- **Phase 2's LLM agents reuse the same `ctx`** as their tools, so P7 ("tools only") holds by construction.
- **A registry** lists the agents; templates refer to them by id and version.

### 3.5 Configuration as versioned data
- **What is config:** permit types, forms (JSON Schema), document slots, conditions, templates, adopted codes, comment
  templates.
- **How it's stored:** rows of versioned JSON, seeded from YAML files in the repo for each demo county.
- **An application pins** the form and workflow versions it was submitted under (F8).
- **Document conditions** use **JSONLogic** (a small, safe rule format), never Python `eval`.

### 3.6 Code library
- A `code_sections` table: code (IBC, IRC, ASCE 7, CBC), edition, section, title, our summary, and key values where a
  rule needs them.
- Jurisdictions refer to editions.
- No scraped text (P11).

### 3.7 AI usage accounting
- The Gemini adapter writes one `llm_calls` row per call: jurisdiction, application, version, agent or step, model,
  tokens, cost, cache hit.
- This feeds the usage tabs (G3) and lets safety limits be added later without rework.
- **Concurrency:** use a Redis-based rate limiter shared by all workers, so parallel workers stay under Gemini's
  limits. That is needed to meet E8 (1 hour for 100 sheets).

### 3.8 Frontend
- **Route groups:** `(portal)/[county]/…` and `(staff)/[county]/staff/…`, with server-side auth checks in middleware.
- **Generate the TypeScript API types from FastAPI's OpenAPI** (`openapi-typescript`) instead of writing them by hand
  in `lib/api.ts`. This stops the backend and frontend drifting apart.
- **The viewer and findings components move** from `projects/[id]` into the staff review workspace. Most can be reused.

### 3.9 PDF output
- Use **PyMuPDF**, which we already depend on, for both:
  - the corrections report (generated pages with evidence crops);
  - the approval stamp copy.
- No new PDF library needed.

### 3.10 Tests and CI
- The Gemini cache doubles as **test fixtures**, so tests and score runs need no API key and cost nothing.
- **CI runs:**
  - unit tests;
  - county isolation tests;
  - the Oaks score run (refs 45/45, facts 76/76 must not drop);
  - the type check.

---

## 4. Smaller issues
1. **Possible dead pipeline code.** `jobs.py` imports 9 pipeline modules. `facts.py`, `footings.py`, `phrases.py`,
   `checks.py`, `seals.py`, `references.py` and `title_block.py` may be from the old rule-based design. Check what is
   still reached and delete the rest before agents are written, so no one builds on dead rules.
2. **A project is a single version today.** `Project` holds `cycle` and `submission_type`. These move to `application`
   (states, P3) and `version`/`round` (P4).
3. **The job model.** `Job` is per project and per kind. Keep it for extraction runs, but link it to `version_id`.
   Workflow progress belongs to `workflow_run` (3.3).
4. **Long jobs.** `job_timeout = 6h` hides stuck runs. Use step-level timeouts and the retry rules from E7.
5. **Backups (L4) are still undecided.** Phase 1 holds real-looking data and accounts. Add nightly `pg_dump` plus a
   storage copy now. It is one compose service.

---

## 5. The plan: suggested phase 1 order
The current order (O2) starts with accounts. Start with the core refactor instead, because every later ticket builds
on versions and stored findings:

| Step | Work | Done when |
|---|---|---|
| 0 | Core refactor: versions (2.1), file hashes (2.5), stored findings with fingerprints (2.2, 2.3), the agent interface (3.4), today's checks moved into agents, dead code removed, CI with the Oaks score | Oaks scores unchanged; findings come from the API; the frontend shows them |
| 1 | Tenancy and accounts: jurisdictions, users, memberships, roles, row-level security, sessions, the platform root | Isolation tests pass |
| 2 | Config: permit types (commercial + house), forms, document slots and conditions, seeded from YAML | A demo county is set up by config only |
| 3 | Applicant portal: wizard, drafts, contacts, upload to storage, submit, record numbers, states (P3) | A submission reaches "processing" |
| 4 | Intake: completeness check, accept or return, emails (outbox) | The return/accept loop works |
| 5 | Runner and templates: workflow_run, tasks, queues, 3 templates | Oaks runs through a template to reviewer tasks |
| 6 | Review workspace: findings → comments, notes, decisions, corrections layer (2.4), rounds | One full round on Oaks |
| 7 | Corrections PDF, resubmittal (v2, carry-over, "issue gone?"), approval with a stamped copy | Two-round test passes |
| 8 | Code library and code checks (IBC 16–18, ASCE 7, IRC 3–5) | Code findings with sections on Oaks |
| 9 | Houses: fact topics, house sets with answer keys (start collecting at step 0), house template | House set scored |
| 10 | Activity tab, usage tab, backups, hardening | Phase 1 demo path end to end |

**Start collecting house sets at step 0.** Finding them and writing their answer keys is the slowest part, and step 9
depends on it.

---

## 6. Summary
- **Keep:** the layers, the stack, the evidence model, Gemini behind an adapter, templates before the builder.
- **Change first (step 0):**
  - versioned, append-only extraction;
  - findings computed and stored in the backend;
  - fingerprints;
  - the corrections layer;
  - content-hashed files.
- **Rules from day one:**
  - `jurisdiction_id` everywhere, plus row-level security;
  - one authorization function;
  - workflow state in Postgres with an outbox;
  - one agent interface over a read-only context;
  - versioned JSON config;
  - LLM call accounting;
  - API types generated from OpenAPI.
- **Plan:** do the core refactor before accounts; start collecting house data immediately; add backups now.
