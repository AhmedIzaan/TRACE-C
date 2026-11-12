# Tickets

Created 2026-11-12. Background:
- `DECISIONS.md` (Part 5 for phase 1);
- `ARCHITECTURE.md`;
- `AGENTS.md`;
- `ARCHITECTURE_REVIEW.md`.

---

## How we work a ticket

The decisions and designs so far are **starting points, not rules**. A ticket is built in six stages:

1. **Explore.** Read the ticket's starting decisions and the code involved. Look at real data (Oaks, SGRCG, house
   sets). Answer the ticket's "Explore first" questions, and any new ones that come up.
2. **Options.** Write 2–3 ways to do it, with trade-offs: effort, risk, what it locks in, cost (including AI calls).
3. **Decide.** Pick one with the founders. If it differs from a decision in `DECISIONS.md` or from
   `ARCHITECTURE.md`/`AGENTS.md`, say so and why.
4. **Plan.** Steps, files touched, data changes (migrations), tests, and how we'll check it on real data.
5. **Build.** Implement, test, run the Oaks score run (must not drop), check it on screen where there is UI.
6. **Record.** Add a short "Outcome" under the ticket: what was decided and why, and anything left for later. Then
   update `DECISIONS.md` (log), `ARCHITECTURE.md` or `AGENTS.md` if they changed, and set the status.

Who does each stage (founders, the Opus lead, the Sonnet explorer and builder): `AGENT_WORKFLOW.md`.

Small tickets can go through stages 1–4 in a few lines. Large ones get a short design note in the ticket.

**Status values:** `todo` → `exploring` → `decided` → `building` → `done` (or `blocked` / `dropped`, with a reason).

**Ticket format:**
```
### T<step>.<n> Title
- Status: todo
- Goal: what is true when it's done
- Starting decisions: IDs from DECISIONS.md (defaults, open to change)
- Explore first: questions to answer before deciding
- Done when: checks that prove it
- Depends on: other tickets
```

**Phase 1 order:** step 0 → 10 (from `ARCHITECTURE_REVIEW.md` §5). Tickets within a step can run in parallel unless
they have a "Depends on" line.

---

# Phase 1

## Step 0. Core refactor
Done when: Oaks scores are unchanged (refs 45/45, facts 76/76); findings come from the API; the frontend shows them.

### T0.1 Remove dead pipeline code
- Status: todo
- Goal: only code that is used remains in `pipeline/`.
- Starting decisions: ARCHITECTURE_REVIEW §4.1; `archive/AUDIT_STEP0.md` already marks `checks.py`, `facts.py`, `footings.py` and `reports.py` as prototypes.
- Explore first:
  - Which modules are reachable from `jobs.py` and the scripts (`facts.py`, `footings.py`, `phrases.py`, `checks.py`,
    `seals.py`, `references.py`, `title_block.py`…)?
  - Do any scripts or validators still need them?
- Done when: unused modules are deleted; the Oaks score run passes.

### T0.2 Test harness and CI
- Status: todo
- Goal: tests and the score run work without API keys, on every change.
- Starting decisions: O4, O6, G5; ARCHITECTURE_REVIEW §3.10.
- Explore first:
  - Can the Gemini cache serve as fixtures for all steps?
  - Where does CI run (GitHub Actions)?
  - How long does the Oaks run take?
- Done when: CI runs unit tests, the type check and the Oaks score run, and fails on a score drop.

### T0.3 Files by content hash
- Status: todo
- Goal: every file has a `sha256`; storage and reuse are keyed on it.
- Starting decisions: ARCHITECTURE_REVIEW §2.5.
- Explore first: What is the migration path for existing files and cache keys?
- Done when: re-uploading the same file creates no new storage object.
- Depends on: T0.2

### T0.4 Versions and append-only extraction
- Status: todo
- Goal: extraction output belongs to a version; old versions are never changed; unchanged files reuse their
  extraction.
- Starting decisions: P4; ARCHITECTURE §4, §6; ARCHITECTURE_REVIEW §2.1.
- Explore first:
  - Steps that work across files (documents, sheets, reports, facts): what can be reused per file, and what must
    re-run per version?
  - Copy rows to the new version, or reference them?
  - How large is the data per version?
- Done when:
  - v2 of Oaks with one changed file re-extracts only that file (0 Gemini calls for the rest);
  - v1 rows are unchanged;
  - scores are unchanged.
- Depends on: T0.3

### T0.5 Agent interface, context, findings table, fingerprints
- Status: todo
- Goal: agents run in the worker and store findings in the P2 format.
- Starting decisions: P2, P7, F11, F14; AGENTS.md §2–4.
- Explore first:
  - Does today's data fit the `Context` methods?
  - What are the fingerprint keys for each existing finding type?
  - How is grouping (`group_key`) shown?
- Done when:
  - the registry, `Context` and `findings` table exist;
  - a test agent writes findings;
  - the fingerprint stability test passes.
- Depends on: T0.4

### T0.6 Move the references checks into an agent
- Status: todo
- Goal: `references` agent; the logic from `refs.ts` and `findings.ts` moves to Python.
- Starting decisions: AGENTS.md §5.
- Explore first:
  - Which statuses are computed in `grounding.py` and which in the frontend?
  - Should the cause-grouping stay?
- Done when: the same findings as today's Findings page on Oaks, now from the API.
- Depends on: T0.5

### T0.7 Move the seal checks into an agent, and add digital signatures
- Status: todo
- Goal: `seals` agent covering missing, expired-when-signed, lapsed and differing readings, plus PDF signature info.
- Starting decisions: P9, D12.
- Explore first:
  - Do Oaks/SGRCG/Tide PDFs carry digital signatures?
  - pyHanko or PyMuPDF?
  - How do we show signer and validity?
- Done when: Oaks seal findings match today's; signatures are read where present.
- Depends on: T0.5

### T0.8 Move report citations and drawings-vs-reports into agents
- Status: todo
- Goal: `report_citations` and `drawings_vs_reports` agents.
- Starting decisions: AGENTS.md §5.
- Explore first:
  - What stays in the reports/facts steps (data), and what becomes agent logic (judgement)?
- Done when: Oaks compare and citation findings match today's.
- Depends on: T0.5

### T0.9 Completeness and sheet-index agents
- Status: todo
- Goal: `completeness` and `sheet_index` agents (from `intake.py` and the sheets step).
- Starting decisions: D3, D9, AGENTS.md §5.
- Explore first: Which of today's intake warnings are real findings and which are noise?
- Done when: findings are stored and shown for Oaks and SGRCG.
- Depends on: T0.5

### T0.10 Frontend reads findings from the API
- Status: todo
- Goal: the Findings page shows stored findings; computed logic is removed from `lib/findings.ts`, `refs.ts` and
  `seals.ts`; API types are generated from OpenAPI.
- Starting decisions: ARCHITECTURE §11; ARCHITECTURE_REVIEW §3.8.
- Explore first: Which pages still need computed values?
- Done when: the type check passes; the pages look the same on Oaks; no status lists live in the frontend.
- Depends on: T0.6, T0.7, T0.8, T0.9

### T0.11 Reviewer corrections layer
- Status: todo
- Goal: a `corrections` table; `Context` returns corrected data; re-runs keep corrections.
- Starting decisions: E6; ARCHITECTURE_REVIEW §2.4.
- Explore first:
  - Which fields get corrected most (sheet number, seal date, fact value)?
  - How does a correction point at a row across versions (by fingerprint-like keys)?
- Done when: correcting a seal date changes the seal finding; a re-run keeps the correction.
- Depends on: T0.5

### T0.12 AI call logging and rate limiting
- Status: todo
- Goal: an `llm_calls` row per call; a shared Redis rate limiter; workers can run in parallel.
- Starting decisions: G3, E8; ARCHITECTURE_REVIEW §3.7.
- Explore first:
  - What are Gemini's limits for our tier?
  - How long does Oaks take today?
  - How many workers would meet 1 hour per 100 sheets?
- Done when: Oaks calls are logged with tokens and cache hits; a parallel run stays under the limits.

### T0.13 Nightly backups
- Status: todo
- Goal: nightly database dump plus a storage copy; a restore tested once.
- Starting decisions: L4 (recommended, not decided; decide in this ticket).
- Explore first: Where do backups go locally? Retention?
- Done when: a restore into a fresh database gives the same Oaks data.

### T0.14 Collect house sets and write answer keys (start now, long-running)
- Status: todo
- Goal: 5+ house submission sets (foundation plans + soils reports) with answer keys; some held out.
- Starting decisions: P1, O5.
- Explore first:
  - Sources: county public records and records requests.
  - Which states (Texas expansive soils)?
  - Are we allowed to use them?
  - What goes in a house answer key?
- Done when: 5 sets in `fixtures/` (no PDFs in the repo; PDFs stay in `fyp_local/pdfs`), with answer keys.

## Step 1. Tenancy and accounts
Done when: county isolation tests pass for every endpoint.

### T1.1 Jurisdictions, jurisdiction_id everywhere, row-level security
- Status: todo
- Goal: a `jurisdictions` table; every table has `jurisdiction_id`; Postgres row-level security uses the request's
  jurisdiction.
- Starting decisions: B1, B2, B5; ARCHITECTURE §7.
- Explore first:
  - Row-level security with SQLAlchemy sessions and RQ workers: how is the variable set safely?
  - Migrating existing projects into a demo jurisdiction.
- Done when: a query without the variable set returns nothing; existing data sits in a demo county.
- Depends on: T0.4

### T1.2 Users, passwords, sessions, password reset
- Status: todo
- Goal: sign up, log in, log out, reset password; server sessions in an httpOnly cookie.
- Starting decisions: C1, C7, C6 (MFA later).
- Explore first:
  - Library or own code (argon2-cffi)?
  - Login rate limit.
  - Session lifetime.
  - CSRF protection with cookies.
- Done when: the auth flows pass tests; passwords use argon2; reset tokens are hashed and expire.
- Depends on: T1.5

### T1.3 Memberships, roles and the authorization function
- Status: todo
- Goal: memberships (user × jurisdiction × role, limits for outside reviewers); `can(user, action, resource)`;
  isolation tests.
- Starting decisions: P5, C3, C4, A11.
- Explore first:
  - The full role × action table.
  - How are outside reviewers limited (per application, per discipline)?
- Done when: every endpoint calls `can`; isolation and role tests pass.
- Depends on: T1.1, T1.2

### T1.4 Platform root and support grants
- Status: todo
- Goal: root admin creates jurisdictions and county admins and sees usage; county-granted support windows.
- Starting decisions: P6, B4, C11.
- Explore first: What does the root admin screen need on day one?
- Done when: root can't open applications without an active grant; every grant use is logged.
- Depends on: T1.3

### T1.5 Outbox and email
- Status: todo
- Goal: an `outbox` table written in the same transaction; the worker sends; email adapter (a log mailer in dev, a
  provider later).
- Starting decisions: J1, J2.
- Explore first:
  - Which provider (SES, Resend, Postmark) later?
  - Templates and translations (A7).
- Done when: a password reset email is sent once, even if the worker restarts mid-way.

### T1.6 Staff invitations
- Status: todo
- Goal: a county admin invites staff by email with a role.
- Starting decisions: C8.
- Done when: the invite → set password → membership flow works.
- Depends on: T1.3, T1.5

### T1.7 Activity log
- Status: todo
- Goal: an append-only `activity` table, written by every state change; read API per application.
- Starting decisions: J3, I10, M4.
- Explore first: Event names and payloads; who reads what.
- Done when: every endpoint that changes data writes activity (enforced by a test).
- Depends on: T1.3

## Step 2. Configuration
Done when: a demo county is set up by config files only.

### T2.1 Config versions and YAML seeding
- Status: todo
- Goal: `permit_types` and `config_versions` (immutable once used); YAML under `config/` loaded by a command.
- Starting decisions: B3, D2, F8; ARCHITECTURE §4.
- Explore first:
  - The YAML layout per jurisdiction.
  - Validation with JSON Schema.
  - How applications pin versions.
- Done when: loading the demo county's YAML creates versioned config; a change creates a new version.
- Depends on: T1.1

### T2.2 Form schema format and renderer
- Status: todo
- Goal: forms defined in JSON Schema plus UI hints; one Carbon form renderer; server-side validation from the same
  schema.
- Starting decisions: D2.
- Explore first:
  - Existing libraries (react-jsonschema-form with Carbon?) vs our own small renderer.
  - Conditional fields.
- Done when: the commercial form renders and validates on both sides.
- Depends on: T2.1

### T2.3 Document slots and conditions
- Status: todo
- Goal: slots per permit type with JSONLogic conditions on form answers; the completeness agent reads the same rules.
- Starting decisions: D3, D4, D5.
- Explore first: Which conditions do real county checklists need?
- Done when: "geotech report required if new foundation" works in the form and in completeness.
- Depends on: T2.1, T0.9

### T2.4 Commercial building permit config
- Status: todo
- Goal: form, slots and settings for a commercial building permit.
- Starting decisions: A2, A3.
- Explore first: Real county forms (2–3 counties) and what they ask.
- Done when: Oaks can be submitted through it.
- Depends on: T2.2, T2.3

### T2.5 House permit config
- Status: todo
- Goal: form, slots and settings for a new house or addition.
- Starting decisions: A3, P1.
- Explore first: Real county house forms; Texas foundation requirements.
- Done when: a house set from T0.14 can be submitted through it.
- Depends on: T2.2, T2.3

### T2.6 Code library
- Status: todo
- Goal: a `code_sections` table seeded with section numbers, titles, our own summaries and key values for IBC 16–18,
  ASCE 7 (seismic, wind) and IRC chapters 3–5, for the editions we need.
- Starting decisions: H1, P11, H6.
- Explore first:
  - Which sections the agents actually need.
  - Which editions (CBC 2016/2019/2022, IBC/IRC 2018/2021).
  - How to write summaries without copying code text.
- Done when: the seed loads; `ctx.code()` returns entries.

### T2.7 Jurisdiction settings
- Status: todo
- Goal: adopted codes with effective dates and amendments; numbering format; due days; branding.
- Starting decisions: H4, H7, D8, I9, B3.
- Done when: the demo county shows its adopted editions; record numbers follow its format.
- Depends on: T2.1, T2.6

## Step 3. Applicant portal
Done when: an applicant submits Oaks and a house set, and they reach "processing".

### T3.1 Portal shell and county landing page
- Status: todo
- Goal: `/[county]`: the county's permit types, each with a "what you'll need" list, and a start button.
- Starting decisions: B2, K2, K3, A8.
- Done when: the landing page works on desktop and phone.
- Depends on: T2.4

### T3.2 Applicant sign-up and login screens
- Status: todo
- Goal: sign up, log in, reset password screens; login is asked only on "Start".
- Starting decisions: C1, C8.
- Depends on: T1.2

### T3.3 Application wizard and drafts
- Status: todo
- Goal: a step-by-step wizard from the form schema; auto-saved drafts; review page.
- Starting decisions: D2, D7.
- Explore first: Steps vs one long page (GovWell uses one page plus review).
- Depends on: T2.2, T3.2

### T3.4 Uploads
- Status: todo
- Goal: upload per slot straight to storage (signed URLs), for large PDFs; progress; replace or remove.
- Starting decisions: D5, K6, T0.3. No virus scan yet (D11).
- Explore first: Resumable uploads for 100+ MB? Page and size limits.
- Done when: a 120 MB set uploads reliably.
- Depends on: T3.3

### T3.5 Contacts
- Status: todo
- Goal: contacts with roles on each application; contacts get emails.
- Starting decisions: P8, C9.
- Depends on: T3.3

### T3.6 Submit: certification, record number, states
- Status: todo
- Goal: a certification checkbox with typed name, time and IP; a record number; the state machine (draft → submitted
  → processing…).
- Starting decisions: D8, D10, P3.
- Explore first:
  - State machine implementation and allowed transitions.
  - Numbering under concurrent submits.
- Done when: submit creates v1, a number and the "submitted" activity, and starts processing.
- Depends on: T3.4, T1.7

### T3.7 My applications and the application page
- Status: todo
- Goal: a list with status and whose turn; an application page with Details, Files (by version), Comments, Activity
  and Contacts tabs.
- Starting decisions: A6, A8.
- Depends on: T3.6

### T3.8 Staff-created applications
- Status: todo
- Goal: staff create an application for an applicant (no account needed); the applicant can claim it by email later.
- Starting decisions: A9, D1.
- Depends on: T3.6, T3.5

### T3.9 Translation file
- Status: todo
- Goal: all screen text through one translation function (English only for now).
- Starting decisions: A7.
- Explore first: Next.js i18n options with the app router.
- Done when: no screen text is written straight into components (checked by a lint rule).

## Step 4. Intake
Done when: the accept/return loop works on Oaks and a house set.

### T4.1 Processing and live progress
- Status: todo
- Goal: submit triggers extraction for the version; progress shows live through server-sent events; the state moves
  to intake when done.
- Starting decisions: E3, E7, E8, K8.
- Explore first: SSE through Next.js and FastAPI; reconnects.
- Depends on: T3.6, T0.4, T1.5

### T4.2 Intake screen
- Status: todo
- Goal: staff see the completeness result and accept the submission into review, or return it with a message.
- Starting decisions: D9, D13 (open: county submission standards; decide here).
- Depends on: T4.1, T0.9

### T4.3 Applicant notifications for intake
- Status: todo
- Goal: emails for submitted, returned and accepted.
- Starting decisions: J2.
- Depends on: T4.2, T1.5

## Step 5. Runner and templates
Done when: Oaks runs through a template to reviewer tasks.

### T5.1 Workflow runner
- Status: todo
- Goal: `workflow_runs` and `step_runs`; machine steps on RQ, safe to retry; a run starts when extraction finishes.
- Starting decisions: F6, F8, F9, P12; ARCHITECTURE §8.
- Explore first:
  - The template JSON format (shared with phase 2's builder).
  - Retries and failure states.
  - Parallel steps.
- Done when: a crashed worker mid-run resumes without duplicate findings.
- Depends on: T0.5, T4.1

### T5.2 Human tasks and queues
- Status: todo
- Goal: human steps create tasks in discipline queues; queue membership; lead assigns or reviewers pick.
- Starting decisions: F4, I12, I13.
- Depends on: T5.1, T1.3

### T5.3 Templates and template settings
- Status: todo
- Goal: 3 templates (one reviewer; structural + geotech queues; house quick review); county admin turns agents on or
  off and sets queues and due days.
- Starting decisions: P12, F10; AGENTS.md §6.
- Explore first: What do real county teams look like? Use any reviewer interviews (N7).
- Depends on: T5.1, T5.2

### T5.4 Scheduler: due dates and timeouts
- Status: todo
- Goal: due dates on tasks (working days); overdue marking; stuck steps retried or failed.
- Starting decisions: I9.
- Depends on: T5.2

### T5.5 Staff queue ("my work")
- Status: todo
- Goal: a queue screen by status, discipline, due date, assignee and priority.
- Starting decisions: J4, I14.
- Depends on: T5.2

## Step 6. Review workspace
Done when: one full round on Oaks.

### T6.1 Review workspace
- Status: todo
- Goal: the staff application view: findings list, viewer with boxes, sheets, references, values and compare (moved
  from `projects/[id]`), scoped to the reviewer's task.
- Starting decisions: K9 (open: viewer; decide here).
- Explore first: What from the 2026-11-07 critique still applies?
- Depends on: T0.10, T5.2

### T6.2 Decisions on findings
- Status: todo
- Goal: confirm, edit or dismiss with a reason; stored with who and when; replaces localStorage ticks.
- Starting decisions: F2, I10.
- Depends on: T6.1

### T6.3 Comments and internal notes
- Status: todo
- Goal: a comment from a finding with one click (code ref and evidence carried); hand-written comments; internal
  notes.
- Starting decisions: I1, I11, H8.
- Depends on: T6.2

### T6.4 Markup on the viewer
- Status: todo
- Goal: draw a box or pin and attach a comment.
- Starting decisions: I3.
- Depends on: T6.3

### T6.5 Rounds and release
- Status: todo
- Goal: the applicant sees comments only when the lead releases the round; state → corrections_sent.
- Starting decisions: I4, P4.
- Depends on: T6.3

### T6.6 Correcting extracted data in the UI
- Status: todo
- Goal: reviewers fix misread values in place (uses T0.11); agents re-run on the affected data.
- Starting decisions: E6.
- Depends on: T6.1, T0.11

### T6.7 Comment templates
- Status: todo
- Goal: a per-county library of standard comments linked to code sections; agents and reviewers use them.
- Starting decisions: I2 (open; decide here).
- Depends on: T6.3, T2.6

## Step 7. Corrections, resubmittal, approval
Done when: a two-round test passes on Oaks (v1 → corrections → v2 → approval).

### T7.1 Corrections report PDF
- Status: todo
- Goal: a PDF of released comments grouped by discipline, with sheet, code section and an evidence image; county
  header.
- Starting decisions: A6, I5; PyMuPDF.
- Depends on: T6.5

### T7.2 Applicant answers and resubmittal
- Status: todo
- Goal: the applicant sees comments, can answer each one (optional box), uploads changed files, and submits v2.
- Starting decisions: I6 (discuss; decide here), I7.
- Depends on: T6.5, T3.4

### T7.3 Version compare
- Status: todo
- Goal: changed, added and removed sheets between versions (by sheet number and file hash).
- Starting decisions: I7.
- Depends on: T0.4, T7.2

### T7.4 Carry-over
- Status: todo
- Goal: open comments carry to the new round; "may be resolved" when the finding's fingerprint disappears;
  decisions carry over by fingerprint.
- Starting decisions: P4, ARCHITECTURE §6.
- Depends on: T7.2, T0.5

### T7.5 Approval and stamped copy
- Status: todo
- Goal: pass per discipline; the lead approves; a stamped copy of the set (record number, date, text); the original is
  unchanged; the record locks.
- Starting decisions: P10, I8.
- Explore first: Stamp placement (a free area of each sheet?); what counties write on stamps.
- Depends on: T7.4

## Step 8. Code checks
Done when: code findings with sections appear on Oaks and a house set, with scores.

### T8.1 Code edition per application
- Status: todo
- Goal: the edition in force on the submission date is stored on the application; staff can override it with a
  reason; agents read it.
- Starting decisions: H4, H7.
- Depends on: T2.7

### T8.2 Structural code agent (IBC 16–18, ASCE 7)
- Status: todo
- Goal: the `code_structural` agent.
- Starting decisions: H1, H3 (deferred to this ticket), H5 (trust the report), H8, P11.
- Explore first:
  - Which checks are possible from our facts?
  - Rules vs LLM per check.
  - Answer keys for code findings on Oaks/SGRCG.
- Depends on: T8.1, T0.5

### T8.3 Residential code agent (IRC 3–5)
- Status: todo
- Goal: the `code_residential` agent.
- Starting decisions: P1, H3.
- Explore first: Which IRC checks matter for house foundations; answer keys.
- Depends on: T8.1, T9.1

## Step 9. Houses
Done when: house sets are scored, and the house template runs end to end.

### T9.1 House fact topics
- Status: todo
- Goal: fact topics for house foundations (PVR, edge/center lift, edge moisture distance, plasticity index, bearing,
  beam and pier sizes) in `fact_topics.yaml`.
- Starting decisions: P1.
- Explore first: What the house sets actually state; units and conditions.
- Done when: facts are extracted with evidence on the house sets (Gemini call count stated before running).
- Depends on: T0.14

### T9.2 House foundation agent
- Status: todo
- Goal: the `house_foundation` agent: drawing values vs the soils report.
- Depends on: T9.1, T0.5

### T9.3 House scoring
- Status: todo
- Goal: house answer keys in the score run; held-out sets kept apart.
- Depends on: T0.14, T9.2

### T9.4 House quick-review template
- Status: todo
- Goal: the house template wired with the house agents.
- Depends on: T5.3, T9.2, T8.3

## Step 10. Finish phase 1
Done when: the demo path runs end to end: submit → extract → template → review → corrections PDF → resubmit →
approve.

### T10.1 Usage tabs
- Status: todo
- Goal: AI usage and cost per county (county admin) and for all counties (root).
- Starting decisions: G3 (safety limits recommended; decide here).
- Depends on: T0.12, T1.4

### T10.2 Supervisor reports
- Status: todo
- Goal: backlog, days per round, rounds per application, findings confirmed vs dismissed.
- Starting decisions: J5.
- Depends on: T1.7, T6.2

### T10.3 Data export
- Status: todo
- Goal: CSV of applications, comments and timings; a ZIP per application (files, comments, activity).
- Starting decisions: J7, M4, M7.
- Depends on: T1.7

### T10.4 Accessibility pass
- Status: todo
- Goal: keyboard, labels, focus, contrast on the portal and the review workspace.
- Starting decisions: M3 (open; WCAG AA habits recommended; decide here).

### T10.5 Demo county and demo script
- Status: todo
- Goal: a seeded demo county, users and applications; a written demo script for the FYP.
- Starting decisions: O1.

### T10.6 Security hardening
- Status: todo
- Goal:
  - rate limits;
  - security headers;
  - CSRF protection;
  - secret handling;
  - dependency audit;
  - a written checklist.
- Starting decisions: M1, M6.

### T10.7 Data-use terms
- Status: todo
- Goal: decide opt-in or opt-out for using county data to improve the AI, and AI provider privacy settings; write the
  terms.
- Starting decisions: B6 (opt-out chosen; opt-in recommended), G4 (later).

---

# Phase 2 (titles; detail them when phase 2 starts)

**Workflows and agents**
- T11.1 Visual workflow builder (React Flow), editing the same template format (F1, F5)
- T11.2 Condition blocks (F3)
- T11.3 Custom AI agent blocks with tool access and limits (F3, F7, F13)
- T11.4 Notify blocks (F3)
- T11.5 Test runs on sample applications (F12)
- T11.6 AI workflow builder (drafts a workflow from a description or checklist) (F15)
- T11.7 County checklists as agents (F15)
- T11.8 Shared agent library across counties (F13)
- T11.9 Merging duplicate findings across agents, refined (F14)

**Applicants and records**
- T12.1 Applicant companies (C5)
- T12.2 Deferred submittals as sub-applications (A10)
- T12.3 Applicant self-check before submit (A5)
- T12.4 Spanish translation (A7)
- T12.5 Address geocoding and parcel lookup (D6)
- T12.6 Submission standards checks per county (D13)

**Checks**
- T13.1 Engineer licence lookups (C10)
- T13.2 Site seismic and wind lookups (H5)
- T13.3 More disciplines: architectural and life safety (A4)

**Platform**
- T14.1 Virus scanning of uploads (D11)
- T14.2 County SSO; MFA required for staff (C1, C6)
- T14.3 Staging environment (L3)
- T14.4 Monitoring and error tracking (L4)
- T14.5 Deploy to the cloud, US region (L1, L2, L5)
- T14.6 Public dashboard (J6)
- T14.7 In-app notification bell (J4)
- T14.8 API keys and webhooks for integrations; first connector (K4, K5)
- T14.9 Formal accessibility audit and accessibility report (M3)
- T14.10 Penetration test (M6)
- T14.11 Help centre and training (L7)
- T14.12 Uptime and support plan (L6)
- T14.13 Import of old applications (B7)

**Business**
- T15.1 Reviewer interviews, 3–5 before T11.1 (N7)
- T15.2 US company (N4)
- T15.3 Pricing (N1)
- T15.4 First pilot and where to sell (N2, N3)
- T15.5 How counties buy (N5)
- T15.6 Insurance (M8)
- T15.7 Compliance plan (M2)
- T15.8 Founder roles (N6)
