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
- Status: done (Oaks score run 2026-11-12: refs 45/45, facts 76/76)
- Goal: only code that is used remains in `pipeline/`.
- Starting decisions: ARCHITECTURE_REVIEW §4.1; `archive/AUDIT_STEP0.md` already marks `checks.py`, `facts.py`, `footings.py` and `reports.py` as prototypes.
- Explore first:
  - Which modules are reachable from `jobs.py` and the scripts (`facts.py`, `footings.py`, `phrases.py`, `checks.py`,
    `seals.py`, `references.py`, `title_block.py`…)?
  - Do any scripts or validators still need them?
- Done when: unused modules are deleted; the Oaks score run passes.
- Exploration (2026-11-12):
  - **Reachable from the backend** (import closure from `backend/app/jobs.py:12`, `jobs.py:143`, `main.py:10`): `doctype`,
    `fact_read`, `grounding`, `ingest`, `intake`, `region_read`, `report_structure`, `sheet_read`, `sheet_structure`,
    `gemini` directly; then through them `geometry`, `phrases` (`ingest.py:34`), `values` (`phrases.py:12`), `text`,
    `sheets` (`intake.py:14`, `phrases.py:13`), `seals` (`intake.py:14`, used at `intake.py:143`), `title_block`
    (`seals.py:16`). `title_block.py` and `seals.py` are live, not dead.
  - **Not reachable from any backend code (7 modules, 923 lines):** `checks.py` (113), `facts.py` (288), `footings.py`
    (157), `reports.py` (104), plus `references.py` (101), `tables.py` (120), `report_tables.py` (40). The last three are
    rated "general" / "general with assumptions" in AUDIT_STEP0, but nothing live uses them: `grounding.py` replaced
    `references.py`, and tables are read by Gemini (`region_read.py`, `jobs.py:194-211`), not `tables.py`.
    Chain among the dead: `facts` -> `reports`, `report_tables` (`facts.py:16,191`); `footings` -> `geometry`, `phrases`,
    `values` (all live); `checks` imports nothing. No dynamic imports (`importlib`) exist.
  - **`scripts/` imports nothing from `pipeline/`** (the .py files there only build the decisions HTML and the packages).
    `Dockerfile:10` copies the whole `pipeline/` folder; nothing names a dead module.
  - **Oaks score run is safe:** `score_refs.py`, `score_tables.py`, `a1_pages.py`, `a2_score.py` import no pipeline code
    (they call the API and read `fixtures/answer_keys/`); `score_facts.py:20` imports only `fact_read.text_key` (live);
    `score_views.py` reads `cache/sheet_read/`. `a2_score`, `gemini_smoke`, `pageindex_trial`, `file_api_trial`,
    `sheet_read_trial` use live modules only.
  - **Validation tests that import dead modules:** test1 (`reports`), test4 (`report_tables`), test9 (`tables`), test10
    (`references`), test14 (`checks`, `facts`, `reports`, `tables`), test16 (`checks`, `facts`, `reports`), test17
    (`facts`, `footings`, `tables`). That is 7 tests, not the "9-17" of AUDIT_STEP0: tests 11 and 15 only use live
    modules (`title_block`, `seals`) and test 2, 3, 5, 6, 7, 8 are live or import no pipeline code. Tests 12, 13 do not exist.
  - **Data files used only by dead tests:** `validation/labels/` test9_bearing_table, test14_report_facts, test16_seismic,
    test17_footings (`labels/report_values.json` is a CLI arg of test3 and test4; test3 imports no pipeline code, so keep it); `validation/results/` test10, test14, test16, test17 JSON. `pipeline/data/*.yaml` are all used by live
    modules (`doctypes`, `fact_topics`, `reports`, `sheets`), so none can go. `fixtures/` are used by the score scripts.
    `cache/`, `output/`, `TRACE-C/` are git-ignored (not part of the repo; `output/findings_oaks.html` is not read by
    any code).
  - **Frontend:** reads only the API (`frontend/lib`, `app`). `lib/topics.ts:7` takes topics from `fact_topics.yaml`
    (live via `fact_read`). Nothing in the frontend depends on output made by the dead modules.
  - **Docs that mention them and need a line fixed:** `validation/TEST_PLAN.md:24,34,40,41`, `ARCHITECTURE_REVIEW.md:168`,
    `archive/AUDIT_STEP0.md` (archive, leave). Git history keeps deleted files, so an archive folder adds little.
  - **Open point:** `checks.py` comparison logic and `footings.py` footing-depth logic are ideas the `drawings_vs_reports`
    and `house_foundation` agents (AGENTS.md §5) may want. They run on prototype fact ids, so they will be rewritten, not reused.
- Options:
  - **(a) Delete the 7 dead modules and the 7 tests that need them** (+ their labels/results). Effort: small (about an
    hour). Risk: low; nothing live imports them; verify with an import check, `python -m compileall`, and the Oaks score
    run. Locks in: the method trials (reports split, ruled tables, footing sizes) are no longer runnable, only
    readable in `TEST_PLAN.md` and in git history. Gemini calls: 0. Files: 7 in `pipeline/`, 7 in `validation/`, 4-5 labels,
    4 results, `TEST_PLAN.md`, `ARCHITECTURE_REVIEW.md` lines.
  - **(b) Move them to `archive/prototype/` and keep tests there.** Effort: small. Risk: low, but they rot (imports
    break when live modules change) and CI (T0.2) must exclude the folder. Locks in: clutter. Same files touched plus moves.
  - **(c) Delete the 4 prototype modules + their tests (test14, 16, 17, 1), keep the 3 unused "general" ones
    (`references`, `tables`, `report_tables`) with tests 4, 9, 10.** Effort: small. Risk: low. Keeps tested helpers that a
    later step might reuse, but they are still unused code and breaks the ticket goal ("only code that is used remains").
  - (d, variant of a) Delete all 7 modules and rewrite none of the tests: the live behaviour they once checked is already
    scored by `score_refs`/`score_facts`/`score_tables` against answer keys (refs -> references, facts -> facts/checks,
    tables -> tables). Rewriting tests is not needed.
- Recommendation: **(a)/(d)**. Delete the 7 modules, tests 1, 4, 9, 10, 14, 16, 17, and their labels/results; mark those
  rows in `TEST_PLAN.md` as "removed (code in git history, commit `4929c9c`)" and fix `ARCHITECTURE_REVIEW.md:168`. This
  matches the ticket goal and the stated guard in AUDIT_STEP0 (platform must not import the prototypes). It differs from
  the starting decision only by also deleting `references.py`, `tables.py` and `report_tables.py` (rated general, but unused).
  Check before building: `python -c "import pipeline..."` for every remaining module, then the Oaks score run (refs 45/45,
  facts 76/76) against the running API (it needs Docker + cache, no new Gemini calls).
- Questions for the founders: (1) Delete the three "general but unused" modules too (recommended), or keep them for later
  steps? (2) Keep the method-trial rows in `TEST_PLAN.md` as history (recommended)?
- Decision (2026-11-12, founders: take the recommendation): option (a/d). Delete the 7 unreachable modules (checks, facts, footings, reports, references, tables, report_tables) and the 7 tests that import them (test1, 4, 9, 10, 14, 16, 17) with their labels/results; keep their rows in `validation/TEST_PLAN.md` marked "removed (git history)"; fix ARCHITECTURE_REVIEW §4.1.
- Outcome (2026-11-12): deleted 7 unreachable modules (checks, facts, footings, reports, references, tables, report_tables;
  923 lines), the 7 tests that ran them (1, 4, 9, 10, 14, 16, 17) and their 4 label files; code stays in git history.
  All 21 remaining `pipeline/` modules import; every `pipeline` import in backend, validation and scripts resolves.
  `TEST_PLAN.md` rows marked removed; ARCHITECTURE_REVIEW §4.1 marked done. The ideas in checks.py/footings.py are left
  for the `drawings_vs_reports` and `house_foundation` agents to rewrite.

### T0.2 Test harness and CI
- Status: later (founders, 2026-11-12: no CI for now; add later). Until then the Oaks score run is run by hand before merging.
- Goal: tests and the score run work without API keys, on every change.
- Starting decisions: O4, O6, G5; ARCHITECTURE_REVIEW §3.10.
- Explore first:
  - Can the Gemini cache serve as fixtures for all steps?
  - Where does CI run (GitHub Actions)?
  - How long does the Oaks run take?
- Done when: CI runs unit tests, the type check and the Oaks score run, and fails on a score drop.
- Exploration (2026-11-12):
  - **No real tests exist.** No pytest tests anywhere (`pytest` is only in `backend/requirements.txt:15`; no
    `def test_`). `validation/` holds ~30 scripts: `test1..17_*.py` are old prototype checks that take a PDF path
    (e.g. `validation/test10_references.py:3`), `a1_pages.py`/`a2_score.py`/`score_refs.py`/`score_facts.py`/
    `score_tables.py` read the running API, `score_views.py` reads `cache/sheet_read/`. None runs without PDFs or
    the docker stack. Several (`test1`..`test9`, `test11`, `test14`, `test15`) are tied to old pipeline code and
    may die with T0.1.
  - **No CI.** No `.github/` folder. Repo `AhmedIzaan/TRACE-C` is **private** (`gh api` -> `true`), so GitHub
    Actions minutes and secrets are available; a self-hosted runner is also safe on a private repo (never on a public one).
  - **Cache.** `pipeline/gemini.py:15` `CACHE = cache/gemini`, one JSON per call
    `{model, label, answer}` named by a 24-char sha256 of model + prompt + every image's PNG bytes + the schema
    (`gemini.py:61-63`). Local only: `.gitignore` has `cache/`. Size: `cache/gemini` 331 files, 1.6 MB.
    (`cache/sheet_read` 19 MB, `cache/pageindex`, `cache/file_api` belong to trial scripts and `score_views.py`;
    `pipeline/` does not read them.)
  - **Every Gemini call goes through `Gemini.ask`** (all 7 call sites: `sheets.py:71`, `sheet_read.py:149`,
    `region_read.py:93`, `seals.py:111`, `title_block.py:108`, `fact_read.py:116`, `facts.py:161`). A cache hit needs
    no key: the file is checked before `_connect()` (`gemini.py:64-65`; the key is loaded only on a miss, `:35`).
    `Gemini(offline=True)` returns `None` on a miss (`gemini.py:66-67`).
  - **But a replay is not free of the PDFs.** The key hashes the rendered PNG bytes (`gemini.py:61`) and, for sheet
    reads, the "TEXT ALREADY KNOWN" prompt text built from PDF text + Tesseract OCR (`sheet_read.py:125-131,147`).
    So replay needs (1) the Oaks PDFs, (2) the same PyMuPDF (`pymupdf==2.0` is pinned) and the same Tesseract
    version/platform as the run that filled the cache. If either differs, the hash changes and it is a miss.
    This is **not yet verified** on a clean machine; a stale hit rate is the main risk of "cache = fixtures".
    Also the worker uses `Gemini()` not `offline=True` (`jobs.py:139-144`), needs `GEMINI_VISION=1`, and on a miss
    with no key raises `KeyError` (`gemini.py:35`, `os.environ["GEMINI_API_KEY"]`). There is no offline switch for
    the job, so a CI replay would crash on any miss instead of failing cleanly. Needs a `GEMINI_OFFLINE=1` switch.
  - **Score scripts do not call Gemini.** `score_refs.py:37-41` and `score_facts.py:37-39,71-72` read the finished
    results over HTTP (`/links?kind=reference`, `/facts`, `/documents`, `/facts/compare`) from a running API; the
    default port in the code is **8002** (docs say 8000). `score_tables.py:27` reads `/regions`. The answer keys are
    in the repo (`fixtures/answer_keys/oaks.yaml`). To produce that data in CI you need: Postgres 17, Redis, S3
    (SeaweedFS), API + RQ worker, Tesseract, the Oaks PDFs (`../fyp_local/packages/oaks/*.pdf`, never committed:
    `.gitignore` has `*.pdf`), `scripts/upload_package.py`, then an extraction run. All except the PDFs and the
    cache are in `docker-compose.yml`.
  - **Type check.** `frontend/package.json` has no `typecheck` script. Command: `cd frontend && npm ci && npx tsc
    --noEmit` (strict, `tsconfig.json`; ~6 s). In the main folder it currently fails only because the local
    `node_modules` lacks `@carbon/icons-react` (stale install); `npm ci` fixes it. No eslint is installed.
  - **Run time.** Not measured anywhere in the repo (only "extraction takes minutes", `DECISIONS.md:1526`).
    From cache the Gemini part is instant (no 2 s pause, `gemini.py:80`, only on live calls); OCR and rendering
    dominate. Needs one timed local run.
  - **Python deps.** Backend image is `python:3.14-slim` + Tesseract (`backend/Dockerfile`); the host `python` has no
    `pymupdf`; the project venv is `../fyp_local/venv`.
- Options:
  - **A. GitHub CI for what needs no PDFs, plus a one-command local check for the Oaks score run.** CI (GitHub
    Actions, ubuntu, `.github/workflows/ci.yml`): `pytest` unit tests on pure functions and on small synthetic
    fixtures (scorers' matching logic, `grounding`, `fact_read.compare`, fingerprints later), `tsc --noEmit`,
    optionally `alembic upgrade head` against a Postgres service. Local: `scripts/check.sh` (or `python
    scripts/check.py`) starts the stack, uploads Oaks from `fyp_local`, extracts with `GEMINI_OFFLINE=1` (cache
    only, 0 calls), runs `score_refs`/`score_facts` with a pass/fail threshold (refs 45/45, facts 76/76), exits
    non-zero on a drop. Effort: small-medium (about 2 days). Risk: the score gate depends on someone running it
    (Lead runs it before each commit per AGENT_WORKFLOW "Build"); cache-hash drift must be checked once. Locks
    in: little. Gemini cost: 0. Files: `.github/workflows/ci.yml`, `frontend/package.json` (script),
    `pipeline/gemini.py` + `backend/app/jobs.py` (offline switch), `validation/score_*.py` (thresholds/exit
    codes), `scripts/check.*`, `tests/`.
  - **B. A committed fixture of Oaks extraction output (JSON, no PDFs), used by the scorers and agent tests.**
    Dump the API results (links, facts, documents, regions, pages' blocks) for Oaks to e.g. `fixtures/extracted/
    oaks/*.json`; scorers get a `--from-file` mode; agent tests (T0.5+) build a `Context` from it. GitHub CI can
    then run the scorers and all later agent tests with no stack, no PDFs, no cache. Effort: medium (2-3 days;
    needs a snapshot and refresh command). Risk: it scores a **frozen** extraction, so it catches agent and scorer
    regressions but **not** an extraction regression (OCR, prompt, merge changes); stale if the snapshot is not
    refreshed; the text on the drawings is copyrighted (O5), so keep the repo private and decide with the founders
    whether extracted text may sit in git. Locks in: the snapshot format follows the DB shape (changes with T0.3/
    T0.4). Cost: 0 Gemini. Size: probably a few MB (pages' blocks are the bulk; links/facts are small).
  - **C. Self-hosted runner on a founder's machine with `fyp_local`.** Full stack + the real score run on every
    push, as a GitHub Actions job. Effort: medium (runner setup, Docker on the machine, runner must be online).
    Risk: single machine; the repo is private so the PDFs never leave the machine, but the runner executes any
    code on a pushed branch (fine for 2-3 trusted founders); flaky if the PC sleeps. Locks in: dependence on one
    machine; does not scale to a team or to the cloud. Cost: 0 Gemini (cache) if hashes match.
- Recommendation: **A now, add B when T0.5 starts.** A gives the Done-when checks that matter today (unit tests,
  type check, a score gate that fails on a drop) at no Gemini cost and with no PDFs in git. B is worth adding
  when agents exist, because agent tests need a stored Oaks `Context` anyway; build it as the same snapshot the
  scorers read. Pick C only if the founders will not run the local check themselves. This differs from the
  starting text ("CI runs ... the Oaks score run"): on GitHub the Oaks extraction cannot run (no PDFs/cache), so
  the score run gates locally (or via B on a frozen snapshot), not in hosted CI. Update `ARCHITECTURE_REVIEW`
  §3.10 and O4/O6 to say so.
- Open questions for founders:
  - Is extracted Oaks text (not the PDFs) allowed in a private git repo (B)?
  - Will you run the local check before every merge, or should a self-hosted runner (C) enforce it?
  - OK to run one timed offline Oaks replay (0 Gemini calls) to find out whether the cache hashes still match
    on this machine and the Docker image (hit rate, and run time)?
  - Keep or delete the old `validation/test1..17` scripts (T0.1)? They are not tests, they need PDFs, and they
    should not be counted as the "unit tests".

### T0.3 Files by content hash
- Status: done
- Goal: every file has a `sha256`; storage and reuse are keyed on it.
- Starting decisions: ARCHITECTURE_REVIEW §2.5.
- Explore first: What is the migration path for existing files and cache keys?
- Done when: re-uploading the same file creates no new storage object.
- Depends on: T0.2
- Decision (2026-11-12, founders approved): store `sha256` on every file; storage key `files/<sha256>`; a migration backfills hashes for existing files. The Gemini cache already keys on content, so no change there.
- Outcome (2026-11-12): `sha256` already existed on `files`, so only data moved. Originals are stored once per content
  at `files/<sha256>`; re-uploading the same bytes reuses the object; deleting a file removes the object only when no
  other file uses it. Migration `e8b3f1a4c6d2` moved all 13 files (copy verified by hash before the row changed).
  Checked: duplicate upload made one object; previews and Oaks scores unchanged (refs 45/45, facts 76/76).

### T0.4 Versions and append-only extraction
- Status: done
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
- Decision (2026-11-12, founders approved): each version gets its own full set of extraction rows; extraction re-runs on all files of the version (unchanged pages cost 0 Gemini calls through the cache). Add an OCR cache keyed by page hash so Tesseract is not re-run. Add an offline switch (`GEMINI_OFFLINE=1`): a cache miss without a key stops cleanly with a count instead of crashing. Verify by replaying Oaks from cache (0 calls); if the cache misses, stop and report the call count. Lead plans this ticket.
- Plan (lead, 2026-11-12):
  1. **Data.** New `versions` table: id, project_id, number (1, 2…), status `open` (files can change) | `frozen`
     (extracted; files fixed), created_at, frozen_at. `files.version_id` (a file row belongs to one version; the same
     bytes share one object via T0.3). `version_id` (indexed FK) on jobs and on every extraction table: pages, blocks,
     documents, sheets, regions, sections, tables, statements, links, facts. Migration: one v1 per project (status
     `frozen` if it has an extraction job, else `open`), all existing rows set to it; then NOT NULL.
  2. **Steps.** Every `delete(...)` in `jobs.py` filters by `version_id` instead of `project_id`; `stored_files` and
     all reads take the job's version. Re-running a version replaces only that version's rows; other versions are
     never touched. Starting extraction freezes the version.
  3. **Previews by content.** Preview key `previews/<file sha256>/<n>.jpg`; step 1 skips the render+put when the
     object exists; deleting a file removes previews only when no other file has that sha (same rule as T0.3).
     Migrate old preview keys (copy or regenerate).
  4. **OCR cache.** In `pipeline/ingest.py` `_tesseract`: cache the TSV output in `cache/ocr/<sha256(png + psm + lang)>.tsv`.
  5. **Offline switch.** `GEMINI_OFFLINE=1` → `Gemini(offline=True)` in `jobs._gemini()` (no key needed); count cache
     misses on the Gemini object and put `gemini_cache_misses` in each step summary. Misses = 0 means a full replay.
  6. **API.** `POST /projects/{id}/versions` creates v(n+1) as `open` with copies of the previous version's file rows
     (same object keys); uploads and deletes act on the newest `open` version and are refused on `frozen` ones.
     `POST /projects/{id}/extract` extracts the newest version. Every read endpoint takes optional `?version=n`,
     default = newest frozen version. `GET /projects/{id}/versions` lists them. Frontend: no change needed now.
  7. **Check.** Backup first. Create Oaks v2 (same files), extract with `GEMINI_VISION=1 GEMINI_OFFLINE=1`:
     `gemini_cache_misses` must be 0 (if not: stop, report the count, run nothing online). v2 scores = refs 45/45,
     facts 76/76; v1 row counts unchanged; a second extraction of v2 takes much less time (OCR and previews cached);
     v2 shares v1's file objects and previews. Then drop one file from a v3 and confirm v1/v2 untouched.
- Outcome (2026-11-12): built as planned. `versions` table (open | frozen); `version_id` on files, jobs and all 10
  extraction tables (migration `f1c92a7b3d54`, one v1 per project). Steps replace only their version's rows; extraction
  freezes the version. Previews keyed by content (`a7d2e5c8b901`); Tesseract output cached in `cache/ocr/`;
  `GEMINI_OFFLINE=1` answers from cache only and counts misses. API: `GET/POST /projects/{id}/versions`, reads take
  `?version=n` (default newest frozen); files can't change on a frozen version (409).
  Checked on Oaks: v2 from the same files extracted offline with **0 cache misses** and identical scores (refs 45/45,
  facts 76/76) and row counts; v1 unchanged (checksums); second run 130 s vs 321 s (OCR and previews cached); v2/v3
  shared v1's objects. Test versions v2/v3 were removed afterwards. `validation/test18_versions_cache.py` passes.
  Left: the frontend has no version picker yet (T7.3); after extraction, new uploads need `POST /versions` first.

### T0.5 Agent interface, context, findings table, fingerprints
- Status: done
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
- Decision (2026-11-12, founders approved): until the runner (T5.1) exists, agents run as a final `agents` step of the extraction job. `findings` table in the AGENTS.md §3 format; `Context` reads through SQLAlchemy; fingerprint = sha1(kind + meaningful keys). Lead plans this ticket.
- Plan (lead, 2026-11-12):
  1. **Engine side (`pipeline/agents/`, no web code).** `base.py`: `Agent` (id, version, discipline, config_schema,
     `run(ctx, config) -> list[Finding]`), a `Finding` dataclass with the AGENTS.md §3 fields an agent sets (kind,
     severity, discipline, sentence, evidence[], code_ref, group_key, info, plus `keys` for the fingerprint), and
     `fingerprint(kind, keys)` = sha1 of `kind|key1|key2…` (keys normalised: strip, upper-case, collapse spaces).
     `__init__.py`: `REGISTRY = {id: AgentClass}` (empty until T0.6–T0.9 add agents). Agents get plain dicts from
     `ctx`, never ORM rows.
  2. **Context (`backend/app/context.py`).** Read-only, bound to one version: `application`, `pages()`, `documents()`,
     `sheets()`, `regions(kind=None)`, `links(kind=None)`, `statements(kind=None)`, `sections(document_id)`,
     `facts(topic=None)`, `previous()` (context of the previous frozen version or None), `code(...)` (raises until
     T2.6), `llm` (None for now). Returns plain dicts with ids, page numbers, boxes. Corrections hook comes in T0.11.
  3. **Table `findings`** (migration): id, project_id, version_id (FK cascade, indexed), agent, agent_version, kind,
     severity, discipline, sentence, evidence JSONB, code_ref JSONB, fingerprint (indexed), group_key, status (default
     `suggested`), info JSONB, created_at. Unique (version_id, agent, fingerprint): a duplicate inside one run is
     merged (evidence appended), not inserted twice. round_id / step_run_id come with T5/T6.
  4. **Step `agents`** appended to `STEPS` in `jobs.py`: for each registered agent, delete that agent's findings for
     the version, run it, insert. An agent that raises is recorded in the step summary (`errors`) and the others still
     run. Rule: evidence must be non-empty, else the finding is dropped and counted. Running only this step on an
     extracted version works through the existing `steps` field (`POST /extract` with steps=["agents"]) — check
     that extracting only `agents` does not re-freeze or touch other rows.
  5. **API.** `GET /projects/{id}/findings?version=&agent=&kind=` (default newest frozen version) with a `FindingOut`
     schema.
  6. **Tests** (`validation/test19_agents.py`, no stack needed for the engine part): fingerprint normalisation and
     stability; a dummy agent through a fake ctx. Against the stack: register a throwaway test agent only inside the
     test, run the `agents` step twice on Oaks v1 → identical fingerprints and no duplicate rows; then remove its rows.
     Oaks scores unchanged (no Gemini involved).
- Outcome (2026-11-12): built as planned. `pipeline/agents/` (`Agent`, `Finding`, `fingerprint`, empty `REGISTRY`);
  read-only `Context` in `backend/app/context.py` (plain dicts, fixed order, `previous()`; `code()` raises until T2.6);
  `findings` table (migration `b3d6e9f20a17`, unique per version+agent+fingerprint); last extraction step `agents`
  (no-evidence findings dropped, same fingerprint merged, a failing agent keeps its old findings and is named under
  `errors`); `GET /projects/{id}/findings`. Small changes from the plan: the agent runs before its old rows are deleted;
  `ctx.tables()` skipped (table unused). Checked: test19 passes (engine + stack); `steps=agents` on Oaks v1 twice gives
  identical fingerprints, no duplicates, other rows and freeze untouched; scores 45/45 and 76/76.

### T0.6 Move the references checks into an agent
- Status: done
- Goal: `references` agent; the logic from `refs.ts` and `findings.ts` moves to Python.
- Starting decisions: AGENTS.md §5.
- Explore first:
  - Which statuses are computed in `grounding.py` and which in the frontend?
  - Should the cause-grouping stay?
- Done when: the same findings as today's Findings page on Oaks, now from the API.
- Depends on: T0.5
- Decision (2026-11-12, founders approved): agent output must match today's Findings page on Oaks exactly (improvements come later); keep cause-grouping via `group_key`.
- Outcome (2026-11-12): `pipeline/agents/references.py` ports `refs.ts` + the references part of `findings.ts`
  (statuses stay in `grounding.py`; the agent picks the todo ones, groups by `group_key`, writes sentences). Kinds:
  `ref.sheet_missing`, `ref.detail_missing` (issue); `ref.number_typo`, `ref.discipline_missing` (possible). Oaks v1:
  20 findings from 42 callouts, same as the page (test20 runs the real TS; 0 diffs in page order). Known: which callout
  is shown first in a group can differ, because the API order of callouts on one page is undefined; fix later by
  sorting by position.

### T0.7 Move the seal checks into an agent, and add digital signatures
- Status: done
- Goal: `seals` agent covering missing, expired-when-signed, lapsed and differing readings, plus PDF signature info.
- Starting decisions: P9, D12.
- Explore first:
  - Do Oaks/SGRCG/Tide PDFs carry digital signatures?
  - pyHanko or PyMuPDF?
  - How do we show signer and validity?
- Done when: Oaks seal findings match today's; signatures are read where present.
- Depends on: T0.5
- Decision (2026-11-12, founders approved): match today's Oaks seal findings exactly; read PDF digital signatures with PyMuPDF first, add a library only if it falls short.
- Outcome (2026-11-12): `pipeline/agents/seals.py` ports `seals.ts` + the seal part of `findings.ts` (expired when
  signed = issue; lapsed, missing, read differs = possible); "today" is `config["today"]`. `pipeline/signatures.py`
  reads PDF signature fields with PyMuPDF in step pages as `signature` regions (signer `/Name`, time, reason, whether
  bytes follow the signed range); kinds `seal.digital_signature` (info), `seal.signature_changed_after` (possible).
  Oaks: 5 findings, 0 diffs vs the real TS in 6 date scenarios (test21). No Oaks/SGRCG PDF is signed. Left: PyMuPDF
  can't validate a signature or read the certificate (pyHanko if P9 needs "valid/broken"); existing versions get
  signature regions only when step pages is re-run.

### T0.8 Move report citations and drawings-vs-reports into agents
- Status: done
- Goal: `report_citations` and `drawings_vs_reports` agents.
- Starting decisions: AGENTS.md §5.
- Explore first:
  - What stays in the reports/facts steps (data), and what becomes agent logic (judgement)?
- Done when: Oaks compare and citation findings match today's.
- Depends on: T0.5
- Decision (2026-11-12, founders approved): match today's Oaks compare and citation findings exactly.
- Outcome (2026-11-12): `report_citations` (`cite.not_submitted`, `cite.number_differs`, possible) and
  `drawings_vs_reports` (`compare.differs` issue, `compare.older_report` possible; reuses `fact_read.compare`, so
  `/facts/compare` is unchanged). Topic labels moved from `lib/topics.ts` into `fact_topics.yaml`. Oaks: 2 + 3
  findings, 0 diffs vs the real TS (test22); SGRCG 0 vs 0; a synthetic set covers every case.

### T0.9 Completeness and sheet-index agents
- Status: done
- Goal: `completeness` and `sheet_index` agents (from `intake.py` and the sheets step).
- Starting decisions: D3, D9, AGENTS.md §5.
- Explore first: Which of today's intake warnings are real findings and which are noise?
- Done when: findings are stored and shown for Oaks and SGRCG.
- Depends on: T0.5
- Decision (2026-11-12, founders approved): store findings for Oaks and SGRCG; keep only intake warnings that are real findings (explain each dropped one in the Outcome).
- Outcome (2026-11-12): `completeness` (`complete.slot_empty`, `wrong_type`, `duplicate_file`,
  `report_not_submitted`) and `sheet_index` (`sheet.not_in_index`, `index_lists_missing`, `duplicate_number`,
  `number_missing`); `ctx.files()` added. Oaks and SGRCG: 1 finding each (structural calculations missing while the
  form says structural work), checked true; `sheet_index` 0 on both (Oaks: 6 index rows marked OMIT are skipped;
  SGRCG has no stored index table). Dropped intake warnings: scanned pages, mixed sizes, no bookmarks (quality notes,
  not findings); text-layer sheet-number/index checks (replaced by checks on extracted sheets); expired seal (seals
  agent); upload gates. Only `slot_empty` fires on real data; the other kinds are tested on a fake ctx. Missing-document
  findings have form evidence with no page.

### T0.10 Frontend reads findings from the API
- Status: done
- Goal: the Findings page shows stored findings; computed logic is removed from `lib/findings.ts`, `refs.ts` and
  `seals.ts`; API types are generated from OpenAPI.
- Starting decisions: ARCHITECTURE §11; ARCHITECTURE_REVIEW §3.8.
- Explore first: Which pages still need computed values?
- Done when: the type check passes; the pages look the same on Oaks; no status lists live in the frontend.
- Depends on: T0.6, T0.7, T0.8, T0.9
- Decision (2026-11-12, founders approved): generate API types with `openapi-typescript`; reviewer ticks stay in localStorage until T6.2.
- Outcome (2026-11-12): the Findings page reads `GET /findings`; seal tags, reference and compare "needs check" flags
  come from stored findings. About 250 lines of finding logic removed from `lib/findings.ts`, `seals.ts`, `refs.ts`,
  `topics.ts`. API types generated with `openapi-typescript` (`npm run gen:api`, `lib/api-types.ts`). Ticks keyed by
  fingerprint (old ticks not carried over). Checked: tsc and `next build` pass; Oaks shows 31 findings (30 as before +
  1 completeness), texts equal to the old page; SGRCG 48. Differences: citation/completeness tags made from the kind
  (agents could add `info.label`); seal expiry judged when agents last ran; form-only findings show "Application form"
  with no page. Left: row labels for non-finding rows on References/Reports/Compare still live in the frontend.

### T0.11 Reviewer corrections layer
- Status: done
- Goal: a `corrections` table; `Context` returns corrected data; re-runs keep corrections.
- Starting decisions: E6; ARCHITECTURE_REVIEW §2.4.
- Explore first:
  - Which fields get corrected most (sheet number, seal date, fact value)?
  - How does a correction point at a row across versions (by fingerprint-like keys)?
- Done when: correcting a seal date changes the seal finding; a re-run keeps the correction.
- Depends on: T0.5
- Decision (2026-11-12, founders approved): a correction points at the row plus a stable match key (e.g. sheet number; fact topic + document); on a new version it is re-applied by match key.
- Outcome (2026-11-12): `corrections` table (`c8f4a1d7e263`) and `backend/app/corrections.py` (allow-list: sheet
  number/title, seal name/expiry/license on sheets, fact value/unit; match keys from extracted values only). `Context`
  returns corrected rows with `corrected{}`; extraction rows are never written. Endpoints: create, list, withdraw.
  Checked (test24): a seal-date correction on Oaks changes the seal finding; extraction dump byte-identical; withdraw
  restores the 5 seal findings; across versions corrections re-apply by key (rolled-back v2). Left: findings are not
  re-run after a correction yet (T5/T6).

### T0.12 AI call logging and rate limiting
- Status: done
- Goal: an `llm_calls` row per call; a shared Redis rate limiter; workers can run in parallel.
- Starting decisions: G3, E8; ARCHITECTURE_REVIEW §3.7.
- Explore first:
  - What are Gemini's limits for our tier?
  - How long does Oaks take today?
  - How many workers would meet 1 hour per 100 sheets?
- Done when: Oaks calls are logged with tokens and cache hits; a parallel run stays under the limits.
- Decision (2026-11-12, founders approved): `llm_calls` table; a simple shared Redis rate limiter with the rate set in config (our Gemini tier limits are not known yet); start with 2 workers.
- Outcome (2026-11-12): `llm_calls` table (`a9c3e5f17b42`), one row per Gemini ask (cache hit, offline miss, or each
  real request with tokens; key never stored). `pipeline/gemini.py` takes optional `on_call` and `limiter` (no DB code
  in the engine); `pipeline/ratelimit.py` is a Redis per-minute limiter shared by workers, `GEMINI_RPM` in dev.env
  (60 is a placeholder until our tier limit is known), used only before real calls. Worker runs as 2 replicas; checked:
  two jobs ran at the same time on worker-1 and worker-2. Oaks offline replay into a temporary v2: 125 asks, 125 rows,
  all cache hits, 0 misses; v2 deleted afterwards. Left: cost per call (from tokens) and the usage tab (step 10).

### T0.13 Nightly backups
- Status: done
- Goal: nightly database dump plus a storage copy; a restore tested once.
- Starting decisions: L4 (recommended, not decided; decide in this ticket).
- Explore first: Where do backups go locally? Retention?
- Done when: a restore into a fresh database gives the same Oaks data.
- Exploration (2026-11-12):
  - **What holds state** (compose project `fyp`):
    - Postgres: named volume `pgdata` (`docker-compose.yml:7`, declared `:33`), seen as `fyp_pgdata`, 188 MB for the 3
      test projects. All extraction rows and `alembic_version`. Must be backed up.
    - SeaweedFS: named volume `objects` (`docker-compose.yml:17`, `:34`), seen as `fyp_objects`, 900 MB. Holds the
      uploaded originals (`storage.put(row.object_key)`, `backend/app/main.py:103`) and page preview JPEGs
      (`backend/app/jobs.py:77`). Originals must be backed up; previews are rebuilt from them (`jobs.py:70-77`) but a
      copy is cheaper than a re-run. Bucket `submissions` (`backend/app/config.py:8`), plain S3 via boto3
      (`backend/app/storage.py:13`), so a backup can go through S3 instead of copying SeaweedFS files.
    - Redis: no volume (`docker-compose.yml:9-11`). Only the RQ queues; job rows live in Postgres (`jobs.py:20`).
      Not backed up.
    - Gemini cache: bind mount `./cache` (`docker-compose.yml:30`), 22 MB (`sheet_read` 19 MB, `gemini` 1.6 MB,
      `pageindex` 1.2 MB). Git-ignored (`.gitignore`: `cache/`). Losing it costs Gemini calls and breaks the no-API
      score runs, so it is worth a copy.
    - `fyp_local` (outside the repo, `../fyp_local`): `packages` 593 MB (built by `scripts/make_packages.py`,
      `docs/RUNNING.md:26`) and `pdfs` 273 MB. Source PDFs, not generated state. Not part of the nightly job; back up
      by hand once (copy to a second disk).
    - `.env` (Gemini key): never copied by the job. Founders keep the key elsewhere.
  - **Size per project (estimate):** about 60 MB in Postgres and 300 MB in storage, from 3 test projects totalling
    188 MB and 900 MB. A 120 MB real set (T3.4) is the larger case. Compressed `pg_dump -Fc` is smaller than the
    volume (the volume includes WAL and indexes). Postgres is not running right now, so exact per-table sizes were
    not read.
  - **Stale volumes:** `docker volume ls` shows many unnamed volumes and other projects' volumes (`airproof-local_pgdata`,
    `gov-ad-monitoring_pgdata`). Back up `fyp_pgdata` and `fyp_objects` by name only.
  - **Windows/Docker Desktop:** containers only run while Docker Desktop runs, and laptops sleep at night. A fixed
    "02:00" job will often be missed, so the job must catch up (run when the newest backup is older than 24 h).
    Volumes live inside the Docker VM, so a host copy must go through a container.
  - **Where to:** bind mount `${BACKUP_DIR:-../fyp_local/backups}` (outside the repo, next to the other local data).
    Same disk as Docker, so also copy that folder to an external disk or synced folder now and then (founders).
  - **Restore test:** (1) `createdb fyp_restore`, `pg_restore` the newest dump into it; (2) create a bucket
    `submissions_restore` and copy the backed-up objects into it; (3) compare with the live data: row count of every
    table, a checksum of `files` (name, sha/size) and `facts` for Oaks, and the object key list with sizes; (4) point a
    throwaway API/worker at the restored DB and bucket and run the Oaks score run from the cache (0 Gemini calls):
    refs 45/45, facts 76/76. Record the date and steps in `docs/RUNNING.md`.
  - **Option (a) `backup` compose service** (loop inside the stack):
    - Image `postgres:17` for `pg_dump`; a small script `scripts/backup.sh`. An hourly check runs it when the newest
      backup is over 24 h old. It writes `db-<date>.dump`, copies the cache folder, and syncs the bucket to
      `objects/` (only new keys, which is cheap once files are keyed by hash, T0.3).
    - Retention: keep 7 daily + 4 weekly dumps; objects are kept as one synced copy plus the last 7 days of deletes.
    - Effort: about half a day plus the restore test. Risk: low; only runs while the stack is up. Locks in nothing;
      the same container moves to the cloud later (T14.5). Gemini calls: 0. Files: `docker-compose.yml`,
      `scripts/backup.sh`, `scripts/restore_check.py`, `docs/RUNNING.md`, `.gitignore`.
  - **Option (b) Windows scheduled task** calling `docker exec fyp-db-1 pg_dump` and a bucket copy:
    - Effort: similar, plus per-machine setup. Risk: each founder must set it up; fails if the container is down;
      Windows-only paths and quoting; not reusable in the cloud.
  - **Option (c) `pg_dump` only now, storage later:**
    - Effort: about 2 hours. Risk: medium; originals are not covered, and storage is what a restored database points
      at. Fine only while everything can be re-uploaded from `fyp_local`.
  - **Recommendation:** (a), as a one-shot-capable script so it can also be run by hand
    (`docker compose run --rm backup`). It matches `ARCHITECTURE.md` §12 (nightly `pg_dump` plus a storage copy and one
    tested restore) and `ARCHITECTURE_REVIEW.md` §3 item 5; only L4 itself is split (below).
  - **L4 decision proposed:** split it. Backups with a tested restore are decided now and done here (phase 1,
    nightly, 7 + 4 retention). Error tracking (Sentry), the uptime check and structured logs stay in T14.4 (phase 2).
    Reason: `DECISIONS_REVIEW.md` 1.3 — without backups, M4 (never delete applications) and J3 (activity log) cannot
    be kept; the rest has nothing to monitor before deployment (L1).
  - **Questions for the founders:** (1) one external or synced folder for a second copy of `fyp_local/backups`?
    (2) Is 7 daily + 4 weekly right, or shorter given about 1.1 GB for a full copy today (dumps are small; the objects copy is synced once)? (3) Accept the L4 split above? (4) Because
    the job only runs while Docker Desktop is up, is "catch up on start" enough?
- Decision (2026-11-12, founders: take the recommendation): option (a), a `backup` compose service: hourly check, back up when the newest is >24 h old (pg_dump -Fc, bucket sync via S3, `./cache` copy) to `${BACKUP_DIR:-../fyp_local/backups}`, keep 7 daily + 4 weekly; restore test as in the exploration. L4 split: backups now, Sentry/monitoring in T14.4. Second copy location: not chosen yet (default same disk).
- Outcome (2026-11-12): `backup` compose service (`scripts/backup.sh`, `backup_s3.py`, `backup.Dockerfile`): hourly
  check, backs up when the newest snapshot is >24 h old. Snapshot = `db.dump` (pg_dump -Fc) + `cache/` + object list;
  the bucket is synced incrementally into `objects/` (removed keys kept 7 days). Keeps 7 newest + 4 weekly. Runs by hand
  with `docker compose run --rm backup once`. `restore-check` restores into `fyp_restore` and compares row counts and
  objects: OK (checked by the builder and again by the lead). First backup 38 s, 29 MB snapshot + 687 MB objects.
  Documented in `RUNNING.md`. Left: a second copy on another disk (founders to choose); a full real-recovery drill.

### T0.14 Collect house sets and write answer keys (start now, long-running)
- Status: decided
- Goal: 5+ house submission sets (foundation plans + soils reports) with answer keys; some held out.
- Starting decisions: P1, O5.
- Explore first:
  - Sources: county public records and records requests.
  - Which states (Texas expansive soils)?
  - Are we allowed to use them?
  - What goes in a house answer key?
- Done when: 5 sets in `fixtures/` (no PDFs in the repo; PDFs stay in `fyp_local/pdfs`), with answer keys.
- Decision (2026-11-12, founders approved): founders collect 5+ house permit sets (foundation plan + soils report), Texas preferred.

## Step 1. Tenancy and accounts
Done when: county isolation tests pass for every endpoint.

### T1.1 Jurisdictions, jurisdiction_id everywhere, row-level security
- Status: done
- Goal: a `jurisdictions` table; every table has `jurisdiction_id`; Postgres row-level security uses the request's
  jurisdiction.
- Starting decisions: B1, B2, B5; ARCHITECTURE §7.
- Explore first:
  - Row-level security with SQLAlchemy sessions and RQ workers: how is the variable set safely?
  - Migrating existing projects into a demo jurisdiction.
- Done when: a query without the variable set returns nothing; existing data sits in a demo county.
- Depends on: T0.4
- Decision (2026-11-12, lead default; founders said "move forwards"): standard Postgres RLS with a non-owner app role,
  the jurisdiction set per transaction from the request or the job.
- Plan (lead, 2026-11-12):
  1. **Table `jurisdictions`** (global): id, name, slug (unique, for URLs), state, settings JSONB, adopted_codes JSONB,
     created_at. Migration creates one "Demo County" (slug `demo`) and puts every existing row in it.
     `projects.jurisdiction` (free text) stays as `authority_name` display text for now.
  2. **`jurisdiction_id`** (String(36) FK, NOT NULL, indexed) on every non-global table: projects, versions, files,
     jobs, pages, blocks, documents, sheets, regions, sections, tables, statements, links, facts, findings,
     corrections, llm_calls. Child rows take it from their project when written (one helper; never from the client).
  3. **Roles.** Migrations and backups keep the owner `fyp`. A new login role `fyp_app` (not owner, not superuser,
     no BYPASSRLS; password from env, `fyp_app` in dev) gets SELECT/INSERT/UPDATE/DELETE on all tables and sequences
     (and default privileges for future tables). API and worker connect as `fyp_app` (`DATABASE_URL`); alembic uses
     `MIGRATION_DATABASE_URL` (owner).
  4. **RLS.** On every table with `jurisdiction_id`: `ENABLE` + `FORCE ROW LEVEL SECURITY` and one policy
     `USING (jurisdiction_id = current_setting('app.jurisdiction', true)) WITH CHECK (same)`. No variable → no rows.
     `jurisdictions` itself: readable by `fyp_app`, not writable (root admin comes in T1.4).
  5. **Setting the variable.** A contextvar `current_jurisdiction`; a SQLAlchemy `after_begin` event runs
     `SELECT set_config('app.jurisdiction', :j, true)` (transaction-local, so pooled connections never leak it, and it
     is re-set after each commit). API: a dependency sets it per request; until T1.2/T1.3 it comes from header
     `X-Jurisdiction` (slug) or, only when `DEV_DEFAULT_JURISDICTION` is set in dev.env, that slug — this fallback is
     removed in T1.3. Worker: jobs carry `jurisdiction_id`; `run_*` sets the contextvar before opening a session.
  6. **Checks** (`validation/test26_isolation.py`): catalog check that every table with `jurisdiction_id` has RLS
     enabled+forced and a policy, and that `fyp_app` is not owner/superuser; two jurisdictions with a project each:
     A sees only A, no variable sees nothing, inserting a row for B while set to A fails; the API with header A gets
     404 for B's project and lists only A's. Oaks scores 45/45 and 76/76 through the API (dev default = demo); the
     agents step runs on Oaks; frontend still loads (dev default). Backup first; `restore-check` still passes.
- Outcome (2026-11-12): `jurisdictions` table + "Demo County" (`demo`) holding all existing data; `jurisdiction_id`
  on all 17 tables (`Tenant` mixin) with RLS enabled+forced; app and workers connect as `fyp_app` (no owner, no
  BYPASSRLS), alembic/backups as owner (migration `d4e1a7c93b58`). Variable set per transaction from a contextvar
  (`after_begin`); API takes `X-Jurisdiction` or the dev default; jobs carry the jurisdiction. Shared-object check
  across counties via a `SECURITY DEFINER` yes/no function. Checked: test26 94/94 (no variable → 0 rows in all 17
  tables; cross-county read/write refused; API 404s on every endpoint for another county); scores 45/45, 76/76;
  agents 31 findings as `fyp_app`; restore-check OK. Left: header/dev default removed in T1.3; changing dev.env needs
  containers recreated (RUNNING.md); prod owner needs BYPASSRLS for pg_dump.

### T1.2 Users, passwords, sessions, password reset
- Status: done
- Goal: sign up, log in, log out, reset password; server sessions in an httpOnly cookie.
- Starting decisions: C1, C7, C6 (MFA later).
- Explore first:
  - Library or own code (argon2-cffi)?
  - Login rate limit.
  - Session lifetime.
  - CSRF protection with cookies.
- Done when: the auth flows pass tests; passwords use argon2; reset tokens are hashed and expire.
- Depends on: T1.5
- Decision (2026-11-12, lead default): own small code with `argon2-cffi`; server sessions in Postgres; cookie
  `HttpOnly; SameSite=Lax; Secure` (Secure off only in dev); CSRF = Origin check on every unsafe request.
- Plan (lead, 2026-11-12):
  1. **Tables** (global, no RLS): `users` (id, email unique lower-case, name, password_hash, email_verified_at,
     disabled_at, created_at), `sessions` (id = sha256 of the cookie token, user_id, created_at, last_seen_at,
     expires_at, ip, user_agent), `auth_tokens` (sha256 of token, user_id, purpose `reset`/`verify`, expires_at,
     used_at).
  2. **Endpoints** `/auth/signup` (applicants; staff join by invite in T1.6), `/auth/login`, `/auth/logout`,
     `/auth/me`, `/auth/password/forgot`, `/auth/password/reset`, `/auth/verify`, `/auth/password/change`.
     Passwords: argon2id, min 12 chars, checked against a small common-password list. Errors never say whether an
     email exists; forgot-password always answers 202.
  3. **Sessions:** 32-byte random token in cookie `session`; idle timeout 12 h, absolute 7 days; logout and password
     change/reset end all other sessions. `current_user` dependency (not yet required by the project endpoints;
     T1.3 wires it in).
  4. **Limits:** Redis login limiter, 5 failures per email and 20 per IP per 15 min (429). Reset tokens: random,
     stored hashed, 1 h, single use; verify tokens 48 h. Emails go through the outbox (T1.5).
  5. **Check** (`validation/test28_auth.py`, FastAPI TestClient): every flow incl. wrong password, expired/used
     token, rate limit, cross-origin POST refused, session expiry, hash is argon2id, no token stored in plain.
- Outcome (2026-11-12): `users`, `sessions`, `auth_tokens` (global, migration `a6f3b92d7e14`); `/auth` signup, login,
  logout, me, password forgot/reset/change, verify. argon2id, 12+ chars, common-password list; session cookie
  (HttpOnly, SameSite=Lax, Secure unless dev), only token hashes stored, idle 12 h / absolute 7 days; login limit 5 per
  email and 20 per IP per 15 min (503 if Redis is down). CSRF: unsafe requests with a foreign Origin, or with a session
  cookie and no Origin, get 403. Signup never reveals an existing email (`account_exists` mail); token links are
  scrubbed from sent outbox rows. Checked: test28 144/144 (incl. live mails via the worker), test26, test27, scores,
  restore-check OK. Left: rate limit on signup/forgot (added to T1.3), resend-verification, frontend auth pages (T1.3).

### T1.3 Memberships, roles and the authorization function
- Status: done
- Goal: memberships (user × jurisdiction × role, limits for outside reviewers); `can(user, action, resource)`;
  isolation tests.
- Starting decisions: P5, C3, C4, A11.
- Explore first:
  - The full role × action table.
  - How are outside reviewers limited (per application, per discipline)?
- Done when: every endpoint calls `can`; isolation and role tests pass.
- Depends on: T1.1, T1.2
- Decision (2026-11-12, from the founders' picks): fixed roles with fixed permissions (C4); staff roles reviewer,
  review lead, county admin (C3; intake is a workflow step, not a role); outside reviewers are invited accounts limited
  to given applications and disciplines (A11); platform root per P6 (T1.4).
- Plan (lead, 2026-11-12):
  1. **Table `memberships`** (RLS by jurisdiction): user_id, jurisdiction_id, role (`county_admin`, `review_lead`,
     `reviewer`, `outside_reviewer`), limits JSONB (`{applications: [...], disciplines: [...]}`, outside reviewers
     only), created_at, ended_at. `projects.owner_user_id` (nullable) for applicants (the portal comes in step 3).
  2. **`can(user, action, resource)`** in `backend/app/authz.py`: one table `PERMISSIONS = {role: {action, …}}` plus
     the outside-reviewer limit check and the applicant-owns-it rule. Actions named `<thing>.<verb>` (e.g.
     `project.read`, `project.update`, `file.upload`, `extract.run`, `version.create`, `finding.read`,
     `correction.create`, `member.manage`). No role checks anywhere else.
  3. **Request flow:** `current_user` from the session cookie (T1.2); jurisdiction from the `X-Jurisdiction` slug,
     accepted only if the user has an active membership there (else 404); the contextvar is set from it. Every
     endpoint calls `can` (a dependency per route). `DEV_DEFAULT_JURISDICTION` is removed. A test lists all routes
     from the app and fails if one doesn't call `can` (except `/health`, `/auth/*`).
  4. **Keep dev working:** `scripts/seed_dev.py` creates a demo county admin (email and password from dev.env) with a
     membership in `demo`; the score scripts log in with it. The frontend gets a minimal login page and sends cookies
     (`credentials: "include"`) plus `X-Jurisdiction: demo` until the county route groups arrive in step 3; CORS allows
     credentials for the listed origins.
  5. **Checks** (`validation/test29_authz.py`): role × action matrix (each role allowed exactly its actions); outside
     reviewer sees only its applications/disciplines; a user of county A gets 404 on B with a valid session; no
     session → 401 on every route but health/auth; the every-route test; scores 45/45 and 76/76 through login; the
     frontend loads Oaks after logging in.
- Outcome (2026-11-13): `memberships` (RLS) + `projects.owner_user_id` (migration `b8c4d2e6f913`); `backend/app/authz.py`
  role table and `can()`; every route but `/health` and `/auth/*` has `Depends(need(action))`: no session 401, no county
  400, no role 404, role lacks action 403. Membership lookup sets the county from the slug, then reads under RLS (no
  definer function). Applicant = owns a project in that county (no `project.create` until the portal). Outside reviewers
  limited to `limits.applications` and, for findings, `limits.disciplines`. `DEV_DEFAULT_JURISDICTION` removed;
  `scripts/seed_dev.py` demo admin, `scripts/devlogin.py` for scripts. Signup/forgot limited 5/email, 20/IP per hour
  (same 202). Frontend: `/login`, `/reset-password`, `/verify-email`, logout, 401 → login. Checked: test29 79/79 (incl.
  every-route test), test26 95/95, test27 51/51, test28 157/157, test24 42/42, scores 45/45 and 76/76 via login, agents
  31, tsc + build, headless login → Oaks findings, restore-check OK. Left: `Correction.who` from session (T1.7),
  outside reviewers not discipline-limited on extraction data, resend-verification, stale host-node parts of test20/21.

### T1.4 Platform root and support grants
- Status: done
- Goal: root admin creates jurisdictions and county admins and sees usage; county-granted support windows.
- Starting decisions: P6, B4, C11.
- Explore first: What does the root admin screen need on day one?
- Done when: root can't open applications without an active grant; every grant use is logged.
- Depends on: T1.3
- Outcome (2026-11-13): migration `f6a3d1b8e259`. `users.is_platform_root` set only by `scripts/make_root.py` (fyp_app
  has per-column grants on `users` without it). Global append-only `platform_events` (auth events, root actions;
  failed logins keep only an email hash). `/platform/*` (`need_root`, non-root 404): counties with usage counts only,
  create/update county, invite first admin (only while the county has none), list grants, read events; via 3 narrow
  SECURITY DEFINER functions. `support_grants` (RLS, ≤72 h, grantee must be root); `/support/*` for county admins
  (`support.manage`). Under an active grant a root gets read-only role `support`; every request (GET too, refused ones
  too) writes `support.accessed` to the county's activity; no/expired/revoked grant → same 404. Frontend `/platform` and
  Support access on `/members`. Checked: test32 140/140, test29 84, test30 103, test26 102, test27, test28, test31,
  scores 45/45 + 76/76, tsc + build, headless root → county → admin → grant → read → logged. Left: MFA for roots,
  retention jobs, grant-expiry mail, UI tied to one county (`NEXT_PUBLIC_JURISDICTION`).

### T1.5 Outbox and email
- Status: done
- Goal: an `outbox` table written in the same transaction; the worker sends; email adapter (a log mailer in dev, a
  provider later).
- Starting decisions: J1, J2.
- Explore first:
  - Which provider (SES, Resend, Postmark) later?
  - Templates and translations (A7).
- Done when: a password reset email is sent once, even if the worker restarts mid-way.
- Decision (2026-11-12, lead default): own outbox + a mailer interface; a log mailer in dev; the provider (Resend,
  Postmark or SES) is chosen by the founders before the first real county. English templates only for now (A7 later).
- Plan (lead, 2026-11-12):
  1. **Table `outbox`** (platform table, no RLS; `jurisdiction_id` nullable for reporting): id, kind (`email`, later
     `sse`/`webhook`), payload JSONB, status (`pending`, `sending`, `sent`, `failed`), attempts, next_attempt_at,
     last_error, created_at, sent_at. `outbox.add(session, kind, payload)` only adds the row to the caller's
     transaction (never commits), so nothing is sent for a rolled-back change.
  2. **Sending.** `send_outbox` RQ job: claims due rows with `UPDATE … WHERE id IN (SELECT … FOR UPDATE SKIP LOCKED)`
     → `sending`, sends, marks `sent`; on error backoff (1, 5, 30 min…, max 8 attempts → `failed`). A row stuck in
     `sending` for over 10 min goes back to `pending`. The mailer gets the outbox id as the idempotency key, so a
     resend after a crash is not a second email (log mailer: one file per id; providers: their idempotency header).
  3. **Trigger.** After a commit that added rows, enqueue `send_outbox`; plus a small `scheduler` compose service (a
     loop, every 30 s) that enqueues it, so rows are never stuck. Later tickets add timeouts/due dates to that loop.
  4. **Mailer.** `send(to, subject, text, html, key)`; `MAILER=log` writes `cache/mail/<id>.eml` and logs one line.
     Templates: Jinja2 in `config/email/<name>.txt` + `.html`, with a subject line.
  5. **Check** (`validation/test27_outbox.py`): a rolled-back transaction sends nothing; one row → one email; kill
     the worker between claim and mark (simulate) → after recovery exactly one email file; failed sends back off.
- Outcome (2026-11-12): `outbox` platform table (`e5a2c8d41f69`); `outbox.add` joins the caller's transaction and
  a commit enqueues `send_outbox` (queue `outbox`); claims with SKIP LOCKED, backoff 1 min → 24 h, `failed` after 8,
  stale `sending` (>10 min) recovered; row id = idempotency key. `MAILER=log` writes `cache/mail/<id>.eml`; Jinja2
  templates in `config/email/`. New `scheduler` service (30 s loop, `TASKS` list). Checked: test27 51/51 (rollback
  sends nothing; crash before send and before mark → exactly one mail each; backoff; live: sent in 1 s, scheduler
  pickup 6.5 s); test26 OK; scores unchanged; restore-check OK. Left: real provider (founders pick before the first
  county); a `failed` row needs a manual reset.

### T1.6 Staff invitations
- Status: done
- Goal: a county admin invites staff by email with a role.
- Starting decisions: C8.
- Done when: the invite → set password → membership flow works.
- Depends on: T1.3, T1.5
- Outcome (2026-11-13): `invitations` table (RLS, migration `d9b4f2a61c37`) + `memberships.expires_at`; SECURITY DEFINER
  `invitation_jurisdiction(hash)` gives only the county of a pending token. Admin endpoints `/members` (list, invite,
  resend, revoke, change role/limits, end); `/auth/invite/preview|accept`; `/me/access`. Token sha256, 7 days, single
  use, link scrubbed after send; new email → verified account, existing account must be logged in as that email; all
  bad tokens give one 400. Outside reviewers need applications + disciplines, optional end date. Last county admin
  can't be ended or demoted. 50 invites/county/hour. `member.*` activity events. Frontend `/accept-invite`, `/members`
  (link only for admins). Checked: test31 149/149 (live, real worker), test30 99/99, test29, test26 100/100, test27,
  test28, scores 45/45 + 76/76, tsc + build, headless invite → accept → login. Left: invitation purge job; a county's
  first admin comes from T1.4.

### T1.7 Activity log
- Status: done
- Goal: an append-only `activity` table, written by every state change; read API per application.
- Starting decisions: J3, I10, M4.
- Explore first: Event names and payloads; who reads what.
- Done when: every endpoint that changes data writes activity (enforced by a test).
- Depends on: T1.3

### T1.8 Root two-factor, grant-expiry mail, invitation clean-up
- Status: done
- Goal: close the small gaps left by T1.4 and T1.6 before real counties.
- Decision (2026-11-13, founders): do now; retention of activity/platform_events waits for M4; multi-county UI is T3.1.
- Done when: a root can't reach `/platform` or a support grant without a second factor; county admins get a mail
  before a grant ends; old invitations are removed by the scheduler.
- Depends on: T1.4, T1.5, T1.6
- Outcome (2026-11-13): migration `a1d5c7e93b42`. Roots need a TOTP code (pyotp) per session or every `/platform/*` and
  county route answers 403 `mfa_required`/`mfa_setup_required`; secret Fernet-encrypted (`MFA_SECRET_KEY`), 10
  hashed one-time recovery codes, codes single use, 5 wrong per account / 20 per IP in 15 min → 429; reset only by
  `scripts/make_root.py --reset-mfa`; `/mfa` page. Grant mails: `grant_created` to county admins, `grant_expiring` once
  ≤2 h before the end. Scheduler purges invitations finished >30 days ago via SECURITY DEFINER `purge_invitations`.
  Checked: test33 113/113, test26–32 pass, scores 45/45 + 76/76, tsc + build, headless root MFA flows. Left: MFA key
  rotation, QR image, retention of logs (M4).


## Step 2. Configuration
Done when: a demo county is set up in the app (from a starter template), with no code or file changes.
- Outcome (2026-11-13): append-only `activity` table (RLS forced; `fyp_app` INSERT/SELECT only; trigger refuses
  UPDATE/DELETE/TRUNCATE, owner may DELETE only with `app.purge_activity='on'` for retention/tests; no FKs so the log
  outlives rows; migration `c3e7a9b15d28`). `backend/app/activity.py` `record()` in the same transaction as each change;
  worker writes `system` events (extraction/intake started/finished/failed, agents.run). `GET /projects/{id}/activity`
  (`activity.read`: admin, lead, reviewer). `Correction.who` comes from the session. Auth events not logged (no county;
  platform audit with T1.4). Checked: test30 83/83 (every unsafe route writes its event or is allow-listed), test29 79/79,
  test26 98/98, test27, test28, test24, scores 45/45 + 76/76, agents 31, restore-check OK. Left: retention job (M4),
  activity tab in the UI (T3.7).

### T2.1 Config versions, drafts and publishing
- Status: done
- Goal: `permit_types` and `config_versions` (immutable once published), edited in the app with draft → publish; starter templates in YAML.
- Starting decisions: B3, D2, F8; ARCHITECTURE §4.
- Explore first:
  - The YAML layout per jurisdiction.
  - Validation with JSON Schema.
  - How applications pin versions.
- Done when: loading the demo county's YAML creates versioned config; a change creates a new version.
- Decision (2026-11-13, founders' picks): B3 = core set + email templates, due days, numbering format; D2 = form as
  JSON Schema + UI hints, one renderer; F8 = versions never change once used, an application keeps its version.
- Plan (lead, 2026-11-13, revised after founder feedback: setup happens in the app, not in files):
  1. The database is the source of truth. Tables (tenant, RLS forced): `permit_types` (key unique per county, name,
     active, current_version_id) and `config_versions` (permit_type_id, number, state `draft`/`published`, content
     JSONB {form {schema, ui}, slots [{key, label, kind, required_if (JSONLogic)}], settings}, content_sha256,
     created_by, published_at, published_by, used_at). One draft per permit type at a time. Published versions never
     change (trigger); an application pins the published version it started with (F8).
  2. Edit flow through the API: create permit type → edit its draft (PUT content, validated against JSON Schemas in
     `config/schemas/`, errors with path and message) → preview → publish (draft becomes version n+1, current pointer
     moves; publishing identical content is refused as "no changes"). Discard draft. Every step writes activity.
  3. Who: county admin (new action `config.manage`); platform root may set up a county's config only while the county
     has no admin yet (onboarding, like the first-admin rule in T1.4) or under a support grant marked "setup" — decide in
     build; reviewers/leads/support get `config.read`.
  4. Starter templates: `config/templates/<key>.yaml` in the repo (e.g. `commercial_building`, `house`), maintained by
     us. "Create permit type from template" copies one into a new draft; the county edits from there. Export a permit
     type version as YAML (for backup, sharing between counties, tests). No per-county YAML files.
  5. Screens (admin, Carbon): Settings → Permit types list; permit type page with tabs Slots (table editor: add, order,
     label, kind, required/condition with a simple builder for "field equals value" plus raw JSONLogic), Form (JSON
     editor + live preview once T2.2's renderer exists; JSON only until then), Settings; Versions list with diff;
     Publish button.
  6. `POST /projects` accepts `permit_type` key → pins current published version. Checks `validation/test34_config.py`:
     draft → publish v1; edit → v2, v1 unchanged; published can't change; identical publish refused; invalid content
     refused; template copy; export → import round trip; RLS isolation; roles; pinned project keeps v1.
- Depends on: T1.1
- Outcome (2026-11-13): migration `b2e8f4a61d75`. `permit_types` + `config_versions` (RLS; published rows immutable by
  trigger; one draft per type; `used_at` set once). Draft → publish in the app; identical publish → 409; content checked
  by `config/schemas/permit_type.schema.json` + form-schema meta-check (local `$ref` only) + JSONLogic vars must be form
  fields; own small JSONLogic evaluator (`backend/app/jsonlogic.py`). Templates `config/templates/{commercial_building,
  house}.yaml`; YAML export/import. `POST /projects` with `permit_type` pins the current version. Roles: `config.read`
  (admin, lead, reviewer, support), `config.manage` (admin). Founders' change: the platform root may manage any county's
  config and invite admins at any time (`/platform/counties/{id}/permit-types…`), logged to platform_events and the
  county's activity; applications still need a grant. Frontend Settings → Permit types (slots editor, form/settings
  JSON, versions + diff). Checked: test34 178/178, test26–33, scores 45/45 + 76/76, tsc + build, headless draft →
  v1 → v2 → diff. Left: intake still reads `intake.SLOTS` (T2.3), form renderer (T2.2), root config UI (T3.1).

### T2.2 Form schema format and renderer
- Status: done
- Goal: forms defined in JSON Schema plus UI hints; one Carbon form renderer; server-side validation from the same
  schema.
- Starting decisions: D2.
- Explore first:
  - Existing libraries (react-jsonschema-form with Carbon?) vs our own small renderer.
  - Conditional fields.
- Done when: the commercial form renders and validates on both sides.
- Depends on: T2.1
- Outcome (2026-11-13): own renderer over a narrow JSON Schema subset (string/number/integer/boolean, enum arrays, one
  level of groups; refused: $ref, oneOf/anyOf/allOf, if/then, etc.; safe regex subset) + `ui` (order, sections, widget,
  help, placeholder, labels, `show_if` JSONLogic over earlier fields; hidden = dropped and not required). Rules in
  `backend/app/formschema.py`; `frontend/lib/forms.ts` mirrors them; shared fixture `validation/forms_parity.json` run by
  Python and node. `POST /permit-types/{key}[/versions/{n}]/validate-answers` → {ok, errors[{path,message}]}.
  `FormRenderer.tsx` + live preview in the Form tab. Templates have sections, help and `show_if` follow-ups. Checked:
  test35 194/194, node parity 124, test26–34, scores 45/45 + 76/76, tsc + build, headless preview/show_if/errors.
  Left: answers stored on applications (step 3); a must-be-true consent checkbox; show_if can't read group fields.

### T2.3 Document slots and conditions
- Status: done
- Goal: slots per permit type with JSONLogic conditions on form answers; the completeness agent reads the same rules.
- Starting decisions: D3, D4, D5.
- Explore first: Which conditions do real county checklists need?
- Done when: "geotech report required if new foundation" works in the form and in completeness.
- Depends on: T2.1, T0.9
- Outcome (2026-11-13): `backend/app/slots.py` `slots_for(project)`: pinned version's slots, else the
  `commercial_building` template file (`DEFAULT_TEMPLATE`); `intake.SLOTS` removed (test36 greps for slot lists in code).
  `required_if` via `jsonlogic.py` over `projects.answers` (new, migration `c4d7a9e25b81`) or the form columns, hidden
  fields unanswered. `GET /projects/{id}/slots` (required + plain reason) replaces `/slots`; uploads accept only the
  project's slot keys (422), `multiple: false` refuses a second file (409). Slot fields `help`, `if_missing`
  (blocked/warning). Completeness agent v2 reads `ctx.slots()`. Upload page shows Required + reason. Checked: test36
  84/84 (geotech required iff new foundations, in slots and completeness), Oaks 31 / SGRCG 48 fingerprints identical,
  test19–24 engine, test26–35, scores 45/45 + 76/76, tsc + build. Left: storing applicant answers (step 3).

### T2.4 Commercial building permit config
- Status: done
- Goal: form, slots and settings for a commercial building permit.
- Starting decisions: A2, A3.
- Explore first: Real county forms (2–3 counties) and what they ask.
- Done when: Oaks can be submitted through it.
- Depends on: T2.2, T2.3
- Outcome (2026-11-14): research in `docs/research/commercial_permit_forms.md` (Dallas TX, Riverside County CA, Fairfax
  County VA, plus LA County; source URLs). `commercial_building` template rebuilt: 43 questions in 6 sections, 10 slots
  with `required_if` grounded in the sources (geotech if new foundations, calcs if structural work, special inspection
  statement, energy compliance, shoring, fire protection, trusses, correction response on resubmittal). Only name,
  address, scope required in the starter. test37 104/104: Oaks submitted through it in a throwaway county (answers read
  from Oaks's row at test time, files copied by sha256); every required slot filled except structural calcs, which Oaks
  truly lacks (same `slot_empty` as before). Oaks/SGRCG fingerprints identical; test23, test26–36, scores pass.
  Left: must-be-true consent checkbox; recheck sources for newer editions.
- Follow-up outcome (2026-11-29, local): the regression rerun found that test37 selected applicant drafts named Oaks along with the intended staff-entered fixture. Restrict the fixture lookup to staff-entered, unpinned records and keep the single-match assertion. The rerun passed 104 checks. The test fix is still local.

### T2.5 House permit config
- Status: todo
- Goal: form, slots and settings for a new house or addition.
- Starting decisions: A3, P1.
- Explore first: Real county house forms; Texas foundation requirements.
- Done when: a house set from T0.14 can be submitted through it.
- Depends on: T2.2, T2.3
- Verification note (2026-11-29): a published House form was used to exercise fresh signup, PDF upload, submission, corrections and approval in the local test county. The Tide drawings used in that run are for an apartment building. The T0.14 house dataset and house-specific acceptance case are still needed.
- Sequencing note (2026-11-29): genuine house sets are currently unavailable. Defer T0.14 collection and T2.5 acceptance while independent Phase 1 work continues.

### T2.6 Code library
- Status: done
- Goal: a `code_sections` table seeded with section numbers, titles, our own summaries and key values for IBC 16–18,
  ASCE 7 (seismic, wind) and IRC chapters 3–5, for the editions we need.
- Starting decisions: H1, P11, H6.
- Explore first:
  - Which sections the agents actually need.
  - Which editions (CBC 2016/2019/2022, IBC/IRC 2018/2021).
  - How to write summaries without copying code text.
- Done when: the seed loads; `ctx.code()` returns entries.
- Outcome (2026-11-14): global `code_sections` (app role SELECT only; migration `d6f2a8c41b95`), 608 entries: IBC
  2018/2021, CBC 2016/2019/2022, ASCE 7-10/7-16, IRC 2018/2021 (scope in `docs/research/code_library_scope.md`). YAML in
  `config/code_library/` + schema, idempotent `scripts/load_code_library.py`; rules: summary ≤ 400 chars, our words,
  no ≥ 8-word quotes, no "shall" voice, `source_note` says "not code text". `ctx.code()` returns entry or None,
  `ctx.code_search()`, `codelib.parse_edition`, edition mapping; `GET /code-library…` (`code.read`). Checked: test38
  146/146, test26–37, scores 45/45 + 76/76, agents 31 same fingerprints, restore-check OK.
  **Caveat:** section numbers/titles are from memory, only partly confirmed on public pages (ICC viewer refuses
  automated access); must be checked against licensed text before agents rely on them (list in the scope doc).
  Not seeded: ASCE 7-22, CBC 2013, IBC/IRC 2015; CBC amendments and chapters 19A/22A/11B.

### T2.7 Jurisdiction settings
- Status: done
- Goal: adopted codes with effective dates and amendments; numbering format; due days; branding.
- Starting decisions: H4, H7, D8, I9, B3.
- Done when: the demo county shows its adopted editions; record numbers follow its format.
- Depends on: T2.1, T2.6
- Outcome (2026-11-14): migration `a8c3e5b17d94`. `jurisdiction_settings` (RLS, each save a new immutable version):
  branding (logo, colour with contrast check), adopted codes with effective dates (no overlaps; unseeded edition =
  warning), numbering tokens `{type} {yyyy} {yy} {mm} {seq:N}` with a gap-free `record_counters` row per stem
  (`projects.record_number`, unique per county), due days (business/calendar, holidays), email subject/intro overrides
  (whitelisted placeholders). `adopted_on(date)`; `ctx.application.adopted_codes`; `ctx.code()` without edition uses
  it. `/settings…` (`settings.read`/`settings.manage`) and `/platform/counties/{id}/settings…` (logged). Settings →
  County page; county name/logo in the top bar. Demo county: generic settings (CBC 2019 → CBC 2022 from 2023-01-01,
  `BLD-{yyyy}-{seq:5}`) and `commercial_building` published. Checked: test39 237/237 (parallel numbering), test26–38,
  scores 45/45 + 76/76, Oaks/SGRCG fingerprints identical, tsc + build, headless. Left: due days unused until step 5–6;
  county timezone; root settings screen (T3.1).


## Step 3. Applicant portal
Done when: an applicant submits Oaks and a house set, and they reach "processing".

### T3.1 Portal shell and county landing page
- Status: done
- Goal: `/[county]`: the county's permit types, each with a "what you'll need" list, and a start button.
- Starting decisions: B2, K2, K3, A8.
- Done when: the landing page works on desktop and phone.
- Depends on: T2.4
- Outcome (2026-11-14, with T3.2): county from the URL (`/[county]`) or the user's roles (`GET /me/counties`, switcher
  in the top bar); `NEXT_PUBLIC_JURISDICTION` removed; root reaches config via `/platform/counties/<id>/…`. Public
  landing page (no login): branding, active published permit types with description, form sections and "What you'll
  need" (Required / If it applies + reason / Optional), Start. Public API `/public/counties/{slug}…` (GET only, per-IP
  rate limit, same 404 for unknown/empty county, no application data). Staff pages in `app/(staff)`, auth pages in
  `app/(auth)`; reserved slugs refused. Built with the impeccable skill + DESIGN.md (phone and desktop checked).
  Checked: test40 97/97, test26–35, tsc + build, headless desktop/390px.

### T3.2 Applicant sign-up and login screens
- Status: done
- Goal: sign up, log in, reset password screens; login is asked only on "Start".
- Starting decisions: C1, C8.
- Depends on: T1.2
- Outcome (2026-11-14): `/[county]/login` (log in, create account with live password rules, forgot password); sign-up
  grants no role; mail links carry the county back; `/[county]/apply/[key]` needs a session (placeholder until T3.3).
  See T3.1 Outcome for checks.

### T3.3 Application wizard and drafts
- Status: done
- Goal: a step-by-step wizard from the form schema; auto-saved drafts; review page.
- Starting decisions: D2, D7.
- Explore first: Steps vs one long page (GovWell uses one page plus review).
- Depends on: T2.2, T3.2
- Outcome (2026-11-15): steps, one per form section, then a review (a long form on a phone is easier in steps; the review gives the
  one-page view). `projects.state` (`draft` | `in_review`; existing rows `in_review`), `updated_at`, `draft_step` (migration `b5f9c2d84e17`).
  `backend/app/applications.py`: `/portal/{county}/applications` start (pinned to the published version, 20 a day per user), read, PATCH
  autosave (merges, saves even with errors and returns them), DELETE (drafts only), `GET /portal/applications` across counties. Owner only;
  someone else's is 404. Drafts are hidden from staff, support and outside reviewers (`authz.can`, `project_filter`) and cannot be extracted.
  UI: `/[county]/apply/[key]` starts a draft or offers to continue one; `/[county]/applications/[id]/edit` is the wizard (Carbon vertical
  progress, a step count on phones, autosave 0.8 s after typing with a Saved/Not saved status, problems shown on visited steps, review with
  Edit links and the documents list; Submit is disabled until T3.6); "Your applications" on the county page. Checks: test41 (33), test29,
  test30; tsc, build, a headless run at 1400px and 390px.

### T3.4 Uploads
- Status: done
- Goal: upload per slot straight to storage (signed URLs), for large PDFs; progress; replace or remove.
- Starting decisions: D5, K6, T0.3. No virus scan yet (D11).
- Explore first: Resumable uploads for 100+ MB? Page and size limits.
- Done when: a 120 MB set uploads reliably.
- Depends on: T3.3
- Outcome (2026-11-15): `POST /projects/{id}/uploads` gives a signed PUT URL (1 h) and a file row `uploading` at `incoming/<id>`;
  the browser PUTs the file with progress (XHR), then `POST /files/{id}/complete` (409 if the bytes are missing or the size
  differs) queues the intake job. The worker hashes it, checks it, files it under `files/<sha256>` and deletes the incoming copy;
  a blocked file's bytes are deleted. Abandoned uploads (24 h) are purged by the scheduler. Storage now refuses unsigned requests
  (`config/storage/s3.dev.json`, dev keys only). Resumable: not needed now; one PUT up to the size limit, retry by resending
  (a 120 MB set took about 1 s locally, 5 s from the browser). S3 multipart later if real users on slow links need it.
  UI: a Documents step in the application form, one row per slot, add, replace, remove, drop, state per file.
  Checks: test42 (26), test41, test30, test29, e2e wizard with a 120 MB file at desktop and 390 px.
- Follow-up outcome (2026-11-29, `63d2253`): the production frontend blocked signed PUTs because its connection policy omitted the public storage origin. Added the configured origin to `connect-src` and verified in laptop Chrome that the original 117 MB, 157-page Tide PDF uploaded, passed intake with a bookmark warning, and submitted as HOU-26-0006.

### T3.5 Contacts
- Status: dropped (2026-11-15). C9 decided: only the submitting user. Status emails go to the applicant's account email.
- Goal: contacts with roles on each application; contacts get emails.
- Starting decisions: P8, C9.
- Depends on: T3.3

### T3.6 Submit: certification, record number, states
- Status: done
- Goal: a certification checkbox with typed name, time and IP; a record number; the state machine (draft → submitted
  → processing…).
- Starting decisions: D8, D10, P3.
- Explore first:
  - State machine implementation and allowed transitions.
  - Numbering under concurrent submits.
- Done when: submit creates v1, a number and the "submitted" activity, and starts processing.
- Depends on: T3.4, T1.7
- Outcome (2026-11-16): `app/states.py` (allowed moves); `POST .../submit` locks the draft, checks answers and files, stores the typed-name
  certification (name, time, IP), issues the county record number, freezes the version, queues extraction. Worker moves processing → intake.
  UI: certify screen and submitted screen. Checks: test43; tsc.

### T3.7 My applications and the application page
- Status: done
- Goal: a list with status and whose turn; an application page with Details, Files (by version), Comments, Activity
  and Contacts tabs.
- Starting decisions: A6, A8.
- Depends on: T3.6
- Outcome (2026-11-18): `/[county]/applications` lists the applicant's applications with a status tag and whose turn (`states.turn`: applicant,
  county or none). `/[county]/applications/[id]` shows the record number, status and turn, then Details (answers by section and the
  certification), Files (by version) and Activity (`GET .../activity`: only the applicant's own steps; no IP, no hashes; the submitted and
  processing moves are folded into the submit line). A draft goes to the form. Comments and Contacts tabs wait for step 7 and are not shown
  (T3.5 dropped). A6 and A8 are still open; this follows the recommended answers (applicant pages work on phones). Checks: test43 (33),
  test41, test30; tsc; headless run at 1280 and 390 px.

### T3.8 Staff-created applications
- Status: done
- Goal: staff create an application for an applicant (no account needed); the applicant can claim it by email later.
- Starting decisions: A9, D1.
- Depends on: T3.6, T3.5
- Outcome (2026-11-18): staff use the existing New project form (it already makes an application with a pinned permit type, record number
  and files) and now add the applicant's name and email (`projects.applicant_name`, `applicant_email`; migration `d4f8b2e61a73`; `ProjectNew`
  keeps them out of the form columns). `app/applications.py: claim`: when an account with that **verified** email lists its applications
  or opens the link, the application becomes theirs (`owner_user_id`), once, logged as `application.claimed`. Before that it is nobody's
  (404 for others). Not built then: staff filling the permit form field by field on the applicant's behalf and staff certification (see the gap analysis below; both built later on 2026-11-18). Checks: test44 (19), test43, test41, test30, test26,
  test29, test36. Removed my T3.6 browser-test leftovers from the demo county (they broke test36).
- **Gap analysis (2026-11-18).** A staff-made application was made with the older project form (name, address, engineer...) and no answers, so it had none of the permit type's questions: its Details were empty and the documents it needed followed the old form columns instead of the type's rules. And nobody certified it: an applicant's own submit stores a certification (statement, typed name, time, address, D10), but an application staff enter for someone has none, so a county could approve an application with no record that the applicant stood behind it. Design: **New project** offers the county's open permit types; choosing one shows the same form the applicant would see (`FormRenderer`, same rules), checked before sending and again by the server, and the answers are stored with the pinned version; for an application entered for someone, a **Certification** section records **how** (signed paper, email, phone, at the counter, other), **when** (not in the future) and a note, stored with who entered it and the statement the applicant certified (`certification.by = staff`); an application entered for someone with no certification gets an intake **warning** rather than a block (a county may certify later or by other means). `GET /new-application/{key}` gives staff the published form and documents. Done when tests show the answers stored and pinned, the certification kept with who/how/when, bad dates and methods refused, and the intake warning present only when it should be.
- **Gap closed (2026-11-18):** `GET /new-application/{key}`, `POST /projects` takes `answers` and `certification` (`StaffCertification`), `main.staff_certification`, the intake warning `no_certification`; the New project page (permit type select, the form, the Certification section; accessibility scan clean). test74 (18 checks). Still not built: staff-side partial save of a half-filled form (an application is created in one go), and staff submitting on behalf with the applicant's later e-signature.
### T3.9 Translation file
- Status: partly done (applicant side done; staff side not)
- Goal: all screen text through one translation function (English only for now).
- Starting decisions: A7.
- Explore first: Next.js i18n options with the app router.
- Done when: no screen text is written straight into components (checked by a lint rule).
- Outcome (2026-11-18, partly): the mechanism is in: `lib/i18n.ts` (`t(key, vars)`, `{name}` placeholders, a missing key shows itself, `setLocale` ready for a second language), the English list `lib/messages/en.ts`
  (one flat key to text map; a new language is a file with the same keys), and **`npm run check:text`** (`scripts/check-text.cjs`, built on the TypeScript parser): it fails when a screen listed in
  `scripts/text-scope.json` has words written between tags, in a text prop (title, placeholder, aria-label, alt, label...), or a sentence in a `.ts` helper; `// text-ok: why` excuses a line. Converted so far:
  the applicant's "Your applications" page, `lib/applicant.ts` (whose-turn lines and the history sentences) and the status words (`STATE_WORD`). Next.js i18n routing was not needed: with English only there is no locale
  in the address; when Spanish arrives the locale comes from the county's setting or the person's choice and `setLocale` is called once. **Not done**: the other portal and staff screens (the bulk of the text), which
  must be converted file by file and added to the scope list; until then the "no text in components" rule holds only for the listed files. Checks: tsc; check:text (and a probe that it fails on raw text).

## Step 4. Intake
Done when: the accept/return loop works on Oaks and a house set.
- Update (2026-11-18): every applicant screen now goes through `t()`: the county page, apply start page, login/signup, the portal frame, the application detail tabs and the draft form (nine files in `check:text` scope; the screens checked in a browser, no raw keys shown). The file uploads, form renderer and the needs list are converted too (twelve files in scope). **Not converted on purpose:** the form's validation messages in `lib/forms.ts`, which are a line-for-line port of the server's English messages (parity test, `validation/test35_forms.py`): they follow when the server's messages are translated. The sign-in pages (staff login, accept invitation, reset password, verify email) and the shared pieces (status tags, load errors, dialog, skip link) are converted too: nineteen files in scope. **Still to convert: the staff workspace, about 1,000 spots in 40 files** (settings, members, comments, viewer, platform, reports...) and `STAFF_STATE`. Everything an applicant can see is in `t()`; the staff side can wait until Spanish is wanted there (founders: A7 says English only for now). Spanish itself is not started.

### T4.1 Processing and live progress
- Status: done
- Goal: submit triggers extraction for the version; progress shows live through server-sent events; the state moves
  to intake when done.
- Starting decisions: E3, E7, E8, K8.
- Explore first: SSE through Next.js and FastAPI; reconnects.
- Depends on: T3.6, T0.4, T1.5
- Outcome (2026-11-18): submit already queued extraction and the worker moved processing → intake (T3.6). New: `app/progress.py`, server-sent
  events, one stream per application: `GET /projects/{id}/progress` (staff: every job with step and progress) and
  `GET /portal/{county}/applications/{id}/progress` (applicant: state and a percentage, no step names, no error text). A connection starts
  with the current state, sends only changes, sends a keep-alive every 15 quiet seconds, ends with `event: end` when nothing runs
  (or after 30 min), and holds no database session between checks. The browser streams direct to the API (cookies; `?jurisdiction=`
  names the county because a stream cannot send headers; Next.js is not in the path). `lib/live.ts` reconnects by itself and falls back
  to 2 s polling if the stream cannot open. The staff screens use it instead of the 1.5 s poll; the applicant's application page shows
  "Checking your documents: n%" and flips to "Being checked" with no reload. Not built: the retry button and partial results screen
  (E7) and alerts (L4). Checks: test45 (16), test29, test43; tsc; a browser run (stream seen in the API log, bar 0 → 40 % → intake).
- **Gap analysis (2026-11-18), a failed run is a dead end.** What happens today when extraction fails (a model error, a timeout, a bad page): the job is marked failed with its error, the finished steps keep their results (each step replaces only its own rows), but the application stays at **processing** for good. The applicant is told to contact the county. Staff see nothing in their list (it looks like any application), must open the application, find the Setup page and press Re-run on one step at a time, in the right order, hoping the later steps still have what they need. There is no single "carry on" action, and no sign in the list that something is stuck. Who should retry: **staff, not the applicant** (a retry spends model calls, G3, and an applicant must not be able to loop it). Design: `POST /projects/{id}/retry` (staff, `extract.run`) starts a new job with exactly the steps that did not finish (the failed one and the rest, with `pages` first if its pages are missing), refuses while a run is queued or running or when nothing failed, and logs `extraction.retried`; the staff list marks such applications **Processing failed**; the Setup page and the project's Overview show a **partial results** notice (which steps finished with what they found, which one stopped and why) with a **Retry from here** button; the applicant's message says the county can see it and will retry, and that they need do nothing. Done when tests show the retry runs only the unfinished steps, a successful retry moves the application on to intake, refusals, the list flag, and a browser check of the notice.
- **Gap closed (2026-11-18):** `POST /projects/{id}/retry` (staff, `extract.run`; `jobs.unfinished_steps`) starts a run with exactly the steps the newest failed run did not finish, refuses (409) while a run is queued or running, when nothing failed, or when every step has a result, and logs `extraction.retried` with the run it follows and why that one failed; the staff list gets `processing_failed` and shows a red **Processing failed** tag on applications stuck at submitted or processing; **`ProcessingNotice`** on every project page shows the partial results (which steps finished, which stopped and why, "N of M finished and kept") with **Retry from here** for people who may run extraction; the applicant is told the county can see it and will retry. **Also found and fixed:** the staff screens knew only four of the six extraction steps (`facts` and `agents` were missing), so a failure there showed nothing and those steps could not be re-run from Setup. Browser-checked on a seeded failed run (notice text, 0 accessibility violations). test75 (21 checks), test30, test29.
### T4.2 Intake screen
- Status: done
- Goal: staff see the completeness result and accept the submission into review, or return it with a message.
- Starting decisions: D9, D13 (open: county submission standards; decide here).
- Depends on: T4.1, T0.9
- Outcome (2026-11-18): `POST /projects/{id}/intake/accept` (intake → in_review) and `/intake/return` (intake → returned, message 1–1000
  characters kept in the `application.state_changed` row). New action `intake.decide` (county staff only; applicants, outside reviewers
  and support are refused). Anything not at intake is 409. Staff: an **Intake** page (side nav, with a badge while an application waits)
  lists the required documents received or missing, the file checks, the completeness and sheet-index findings (open on the sheet), and
  the decision (accept, or return with a message); the project list has a Status column. Applicant: a yellow "The county returned your
  application" notice with the message, and it is their turn. D13 (county standards): the existing file checks (size, text layer,
  bookmarks, seals) are what shows; a per-county list of standards is still to do (T5.x/phase 2). The applicant's fix-and-resubmit is
  step 8 (the returned state waits for it). The applicant history now says "you" only for the applicant's own actions.
  Checks: test46 (19), test29 (91, table updated), test43; tsc; a browser run (staff return, applicant reads it).

### T4.3 Applicant notifications for intake
- Status: done
- Goal: emails for submitted, returned and accepted.
- Starting decisions: J2.
- Depends on: T4.2, T1.5
- Outcome (2026-11-18): `app/notify.py: applicant(...)` queues an outbox email in the same transaction as the change: **received** (at submit),
  **returned** (carries the county's message in the body) and **accepted into review**, to the owner's account email (or the applicant
  email staff typed, for an application nobody has claimed; nobody to write to = nothing queued). Templates `application_submitted|returned|accepted`
  (txt + html, `config/email/`). They are in `mailer.OVERRIDABLE`, so a county can reword the subject and add an intro in County settings
  (placeholders: county, name, record_number, permit_type); the body is ours and the message is escaped in the html. Checks: test46 (27),
  test39 (237), test43. `test27_outbox` fails on its mail-file check without this change too (stack mail folder); not looked into.

## Step 5. Runner and templates
Done when: Oaks runs through a template to reviewer tasks.

### T5.1 Workflow runner
- Status: done
- Goal: `workflow_runs` and `step_runs`; machine steps on RQ, safe to retry; a run starts when extraction finishes.
- Starting decisions: F6, F8, F9, P12; ARCHITECTURE §8.
- Explore first:
  - The template JSON format (shared with phase 2's builder).
  - Retries and failure states.
  - Parallel steps.
- Done when: a crashed worker mid-run resumes without duplicate findings.
- Depends on: T0.5, T4.1
- Outcome (2026-11-18): `app/workflow.py`; tables `workflow_runs` (keeps a snapshot of the template graph, F8; one `running` run per version, a partial
  unique index) and `step_runs` (migration `e1a7c3f95d28`); `findings.step_run_id`. **Template format**: `config/workflows/<key>.json`
  `{key, name, description, nodes:[{id, type: agent|human, agent?, queue?, title?}], edges:[{from, to}]}`, validated (no loop, known agents,
  human steps have a queue, at most 100 steps); shipped: `one_reviewer` (the six agents in parallel, then one human step). A node starts when
  everything before it is done. **Machine steps** are RQ jobs on a new `workflow` queue (`run_step`): the job claims the row under a lock and
  does nothing unless the step is `queued`, so a job delivered twice (or three times at once) runs once; the agent replaces its own findings for the
  version in one transaction (`jobs.run_agent`, split out of the extraction job's agents step, which uses it too), so a rerun leaves no duplicates;
  a failure is tried up to 3 times, then the step and run are `failed` and the person's step stays pending until someone retries.
  **Human steps** go `waiting` and finish with `POST .../workflow/steps/{id}/complete` (T5.2 adds tasks, queues and assignment on top).
  **Crash recovery**: the scheduler's `workflow.recover_stale` puts back a step `running` over 15 min (worker died) or `queued` over 5 min (job
  lost), per county. **Starting (F9)**: accepting at intake starts a run on the newest version; `POST /projects/{id}/workflow/run` cancels the running
  run and starts another ("run again"; only while in review). Endpoints: `GET /projects/{id}/workflow`, run, complete, retry; actions
  `workflow.read` (staff, support) and `workflow.run` (staff). Activity: workflow.started, step_finished, step_completed, step_failed, step_retried,
  done, failed, cancelled. Staff UI: a Review workflow panel on Files and processing (steps with state, Mark done, Try again, Run again).
  The ticket said a run starts when extraction finishes: extraction still runs the agents itself at submit (the intake checks need their findings),
  and the run starts at accept, when the review begins. Worker and scheduler containers recreated (compose now lists the `workflow` queue).
  Checks: test47 (57: templates, start/run again, double delivery, crash and resume, failure and retry, template change, who), test26 (27 tenant
  tables), test29 (91), test30 (139, five new routes), test46, test19; tsc; a browser run with the real worker (six checks done, person's step, finished).

### T5.2 Human tasks and queues
- Status: done
- Goal: human steps create tasks in discipline queues; queue membership; lead assigns or reviewers pick.
- Starting decisions: F4, I12, I13.
- Depends on: T5.1, T1.3
- Outcome (2026-11-18): `app/tasks.py`; a task is a waiting human step (`step_runs`) in a discipline queue (the queue named by the template's human
  node). Tables: `queue_members` (migration `f2b8d4a60e91`; county table, row-level security) and `step_runs.assignee_user_id`, `assigned_at`.
  A queue with no members is open to all county staff (a county that has not set queues up still works); with members it is closed to others.
  Reviewer: `claim` (members only, once, 409 if someone has it), `release` own. Lead or admin: `assign` (only staff in the queue), `release` any,
  set queue members (`PUT /queues/{queue}/members`; staff only; known queues only). Completing: the assignee, a lead or admin, or a member of
  the queue while it is unassigned (which takes it); otherwise 403. `GET /tasks` (filters mine, queue, unassigned; a lead sees every queue, others
  the queues they can take work from), `GET /queues` (members, open task count). Actions: `task.read`, `task.claim` (all staff), `task.assign`,
  `queue.manage` (county admin and review lead). Log: task.claimed, assigned, released, queue.members_changed. UI: the workflow panel shows who has a
  task with Take it, Put back, Assign to… (leads) and Mark done; the queue screen is T5.5 and the queue members screen is T5.3. I13 (two people on one
  application): each works on their own task; the version check on edits comes with comments (step 6). Checks: test48 (34), test29 (91), test30 (147),
  test26 (28 tenant tables), test47; tsc.

### T5.3 Templates and template settings
- Status: done
- Goal: 3 templates (one reviewer; structural + geotech queues; house quick review); county admin turns agents on or
  off and sets queues and due days.
- Starting decisions: P12, F10; AGENTS.md §6.
- Explore first: What do real county teams look like? Use any reviewer interviews (N7).
- Depends on: T5.1, T5.2
- Outcome (2026-11-18): three starter workflows in `config/workflows/`: `one_reviewer` (six checks, then one reviewer), `structural_geotech` (checks, then a
  structural review and a geotechnical review in parallel, then the lead releases; queues structural, geotech, lead), `house_quick` (completeness, seals,
  sheet index, drawings against reports, then one reviewer; the planned `house_foundation` and `code_residential` agents do not exist yet, so they are not in it).
  A county's choices live in the permit type's configuration, `settings.workflow` = `{template?, agents?: {id: false}, queues?: {step id: queue}}`, so they are
  versioned, published and pinned to applications with the rest of the configuration (F8). `workflow.effective` applies them (an agent off removes its step and edges;
  a person's step can move queue); `configcontent.check` refuses a setting that cannot make a runnable workflow, with its path. `workflow.start` uses the pinned
  version's setting unless a template is named by hand. `GET /workflow-templates`. UI: a **Review workflow** tab in the permit type editor (template, a check on/off,
  a queue per person's step; only differences are saved) and a **Queues** page (staff in each queue; `GET /queue-staff`; link in the top bar for people who may manage
  queues). Due days: the county settings already hold them (T2.7); T5.4 uses them. Checks: test49 (31), test48 (35), test34 (180), test29, test47; tsc; browser runs of both screens.

### T5.4 Scheduler: due dates and timeouts
- Status: done
- Goal: due dates on tasks (working days); overdue marking; stuck steps retried or failed.
- Starting decisions: I9.
- Depends on: T5.2
- Outcome (2026-11-18): `step_runs.due_on` and `overdue_noted_at` (migration `a3c5e7f91b24`). When a person's step starts waiting, `workflow.due_on` sets its date
  from the county's `due_days` (T2.7): the permit type's own setting, else the county default, for the round the version starts (version 1 = `first_review`, later
  ones `resubmittal`); business days skip weekends and the county's holidays; no days set for the round = no date. The date is fixed then (changing settings later does
  not move it). Checks never get a date. The task list is sorted by due date (undated last) and carries `due_on` and `overdue`; the workflow shows them too (a red Overdue
  tag and "due <date>"). Scheduler: `workflow.mark_overdue` writes `task.overdue` once per task (with queue, assignee and date) for waiting tasks past their date, every
  30 s, per county; `workflow.recover_stale` (T5.1) is the timeout for stuck machine steps. Not built: reminders and emails about overdue tasks (J2 does not list
  them; a later notification ticket hangs on `task.overdue`), and county time zones (dates use UTC; the date alone is shown as is). Checks: test50 (17), test47, test48,
  test29, test26; tsc.
- **Gap analysis (2026-11-18), the system knows a task is late and tells no one.** `task.overdue` is written once per task, and the task list shows a red tag, but only to someone who opens it; a reviewer who is away, or a lead who does not check, finds out when the applicant calls. J2 ("too many emails get ignored") recommends a short list of events and includes "assigned to me", which does not exist for staff either. Design, kept small on purpose: **four staff emails**, each on the existing outbox, wording the county can change (`task_assigned`, `task_due_soon`, `task_overdue`) and one digest for leads: (1) *assigned to you*, when someone else gives you a task; (2) *due soon*, once, when a waiting task is due today or tomorrow; (3) *overdue*, once, when it becomes overdue (the same moment `task.overdue` is written, so no repeats); (4) *overdue digest*, one email a day to the county admins and review leads while any task is overdue, listing them. **Who**: the person who has the task; if unassigned, the queue's members; if the queue is open to all staff, only the leads (they should hand it out), so an open queue never mails everyone. **Control**: a `notifications` part of the county settings with an on/off for each (all on by default), shown as checkboxes on the Emails tab, because a county that does not want reminders must be able to say so. Counts only in the log: each notice is an activity event (`task.due_soon`, `task.digest`; `task.overdue` exists) which also prevents repeats. Not in scope: time zones (dates are UTC, as the due dates are), SMS or chat, per-person preferences. Done when tests show each email goes to the right people once, none when switched off, nothing for a finished or not-yet-due task, and the settings are checked and shown.
- **Gap closed (2026-11-18):** `app/reminders.py`: `task_assigned` (when someone else gives you a task), `task_due_soon` (due today or tomorrow, once per task), `task_overdue` (once, in the same pass as `task.overdue`, `workflow.mark_overdue`) and a daily `overdue_digest` to the county admins and review leads (after `DIGEST_HOUR_UTC`, 13, once a day while any task is overdue, up to 15 listed); recipients are the assignee, else the queue's members, else (an open queue) only the leads; the county can switch each off (`notifications` in the county settings, checkboxes on the Emails tab, accessibility scan clean) and reword the first three; each notice is an activity event, which also stops repeats; scheduler tasks `reminders.notify_due_soon` and `reminders.send_digests`. test76 (32 checks), test50, test48, test39, test30, test29, test47 re-run.
### T5.5 Staff queue ("my work")
- Status: done
- Goal: a queue screen by status, discipline, due date, assignee and priority.
- Starting decisions: J4, I14.
- Depends on: T5.2
- Outcome (2026-11-18): `/queue` ("My work", in the top bar for staff): the open tasks as a table (application with record number and address, task and queue, due date
  with an Overdue tag, who has it, actions), filtered by Mine / Unassigned / All, queue and Overdue only, with counts; refreshes every 20 s (J4: the queue is the signal,
  no bell yet). Take it, Put back, Open; leads also flag an application expedited. Priority (I14): `projects.priority` normal | expedited (migration `b4d6f8a02c35`),
  `POST /projects/{id}/priority` (lead or admin; logged `project.priority_changed`; a paid expedite is the county's own policy, only recorded); expedited applications sort first,
  then by due date, and show an Expedited tag in the project list. "By status": this screen lists open tasks; finished tasks live in each application's activity and workflow.
  Checks: test48 (43), test30 (149), test29, test26; tsc; a browser run (accept at intake, the real worker's checks, take the task on My work).

## Step 6. Review workspace
Done when: one full round on Oaks.

### T6.1 Review workspace
- Status: done
- Goal: the staff application view: findings list, viewer with boxes, sheets, references, values and compare (moved
  from `projects/[id]`), scoped to the reviewer's task.
- Starting decisions: K9 (open: viewer; decide here).
- Explore first: What from the 2026-11-07 critique still applies?
- Depends on: T0.10, T5.2
- Outcome (2026-11-18): the workspace itself (`projects/[id]`: Findings, Sheets, References, Notes, Reports, Design values, Compare, with the page viewer and boxes) already existed from the Carbon work; since then it gained
  Intake, Comments, Versions and the Files and processing panels (workflow, code editions). New here: a **task bar** at the top of the workspace (`components/TaskBar.tsx`) shows the reviewer's task on this
  application (what it is, its queue and due date, Overdue) with Take it, Put back and Mark my review done, so a reviewer who opens an application from My work works in the context of their task. K9 (viewer): kept as it is
  (page images with boxes drawn on top; K9's tiles, pdf.js and commercial SDK options stay open for phase 2). The 2026-11-07 critique was not re-read; nothing in it was acted on here.

### T6.2 Decisions on findings
- Status: done
- Goal: confirm, edit or dismiss with a reason; stored with who and when; replaces localStorage ticks.
- Starting decisions: F2, I10.
- Depends on: T6.1
- Outcome (2026-11-18): `app/decisions.py`, table `finding_decisions` (migration `c5e7a9b13d46`): every decision is a new row (confirmed, edited with the new sentence, dismissed with a reason of a few
  words, reopened) with who, when, the reason and the agent's sentence of the time. **Append-only** like the activity log (the app role has INSERT and SELECT, a trigger refuses the rest); no foreign
  keys, so a decision outlives a finding the agent rewrites; the finding is named by agent and fingerprint. The newest row is the current decision; `findings.status` follows it (suggested, confirmed,
  edited, dismissed) and `jobs.run_agent` puts it back when an agent runs again, so a rerun never loses a decision (F9). The agent's own sentence is never changed. `POST /findings/{id}/decision`
  (action `finding.decide`: county staff who review; 422 without a reason or sentence, 409 for the same decision again or reopening an undecided finding), `GET /findings/{id}/decisions` (history,
  oldest first, an outside reviewer only for the disciplines given); `GET /projects/{id}/findings` carries `decision`. Log: `finding.decided`. UI: on the Findings page the checkbox now confirms a
  finding (and reopens it), with Edit wording and Dismiss dialogs; a decided row says who, when and why (and shows the edited wording with the checker's own sentence); the tick counts and Checked view
  follow the stored decisions. Ticks on sheets, notes, references and values stay in the browser (they are not findings). Checks: test51 (31), test29 (91), test30 (151), test26 (29 tenant tables);
  tsc; a browser run (edit, reopen, dismiss).

### T6.3 Comments and internal notes
- Status: done
- Goal: a comment from a finding with one click (code ref and evidence carried); hand-written comments; internal
  notes.
- Starting decisions: I1, I11, H8.
- Depends on: T6.2
- Outcome (2026-11-18): `app/comments.py`; tables `comments` and `comment_revisions` (migration `d6f8b0c24e57`). A **comment** is for the applicant (sent when the round is released, T6.5); a **note** is
  staff only. The database itself refuses a note that has a finding or a release date (`ck_comments_note_stays_internal`), and the applicant has no route to comments (test52 checks their
  application, history and list never carry the text or the events). **From a finding** (I1, "Make comment" on the Findings page): the finding's wording (the person's edited wording when there is one),
  its agent, fingerprint, code reference and evidence come along (H8: a code finding keeps its cited section); one per finding per round (409), a dismissed finding is refused. Hand-written comments and
  notes need no finding. **Edits (I13)**: a save names the `row_version` it read; a stale save is 409 "Someone changed this comment" and overwrites nothing; only the author or a lead may edit or
  withdraw, only before release; every wording is kept in `comment_revisions` (append-only, with who and when). `round` is the version number until T6.5 adds rounds. Routes: GET|POST
  `/projects/{id}/comments`, PATCH|DELETE `/comments/{id}`, GET `/comments/{id}/revisions`; actions `comment.read` (staff, support), `comment.write` (staff). The log has comment.created, edited and
  withdrawn, with lengths, never the text. UI: **Comments** in the project's side nav (write a comment or note; two lists; Edit with the conflict message, Withdraw, History, Show on the sheet) and
  Make comment / Comment drafted on each finding. Checks: test52 (38), test29 (91), test30 (157), test26 (31 tenant tables); tsc; a browser run.

### T6.4 Markup on the viewer
- Status: done
- Goal: draw a box or pin and attach a comment.
- Starting decisions: I3.
- Depends on: T6.3
- Decision (2026-11-18, taking the recommendation, I3): boxes and pins with a comment on our own viewer first; clouds, arrows and measuring to scale later.
- Outcome (2026-11-18): `POST /projects/{id}/comments` takes a `markup` = `{page_id, box}`: the corners in any order; a box past the sheet's edge is cut to the sheet, one entirely outside is 422; a pin
  (a box with no size) becomes a 20-point box round the point; the page must be a page of the application's newest version (409 otherwise) and the comment cannot also come from a finding (422). It is stored as the
  comment's evidence (`source` and `role` "markup"), so it follows the comment into the corrections report (the picture is cut from the marked box), carry-over and the applicant's view. Works for comments and
  internal notes. UI: a **Mark up** button in the viewer's toolbar (staff who may write comments, application in review): drag a box or click a spot, a dialog takes the wording and the kind; marks show on the
  sheet (solid for comments, dashed for notes, the wording on hover). Checks: test52 (47: markup cases). The viewer interaction itself was type-checked but not run in a browser (the test application has no extracted
  page images); try it on a real set before relying on it.

### T6.5 Rounds and release
- Status: done
- Goal: the applicant sees comments only when the lead releases the round; state → corrections_sent.
- Starting decisions: I4, P4.
- Depends on: T6.3
- Outcome (2026-11-18): `app/rounds.py`; table `rounds` (migration `e8a0c2d46f19`): one row per released round (version, round number = the version number until resubmission, who, when, how many comments). **Release**
  (`POST /projects/{id}/rounds/release`, action `round.release`: county admin and review lead): the round's unsent, unwithdrawn comments get `released_at` (a note never), the application moves
  in_review → corrections_sent, the applicant is emailed (`application_corrections`, a county can reword its subject and intro), `round.released` is logged. Refused: not in review (409), already released (409), a
  person's step of the workflow still open (409 naming it; `force` releases anyway and cancels the open steps), nothing to send (422). After release no new comments (409) and no edits. `GET /projects/{id}/rounds/open`
  says what a release would do (ready count, open steps). **The applicant** reads released comments only: `GET /portal/{county}/applications/{id}/comments` returns round, wording, where (sheet or page), quote and
  code section, with no author, no ids and no notes (test53 pins the exact keys); the application page opens on a Comments tab when it is the applicant's turn. UI: Release round panel and dialog on the Comments page.
  Checks: test53 (26), test52 (38), test29 (91), test30 (159), test26 (32 tenant tables); tsc; a browser run (staff release, applicant reads).

### T6.6 Correcting extracted data in the UI
- Status: done
- Goal: reviewers fix misread values in place (uses T0.11); agents re-run on the affected data.
- Starting decisions: E6.
- Depends on: T6.1, T0.11
- Outcome (2026-11-18): the corrections API of T0.11 (an extraction row is never changed; a correction is a row of its own; agents see it through the context) now has the rest. **Re-run**: `app/recheck.py`; after a
  correction is made or withdrawn, the agents that read that kind of value run again on the version under review (sheets: references, seals, sheet index, completeness; facts: drawings vs reports, report citations;
  rule code, no Gemini), their findings are replaced and a person's decisions on findings are kept (T6.2); the answer says which agents ran and how many findings each has (or why one failed; the correction is saved
  regardless); an older version re-runs nothing; logged as `correction.rechecked`. A closed (approved, withdrawn, expired) application refuses corrections and withdrawals (409). **Reads**: `GET /projects/{id}/sheets`
  and `/facts` now return the corrected number, title or value, with `corrected` = {field: {old, new, by, at, id, reason}}. **UI**: a Correct button on every sheet (number, title) and every design value (value as printed,
  number, unit) with an optional reason; corrected rows carry a Corrected tag (hover: what it was read as). Withdrawing from the UI is not built (the API is). Checks: test61 (14), test24 (33), test30 (181); tsc.
- **Gap analysis (2026-11-18), a correction cannot be taken back from the screen.** (This is the *correction* being withdrawn, not the application.) A reviewer who corrects a misread value (say a sheet number) and then finds they were wrong, or corrected the wrong row, can only correct it again: the earlier correction stays in the record and the Corrected tag stays on. The API has had `POST /corrections/{id}/withdraw` since T0.11 (the extraction row is never changed; a withdrawn correction stops counting from the next run, and the checks that read that kind of value run again), and `api.withdrawCorrection` exists in the browser client, but nothing calls it. Design: the **Correct** dialog of a sheet or a design value lists the corrections that are in force on that row (which value, what it was read as, what it was corrected to, who, when, why) and gives each a **Withdraw** button with a plain confirmation ("Go back to the reading before this correction? The checks that use it run again."); on success the dialog closes, the row shows the value again and the list refreshes; the answer says which checks ran; a failure (a closed application is locked: 409) is shown in the dialog. Done when a browser run shows the correct, the corrected tag, the withdraw, and the value back.
- **Gap closed (2026-11-18):** the Correct dialog of a sheet or a design value lists the corrections in force on that row (what it was read as, what it was corrected to, who, when, why) with a **Withdraw** button each and a plain confirmation; on success the row shows the original reading again and the affected checks run again. Browser run on the Oaks sample: corrected a title, the Corrected tag and the list appeared, withdrew it, the title came back (the withdrawn correction stays in the record), 0 accessibility violations. No backend change (the endpoint and client method were already there).
### T6.7 Comment templates
- Status: done
- Goal: a per-county library of standard comments linked to code sections; agents and reviewers use them.
- Starting decisions: I2 (open; decide here).
- Depends on: T6.3, T2.6
- Decision (2026-11-18, taking the recommendation, I2): a per-county library of standard comments, linked to code sections; "make comment" drafts in that wording.
- Outcome (2026-11-18): `app/comment_templates.py`; table `comment_templates` (migration `d4f6b8c03e59`): title, wording (2000 characters), optional code and section (a section needs its code; the code must be one our
  library knows), archived rather than deleted. A county admin or review lead writes it (`template.manage`), reviewers read it (`template.read`): GET (search `q`, filter `code`, `section`, `archived`), POST, PATCH,
  DELETE (archives). `POST /projects/{id}/comments` takes a `template_id`: the wording and a code reference (with the application's edition, T8.1) come from it; a body written by hand wins; an archived or unknown template
  is 404. **Make comment from a finding** that cites a code section the library has a template for uses the county's wording instead of the checker's, unless a person already edited the wording (that wins); a finding with
  no template keeps the checker's sentence. The wording is copied: changing a template changes no comment already made; the creation event says which template. UI: **Standard comments** page (top bar) to write the
  library; a "Start from a standard comment" picker on the Comments page. Agents drafting in a county's wording beyond this (an agent reading the library when it writes its sentence) is not built; the template
  is applied when the reviewer makes the comment. Checks: test60 (25), test29, test30, test26 (35 tenant tables), test52; tsc.

## Step 7. Corrections, resubmittal, approval
Done when: a two-round test passes on Oaks (v1 → corrections → v2 → approval).
- **Gap noted (2026-11-18), left with the agents:** "agents drafting in a county's wording" (an agent reading the library when it writes its sentence) is part of the agent redesign the founders parked (possibly AI-powered agents, LangGraph); it is not built here, and the seam stays: a finding's `code_ref` is what a template matches on.
### T7.1 Corrections report PDF
- Status: done
- Goal: a PDF of released comments grouped by discipline, with sheet, code section and an evidence image; county
  header.
- Starting decisions: A6, I5; PyMuPDF.
- Depends on: T6.5
- Outcome (2026-11-18): `app/corrections_report.py`. The report is built when the round is released (`rounds.release`; a failure there is logged and does not stop the release; it is built on first request instead) and stored once
  (`reports/<project>/round-<n>.pdf`): the comments of a released round are fixed, so the report is too. Letter size (PyMuPDF Story): the county, the record number and permit type, the round, the release date and the count;
  the comments grouped by discipline (the discipline of the finding behind each; hand-written ones under General; Geotech and Structural before General) and numbered through; for each, the wording, where it is (sheet and page),
  the code section it cites, and a picture of the place cut from the applicant's own file (the evidence box with room round it); every page ends with the record number and "Page n of N". Never in it: internal notes,
  withdrawn comments, closed comments, other rounds. A comment whose evidence cannot be cut still appears without a picture. Up to 300 comments. `GET /projects/{id}/rounds/{n}/report` (staff, `comment.read`) and
  `GET /portal/{county}/applications/{id}/rounds/{n}/report` (the owner; 404 before release and for another account). UI: Download the corrections report on the staff Comments page once the round is sent, and one link
  per round on the applicant's Comments tab. A6 (portal comments plus a PDF) is met; a county's own letterhead and logo in the header are not built. Checks: test58 (22), test57, test30, test26, test29; tsc.
- **Gap analysis (2026-11-18), the report is the platform's, not the county's.** The report an applicant's engineer is handed starts with the county's name in plain text, while the county has already set up its identity in County settings (display name, logo, colour, contact details, T2.7) and the applicant portal and staff screens use it. A PDF that goes to an applicant's team, an owner or a lender is the county's letter and should look like it: the logo, the county's name as it presents itself, and how to reach the building department. Design: **page 1 gets a letterhead** built from the county's current branding: the logo (scaled, never stretched) beside the display name and the contact details (address, phone, email), a rule in the county's colour, and then the report as before; the footer on every page names the county as it presents itself; nothing in the branding means the report looks as it does today (the county's name only). The report is built once at release and kept, so it keeps the letterhead the county had that day: a record does not change when the county later changes its logo. A logo that cannot be read (missing from storage, an unusable image) is skipped and logged; the report still builds. Done when tests show the letterhead text and image on page 1, the colour used, the footer, the report unchanged without branding, and a missing logo not breaking the build.
- **Gap closed (2026-11-18):** page 1 of the report now carries the county's letterhead from its settings: logo (scaled to 46 points high, at most 150 wide, never stretched), display name, address, phone, email, and a rule in the county's colour; the footer names the county as it presents itself; with no branding it is the county's name alone; a logo missing from storage is skipped and logged. A built report keeps the letterhead of its day. Looked at as a rendered page. test77 (11 checks), test58 (22), test57 (31).
### T7.2 Applicant answers and resubmittal
- Status: done
- Goal: the applicant sees comments, can answer each one (optional box), uploads changed files, and submits v2.
- Starting decisions: I6 (discuss; decide here), I7.
- Depends on: T6.5, T3.4
- Decision (2026-11-18, taking the recommendation, I6): the applicant answers each comment in an optional box; the answer is stored with the comment and staff read it in the next round; the
  applicant sends a corrected set (answers alone, or a changed file, or both) certified again.
- Outcome (2026-11-18): while it is the applicant's turn (corrections_sent after a release, or returned at intake): `POST /portal/{county}/applications/{id}/corrections/start` makes version n+1,
  open, with copies of the last version's files (same stored objects, `app/versioning.py`, shared with `POST /projects/{id}/versions`); the version staff reviewed stays as it was. `PUT .../comments/{comment_id}/answer`
  (table `comment_answers`, migration `f9b1d3e57a2c`): one optional answer per released comment, editable, empty removes it; staff see it in `GET /projects/{id}/comments` as `answer`. `POST .../resubmit` (certify + typed name, D10):
  needs a changed file or an answer (422 otherwise), runs the same checks as the first submit (`_check_ready`: answers valid, required documents, nothing uploading or blocked), freezes version n+1, makes the application
  a resubmittal (cycle n+1), logs `application.resubmitted` (version, whether files changed, how many answers, who certified), queues extraction and moves resubmitted → processing; the worker moves it to intake
  and staff accept it into review: round n+1 on version n+1, a new workflow run, comments allowed again, release again (test54 runs the whole second round, and a return at intake going the same way). The applicant's
  comment list now carries each comment's `id` and her `answer`. UI: a **Your response** tab (Start my corrections; the comments with an answer box that saves when you leave it, and Send waits for pending saves; the document
  uploads for the new version; certify and send); it opens by default when it is her turn. Checks: test54 (42), test53 (26), test30 (165), test26 (33 tenant tables), test29, test43; tsc; a browser run (start, answer, send).
  The browser run let the real worker extract the test PDF: 3 real Gemini calls (facts step, about 2.6k tokens); saved as a memory to stop the workers before UI runs that submit.

### T7.3 Version compare
- Status: done
- Goal: changed, added and removed sheets between versions (by sheet number and file hash).
- Starting decisions: I7.
- Depends on: T0.4, T7.2
- Outcome (2026-11-18): `app/version_compare.py`, `GET /projects/{id}/versions/compare?from=1&to=2` (action `extraction.read`: county staff, support, outside reviewers; not the applicant). **Files** by slot and
  name: unchanged (same content hash), changed, added, removed (a blocked file is left out). **Sheets** by sheet number (case ignored; a sheet with no number by file name and page): unchanged when the page text is the same
  ignoring case and spacing, changed with what moved (title, revision, date) and how many words came and went, added, removed; each carries the page ids to open. A version whose sheets have not been read yet still compares
  its files (`sheets_ready` false). Same version twice 422, missing version 404. UI: a **Versions** page (in the side nav once the application has a second version): two pickers, a files list and a sheets list, changed
  first, with Open on the sheet. Not a finding: it points the reviewer at what to look at again. Checks: test56 (16), test29, test26; tsc.

### T7.4 Carry-over
- Status: done
- Goal: open comments carry to the new round; "may be resolved" when the finding's fingerprint disappears;
  decisions carry over by fingerprint.
- Starting decisions: P4, ARCHITECTURE §6.
- Depends on: T7.2, T0.5
- Outcome (2026-11-18): **Decisions** already carry by fingerprint (T6.2): a finding in the new version with the same agent and fingerprint comes back with the person's decision. **Comments**:
  accepting version n+1 into review (`comments.carry_over`, called by the accept endpoint) copies round n's sent, still-open comments into round n+1 as unsent drafts (`comments.carried_from`, migration
  `a1c3e5f79b2d`), once each (a unique index). A comment made from a finding takes its evidence and code reference from the new version's finding; if the checks no longer produce it the copy is
  `may_be_resolved` (and keeps the old evidence); a hand-written comment is copied as it is. The copy shows the applicant's answer to the original (followed through carried copies). A reviewer closes a
  copy (`POST /comments/{id}/resolve`, `/reopen`; `resolved_at`): a closed copy is not sent and not counted as ready; a comment already sent cannot be closed. The carried comment occupies its finding's
  slot, so "make comment" on that finding in the round is 409. Log: comment.carried, resolved, reopened. UI (Comments page): a Carried-from tag, a yellow "May be resolved: the checks no longer find it" tag,
  the applicant's answer, Close it / Reopen. Checks: test55 (23), test30 (169), test52, test53, test54; tsc.

### T7.5 Approval and stamped copy
- Status: done
- Goal: pass per discipline; the lead approves; a stamped copy of the set (record number, date, text); the original is
  unchanged; the record locks.
- Starting decisions: P10, I8.
- Explore first: Stamp placement (a free area of each sheet?); what counties write on stamps.
- Depends on: T7.4
- Outcome (2026-11-18): `app/approval.py`; table `approvals` (migration `b2d4f6a81c37`). **Approve** (`POST /projects/{id}/approve`, action `application.approve`: county admin and review lead): the application must be in
  review, every person's step of the workflow passed (each discipline) and no comment left unsent in the round (`GET /projects/{id}/approval/check` says what stops it); then, in one transaction, a **stamped copy** of each
  drawing set of the version is made (PyMuPDF; a new stored object, `stamped/<project>/v<n>/...`; **the original is never changed**, so an engineer's digital signature stays valid, D12; reports and other documents are
  not stamped), an `approvals` row records who, when, the stamp and the copies, the state becomes `approved` (no move follows it), the applicant is emailed (`application_approved`, reword-able) and
  `application.approved` is logged. **The stamp** is a small box (APPROVED, the county, the record number, the date, the approver), scaled to the sheet and placed in whichever corner has the least on it (text blocks, images and
  drawn shapes are measured); test57 builds a page crowded in one corner and checks the stamp is not there. Legal sign-off stays with the county's licensed staff (1.4): the stamp says who approved it in this
  system, it is not a professional seal. **The record locks**: decisions on findings, comments (create, edit, withdraw, close), person's steps of the workflow and new versions are refused with 409 on an approved
  (or withdrawn or expired) application; no second approval or release. Reads: `GET /projects/{id}/approval` and `.../approval/files/{n}` (staff) and the same two under `/portal/{county}/applications/{id}/` for the
  owner (404 before approval and for another account; no storage keys in the answer). Limits: sets over 600 pages are refused (413) because stamping runs in the request; moving it to a worker is a later change.
  UI: an **Approve** panel (with what stops it) and an **Approved** panel with the downloads on the Comments page; an **Approved set** tab on the applicant's page. Checks: test57 (31), test30 (171), test29, test26 (34 tenant
  tables); tsc. Step 7's "two-round test on Oaks" is covered by test54 + test55 + test57 on a test county; the Oaks run itself needs the Gemini cache and was not run.

- Follow-up outcome for T7.5 (2026-11-29, `63d2253`): 38 rotated Tide sheets were visually unstamped. Place the stamp using the page rotation transforms and verify the stamp heading and record number on each generated page before recording approval. `test57_approval.py` passed 38 checks, covering all four rotations and rejection when a stamp is missing. All 157 sheets passed on the corrected local copy. The test approval HOU-26-0006 was reissued with an audit entry and its authenticated download matched the verified copy.

## Step 8. Code checks
Done when: code findings with sections appear on Oaks and a house set, with scores.

### T8.1 Code edition per application
- Status: done
- Goal: the edition in force on the submission date is stored on the application; staff can override it with a
  reason; agents read it.
- Starting decisions: H4, H7.
- Depends on: T2.7
- Outcome (2026-11-18): `app/code_editions.py`; `projects.code_editions` (migration `c3e5a7b92d48`) = `{code: {edition, source: county|override, on, reason?, by?, at?, county?}}`. Fixed when the application is
  submitted (the editions the county had adopted on that date, from its settings; staff-made applications get today's) and kept even if the county's settings change later. A reviewer sets another edition of a code with a reason
  (5+ characters; the edition must be one our library holds; same edition twice 409): `PUT /projects/{id}/code-editions/{code}`, action `application.code_edition` (county staff who review); `DELETE` puts the county's edition back
  exactly (the override remembers what it replaced); reads need `finding.read`. Closed applications refuse changes. **Agents** read it through the context: `ctx.application["code_editions"]`, and `ctx.code(...)` / `ctx.code_search(...)`
  without an edition use it; an application with none stored falls back to the editions in force on its creation day (as before). Log: application.code_edition_set / reset. UI: a **Code editions** panel on Files and processing
  (source, reason, Change, Use the county's); after a change the checks are run again for it to take effect. Checks: test59 (21), test29, test30 (175); tsc.

### T8.2 Structural code agent (IBC 16–18, ASCE 7)
- Status: partly done (first version; needs your verdicts)
- Goal: the `code_structural` agent.
- Starting decisions: H1, H3 (deferred to this ticket), H5 (trust the report), H8, P11.
- Explore first:
  - Which checks are possible from our facts?
  - Rules vs LLM per check.
  - Answer keys for code findings on Oaks/SGRCG.
- Depends on: T8.1, T0.5
- Outcome (2026-11-18, partly): **first version, rules only**: `pipeline/agents/code_structural.py` (`code_structural`, structural, in the one-reviewer and structural/geotech templates). From the facts already stored, per document: (1) the seismic chain of ASCE 7 11.4.3 and 11.4.4 (`SMS = Fa x Ss`, `SM1 = Fv x S1`, `SDS = 2/3 SMS`, `SD1 = 2/3 SM1`; rounding allowed; one finding per document listing each broken link: `code.seismic_values`); (2) the stated seismic design category against the one the document's own SDS, SD1, S1 and risk category give by the library's tables (`code.seismic_category`; limits read from `ctx.code`, so it says nothing where the county adopted no ASCE 7 edition). A topic a document states with different values, or a fact that failed the facts step's checks, is skipped. Not done: looking up Fa and Fv from the site class (the library has no site-coefficient tables yet: they need to be entered and checked against the standard), wind, IBC 16-18 footing and soil checks. test71 (24 checks). **On the samples**: Oaks gives one finding (the Oct 2016 report prints Fv 1.5 for site class B but SM1 0.976, which is 1.0 x S1; the report's own SD1 follows SM1): I checked the page image (report page 6, section 4.4.2): the report really does print Fv 1.5 for site class B next to SM1 0.976, so this is a true inconsistency in the report, not an extraction error (needs your confirmation as the answer key). SGRCG gives none. Answer keys for code findings are not written (your verdicts).

- Follow-up evidence for T8.2 (2026-11-29, `f470fdf`): percentages used as ratios are normalized to fractions. The Butterfield report's 50% becomes 0.5 even when the model omits the unit. The live comparison harness from `63d2253` was extended locally to label four source pages in Oaks and SGRCG. Flash-Lite matched 25 labeled sheet, seal and fact checks after 11 provider failures, and the structural agent reproduced the Oaks SM1 inconsistency from the live-extracted values. This covers a small sample. Full Oaks reference and fact scores, broader code checks, and founder verdicts remain open.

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
- Status: done (2026-11-18; later: fill `model_prices.yaml` and set the budget number once real use is known)
- Goal: AI usage and cost per county (county admin) and for all counties (root).
- Starting decisions: G3 (safety limits recommended; decide here).
- Depends on: T0.12, T1.4
- Outcome (2026-11-18, partly): **County view** done: `app/usage.py`, `GET /usage?days=30` (action `usage.read`: county admin): calls, calls sent to the model, cache hits and the cache share, tokens in and out (counted for
  model calls only: a cache hit costs nothing), failed calls, by day, by step (the extraction step or agent that asked) and by model, from the county's own `llm_calls`. **Money is never invented**: `config/model_prices.yaml`
  (empty; `models: {model: {in, out}}` in US dollars per million tokens) gives prices; `cost_usd` is null unless every model used has one. UI: an **AI usage** page (top bar, county admins). **All counties** (root): the
  platform already lists Gemini calls and tokens per county (`GET /platform/counties`, T1.4); **the root's all-counties view is now built (2026-11-18)**: `GET /platform/usage?days=` (migration `e5a7c9d13f62`, SECURITY DEFINER `platform_ai_usage`; counts only) and a page at `/platform/usage` (link on the Platform page): per county the calls sent, cache answers, failures, tokens and this month against its budget, plus totals by step and by day across counties (test70, 11 checks). **G3 budget (decided 2026-11-18: estimate before a run, monthly budget per county, cache, re-run only changed pages) is built**: `app/budget.py` and `config/budgets.yaml` (deployed with the app, not editable by the county): a default of 5,000 model calls per county per calendar month (UTC; answers from the cache and failed calls do not count), a warning at 80%, the county's own number under `counties: {slug: n}` (0 = no limit), and `calls_per_page` for the estimate. The AI usage page shows the budget bar; the setup page warns and says how many calls a full run would use (`GET /projects/{id}/budget`: pages times calls per page, and whether it would go over). At the limit the model steps (sheets, facts) do not start: a failed job with a plain message ("ask us to raise it, then press Re-run") and an activity event; the steps that use no model and cache-only runs are never held; nothing done is lost. The number 5,000 is a guess: change it once real use is known. Not built: a platform page to edit budgets (edit the file), an email at the warning, a cap per day. Checks: test64 (15), test68 (17), test29; tsc.
- **Gap analysis (2026-11-18), the budget is a file and a silent hold.** (1) Nobody is told: a county reaches 80% or 100% and only finds out by opening the usage page or when a job fails. (2) The numbers live in `config/budgets.yaml`, edited by a developer and deployed, so changing one county's budget needs a release; the platform root has no page for it. (3) A monthly cap does not stop a runaway in one day (a bad upload loop could use the month in an hour). (4) Prices are empty, so no cost shows. Design: **email** the county's admins once per month when the warning level is crossed and once when the budget is reached (a scheduler task, so it does not depend on which job made the calls; each notice is recorded as a county activity event, which is also how a repeat is avoided); **budgets editable by the platform root** on the all-counties usage page, stored on the county (`jurisdictions.settings`, written only through a SECURITY DEFINER function like the county's name), taking precedence over the file, which stays the default; a **per-day cap** (off by default, set the same way) that holds the model steps for the rest of the day; every change in the platform audit log and in the county's activity. **Prices** are not a code gap: `model_prices.yaml` needs the provider's current price list, which only we can supply; nothing is invented. Done when tests show: a notice per threshold per month and no repeats, the right people get it, a platform edit takes effect at once and is audited, a county admin cannot edit it, the day cap holds a run and releases the next day.
- **Gap closed (2026-11-18):** (1) **emails**: a scheduler task (`budget.notify_counties`) writes one `budget_warning` per month at the warning level and one `budget_reached` at the limit (and one per day for a daily cap) to the county's admins only, each recorded as a county activity event (`budget.warned`, `budget.reached`, `budget.day_reached`) which is also what stops a repeat; reaching the limit sends one email, not two. (2) **budgets editable by the platform root**: `PUT /platform/counties/{id}/budget` (migration `f6c8e0a24b95`, SECURITY DEFINER `platform_set_budget`, stored in `jurisdictions.settings`), a **Change** button and dialog on the all-counties usage page (county with no calls yet listed too); it beats the file, which stays the default; checked (0 to 10,000,000 a month; the daily number not over the monthly one); logged in the platform audit log (`budget.updated`, with the old numbers) and the county's activity (`budget.changed`, a platform act); a county admin gets 404. (3) **daily cap** (off by default, set the same way, `default_calls_per_day` in the file): yesterday's calls count for the month only; at the cap the model steps are held with their own message and start again the next day; shown on the usage page. (4) **Prices** stay a data gap, not a code one: `model_prices.yaml` needs the provider's current price list. test73 (29 checks), test68, test70, test64, test30, test29, test32 re-run.
### T10.2 Supervisor reports
- Status: done
- Goal: backlog, days per round, rounds per application, findings confirmed vs dismissed.
- Starting decisions: J5.
- Depends on: T1.7, T6.2
- Outcome (2026-11-18): `app/supervisor_reports.py`; `GET /reports/summary?days=90` (action `report.read`: county admin and review lead). Computed from the activity log, rounds, tasks and decisions (no extra bookkeeping), the county's own
  data only: **backlog** (open applications by state, closed ones apart, tasks waiting and overdue); **days per round** (acceptance into review to release, average and median; and submission to the decision at intake); **rounds per approved
  application** (one, two, three or more, and the average); **findings** per check: confirmed, edited, dismissed by each finding's newest decision (reopened ones not counted) and the dismissed share (the false-alarm signal). Counts
  only: nothing is per person (a test checks no user id appears). UI: a **Reports** page (top bar) with a 30 days / 90 days / year switch. J6 (a public dashboard) stays later. Checks: test62 (17), test29; tsc.

### T10.3 Data export
- Status: done
- Goal: CSV of applications, comments and timings; a ZIP per application (files, comments, activity).
- Starting decisions: J7, M4, M7.
- Depends on: T1.7
- Outcome (2026-11-18): `app/data_export.py`, action `export.read` (county admin and review lead; the exports hold applicants' details and internal notes, the county's own records). `GET /export/applications.csv`
  (one row per application: record number, permit type, state, priority, applicant, dates, versions, rounds, comments sent, approval), `/export/comments.csv` (every comment and note: round, kind, wording, whether it
  came from a finding, a mark or was written, the check, code section, author, dates, sent, closed, carried, the applicant's answer), `/export/timings.csv` (every state change, submission, release and approval with
  from, to and when; "system" or "person", no user ids), and `GET /projects/{id}/export.zip` (its files for every version by slot, comments and notes, activity, finding decisions, findings, `application.json` with the answers,
  editions and certification, the corrections reports, the stamped copies). CSV cells that start with `=`, `+`, `-` or `@` get an apostrophe so a spreadsheet does not run them; a byte-order mark makes Excel read the accents.
  A ZIP over 400 MB of files is refused (413). Each export is logged (`export.created`). UI: a "Your data" section on Reports and "Download everything (ZIP)" on Files and processing. M7 (retention and deletion)
  is not part of this. Checks: test63 (24), test29, tsc.

### T10.4 Accessibility pass
- Status: partly done
- Goal: keyboard, labels, focus, contrast on the portal and the review workspace.
- Starting decisions: M3 (open; WCAG AA habits recommended; decide here).
- Outcome (2026-11-18, partly): axe-core scan (`validation/a11y_scan.cjs`) of 18 screens at 1440 and 390 px as applicant and review lead: three real faults found and fixed (side-nav link names, `aria-expanded` on compare rows, an unnamed search landmark); 0 violations in 36 scans after. `docs/ACCESSIBILITY.md` lists what is in place and what needs a person: keyboard-only and screen-reader walks, a keyboard way to place a mark-up (built, see ACCESSIBILITY.md), zoom, emails. M3 still to be decided by the founders (WCAG AA habits assumed).

### T10.5 Demo county and demo script
- Status: done (2026-11-18)
- Goal: a seeded demo county, users and applications; a written demo script for the FYP.
- Starting decisions: O1.
- Outcome (2026-11-18): `validation/seed_demo.py` seeds the demo county with three people (applicant, reviewer, review lead; logins in git-ignored `cache/demo_logins.txt`) and five applications at each stage: draft, at intake, in review (comment made), corrections sent (two comments, round released), approved (stamped copy). No Gemini call (extraction job is not sent to the worker). `seed_demo.py reset` removes them. The 15-minute script is `docs/DEMO.md`, with set-up, story, fixes and what is not built. Ran once: all five applications reached their states.

### T10.6 Security hardening
- Status: partly done
- Goal:
  - rate limits;
  - security headers;
  - CSRF protection;
  - secret handling;
  - dependency audit;
  - a written checklist.
- Starting decisions: M1, M6.
- Outcome (2026-11-18, partly): **headers**: `app/security.py` adds nosniff, no referrer, no framing, Permissions-Policy, CORP and (on JSON, PDF, ZIP) a Content-Security-Policy of `default-src 'none'` to every API answer, HSTS when
  cookies are Secure, and `no-store` on logged-in reads; `frontend/next.config.ts` adds the screen headers (a Content-Security-Policy and HSTS in a production build only). **Rate limit**: changes (POST, PUT, PATCH, DELETE) per session or
  address per minute (`WRITES_PER_MINUTE`, 300; 429 with Retry-After; fails open if Redis is down); logins, signups, drafts and public pages already had theirs. **CSRF** and the cookie flags were already in (T1.2) and are now tested together.
  **A bug found by the test**: a project name longer than its column was a 500; the input fields now have the column lengths (422). **Secrets**: a scan of tracked files found no key; `.env` is ignored. **Dependencies**: `npm audit` 0
  vulnerabilities; `pip-audit` not completed. **The written checklist** is `docs/SECURITY.md` (done, tested, and what is open: tracked `dev.env`, Python audit, production CSP check, upload scanning, retention, a penetration test).
  Checks: test65 (18), test43, test45, test29; tsc not affected.
- Update (2026-11-18): the screens' Content-Security-Policy was run in a production build (0 violations on login, county, apply and the staff viewer); the 80 Python packages in the API image were checked against OSV (0 advisories; versions are not pinned); uploads now also refuse JavaScript, launch actions, embedded media and forms that send data out, and files over 1,500 pages; an optional ClamAV scan (`app/antivirus.py`) is built and tested against a stand-in but ClamAV is not deployed (test69, 16 checks). Still open: `dev.env` tracked, pinning, ClamAV service, a penetration test, nonces for the policy.

- Follow-up outcome for T10.6 (2026-11-29, `63d2253`, `f470fdf`): the production CSP now permits the configured signed-upload storage origin. Tightened the PDF action-token check after a San Gabriel font name beginning with `/JS` was misclassified. The original 76-page report passed applicant intake and the upload-safety suite still rejected PDFs with JavaScript (17 checks passed).

### T10.7 Data-use terms
- Status: partly done (draft written; needs the founders' decisions)
- Goal: decide opt-in or opt-out for using county data to improve the AI, and AI provider privacy settings; write the
  terms.
- Starting decisions: B6 (opt-out chosen; opt-in recommended), G4 (later).
- Outcome (2026-11-18, partly): `docs/DATA_TERMS_DRAFT.md`: the four decisions the founders must make (B6 opt-in or opt-out, G4 provider terms, M7 leaving, M4 records), draft plain-words terms for counties with both versions of the data-use paragraph marked, and a table of which promises the product already keeps. Not legal advice; a lawyer must read it. B6, G4, M3, M4, M7 and G3 are now decided (`DECISIONS.md`). **The per-county data-use switch is built (2026-11-18)**: `data_use` in the county settings (`improve_checks`, who agreed in writing, the date; off by default; on needs both; a date in the future is refused); every change is a settings version and an activity event; `app/improvement.py` and `GET /data-use/preview` (county admin) show what would be copied: the latest confirmed, edited and dismissed decisions, with the application's name, address, people, licence, record and permit numbers, emails and phone numbers removed, and no ids; nothing is copied anywhere automatically yet. UI: County settings, **Data use** tab. Checks: test66 (30), test39 (237; one test line fixed for T8.1), test29. **County exit (M7) is built (2026-11-18)**: `app/county_exit.py`, an operator tool run with the owner database URL (no web route): `python -m app.county_exit export <slug> <folder>` (CSVs, one ZIP per application, settings, members, README), `plan <slug>` (counts, changes nothing), `delete <slug> --confirm <slug> --returned "<who received the export, when>"` (refuses without both; one transaction over every table with a `jurisdiction_id`, found in the database; a failure rolls everything back; then storage; a `county.exited` platform event; prints the certificate). People's accounts stay; backups age out. test67 (23 checks). Still open: breach-notice time, a lawyer's reading, the G3 budget.
- **Gap analysis (2026-11-18), the switch copies nothing yet.** The county can switch reuse on and see a preview, but no tool collects the examples, so the promise "improve our checks with your decisions" is not kept in practice. The platform cannot read a county's decisions (row-level security) and must not do it through a web route. Design: an operator tool run with the owner URL (like `county_exit`), `python -m app.improvement_export export|status|remove`. Rules the tool must keep, from what the county agreed to: only counties whose switch is on at that moment; only decisions made on or after the agreement date (never retroactive); identifying text removed (`improvement.scrub`); no person or record ids; each example has a stable id so a second run adds only what is new; examples carry the county's slug so that **withdrawal can be honoured** (`remove <slug>` takes that county's examples out of the set); every run is logged in the platform audit log with counts only. Done when: a test shows an opted-in county's new decisions land in the set once, an opted-out county's never do, nothing from before the agreement date, and `remove` leaves other counties' examples untouched.
- **Gap closed (2026-11-18):** `app/improvement_export.py`, an operator tool (`python -m app.improvement_export export|status|remove <slug>`, set kept in `cache/improvement/examples.jsonl`, not in git). Each `export` rebuilds, for every county whose switch is on, that county's lines from its own records: decisions made on or after the agreement date only, one line per finding with the latest decision, identifying text removed, no ids, the county's slug as `source`; a changed decision replaces its line, a reopened finding leaves the set, a second run changes nothing, other counties' lines are never touched. A county that switched off keeps what it gave until `remove`. Every run and removal is in the platform audit log with counts only. test72 (25 checks), test66 (30).

### T10.8 Writable demo logins and sample dataset
- Status: done (2026-12-03), on branch `demo-logins-and-samples` (not merged into main)
- Goal: a simpler demo. The landing page's Log in opens one page of four accounts (applicant, reviewer, lead reviewer, county admin);
  one press and you are in, no password. The accounts are writable and shared; the existing demo data stays. The applicant can start an
  application and upload sample files whose model answers are already cached, so nothing calls the model; the new application reaches
  the reviewer, the lead and the county admin like any other.
- Decided with the founder: replace the view-only demo logins (T10.5 follow-up by Safee) on this branch; the sign-in page with demo on is
  only the buttons; no new Gemini spend, so samples must hit the existing cache, else use the whole documents; reset by hand.
- Outcome (2026-12-03):
  - **Logins.** `DEMO_LOGIN=1` (off by default now, locally and on AWS): `/auth/demo` lists `DEMO_ACCOUNTS` in order (default
    applicant, reviewer, lead, admin) and the applicant's county; the session is marked `demo.` and is writable. `demo_guard`
    (`app/main.py`) refuses only what would spoil the shared accounts for the next visitor: `/auth/*` changes but login, logout and demo,
    `/members`, `/support/grants`. New account `demo-admin@demo.invalid` (Ada Admin, county admin): `validation/seed_demo.py accounts`.
    Frontend: `/login` is the four buttons when demo is on (`components/DemoLogin.tsx`), the county's login forwards there, the landing
    link reads "Log in", the view-only label is gone.
  - **Samples, measured.** A 20-page cut of the Oaks drawing set, processed offline: sheet reads all hit the cache (52/52), but 5 of 6
    fact reads missed: each note's id counts through the whole set and its text depends on the set's other sheet numbers, so any cut
    changes the prompts. The whole files hit everything (117 model questions, 0 misses). So the samples are the whole Oaks drawing set
    (44 pages, 42 MB) and its geotechnical report (22 pages): `scripts/make_demo_samples.py` copies them, checked byte for byte, into
    `cache/demo_samples/` with `manifest.json`; they travel in the demo bundle. SGRCG is left out (89 pages, 86 MB, and its exact files
    were not at hand to verify).
  - **Samples only.** `app/demo_samples.py`: a demo session's multipart upload is hashed at once; a direct upload must have a sample's
    size to start and is hashed at completion; anything else is a blocked file `not_a_sample` with a message pointing at the list. The
    documents step lists the samples with download links. `DEMO_PROCESSING_SECONDS` (default 0) can make an all-sample extraction wait.
  - **Deploy.** `deploy/aws/docker-compose.aws.yml`: `GEMINI_OFFLINE=1` on api, worker and scheduler (no key there), cache mounted in the
    api. `deploy/aws/reset-demo.sh <bundle>` re-imports the bundle and disables the dev admin and the platform root;
    `scripts/demo_check.py` processes the samples on a server and fails on any cache miss. Docs: DEPLOY_AWS, DEMO_BUNDLE, DEMO, ARCHITECTURE.
  - **Checks.** test82 rewritten (27 checks; it now also walks the routes of included routers, which the old version missed), test42
    (26), test43 (33). End to end in the QA stack with the worker offline, in the browser: Log in → Applicant → new commercial
    application → the two samples downloaded from the page and uploaded (a non-sample file refused with its message) → submitted
    (BLD-2026-00014) → processed with 117 model questions, all from the cache, 31 findings → at intake, listed for the reviewer, the lead
    and the county admin. Oaks: refs 45/45, facts 76/76.
  - **Sample shortcut (2026-12-03, same day).** Even with every model answer cached, the samples took about 5 minutes: drawing 44
    large sheets as images (OCR, previews, and the images inside each cache key) was the cost, not the model. `app/demo_replay.py`:
    `python -m app.demo_replay save <project>` keeps a full extraction of the samples as a snapshot (`cache/demo_samples/replay.json.gz`,
    870 KB: 66 pages, 7,399 text blocks, 447 notes, 354 links, 57 facts); a version whose files are exactly that set of (sample,
    slot) gets steps 1-5 copied from it (new ids, references and ids inside JSON remapped) and only the checks run: 13 to 16 seconds.
    Anything else, or a run that names its steps, takes the normal path. test83 (23 checks): same row counts in every table, no id of
    the source left, references inside the new version, the same 31 findings from the document checks (`completeness` left out: it reads
    the application's answers). `demo_check.py` now expects the shortcut; `--full` bypasses it and still demands zero cache misses.
  - Left: on the main demo machine run `seed_demo.py accounts`, `make_demo_samples.py`, one full extraction of the samples and
    `demo_replay save`, then export a new bundle; deployment itself.
---

# Phase 2 (titles; detail them when phase 2 starts)

**Workflows and agents**

### T11.1 Visual workflow builder
- Status: done (2026-11-29)
- Goal: county admins can edit and publish the review workflow for a permit type using TRACE-C's existing JSON graph.
- Depends on: T5.1–T5.3. T15.1 interviews remain open. The founders authorized implementation in parallel with Phase 1 and ahead of the interviews.
- Exploration (2026-11-29): the prototype's legacy manual view suggested a check library, connected canvas, and step inspector. Its navigable prompt and preview were inspected at 1366×768 and 1280×800. The T5.3 permit-type tab saves starter selection, agent toggles, and queue overrides. The runner resolves those choices from the project's pinned configuration and snapshots each run. The existing `WorkflowPanel` shows application run status. The cleanup branch's proposed `design_checks` is outside this ticket. The palette uses the production registry.
- Options (2026-11-29): **A**, read-only effective graph, low effort and no change to writes. **B**, edit T5.3 toggles and queues on the canvas, medium effort with fixed topology. **C**, edit check dependencies in a versioned draft, highest effort and requires server validation and pinning tests. Each option uses zero model calls for configuration.
- Decision (2026-11-29): option C with React Flow (F5). Open a dedicated workspace from Review workflow and share the permit editor's working copy and publish path. Keep starter human steps and their dependencies. Leave sample execution and prompt generation to T11.5 and T11.6. Use the pending interviews to validate editing and publishing roles, generalist and specialist queues, the lead's join, and draft/version labels.
- Implementation (2026-11-29): the canvas resolves the effective graph on the server. Topology edits materialize it in `settings.workflow.graph`; legacy settings still resolve from their starter and overrides. The two commercial starters support topology edits. The house starter can be viewed. Automatic layout lives in the browser. Save and publish validate the graph and reject stale permit draft revisions. Runs use the pinned version and keep their own snapshots.
- Acceptance: check keyboard navigation, canvas controls, error recovery, save/reload/publish, and the parallel join at laptop sizes. Verify runner, queues, config access, approval, and old/new application pins. The full Oaks gate requires an extracted version with 45/45 references and 76/76 facts. Prefer existing extraction or an offline cache and obtain founder approval for any live calls.
- Verification (2026-11-29): in the local test county, the one-reviewer canvas passed the keyboard and zoom checks and recovered from a rejected draft before save, reload, and publish. At 1280×800 the structural/geotech canvas displayed all ten steps and connections, including both dependencies of the lead step. Pan, both drawers, and navigation with unsaved changes passed. The production build rendered both laptop layouts with its content security policy enabled. Tests 26 (134), 29 (91), 34 (180), 47 (57), 48 (43), 49 (59), and 57 (38) passed. The staff-entered Oaks fixture (version 1) has all four package files, but no stored reference or fact rows. The available backup and cache did not supply them. Both scorers ran in the container and returned 0/45 and 0/76 on that version. The no-regression gate remains open.
- Oaks follow-up (2026-11-29): confirmed that the stored file hashes match all four PDFs in the Oaks package. Replayed version 1 in a scratch application with `GEMINI_OFFLINE=1`. All 155 pages were processed, but all 53 model requests missed the cache (44 sheets, 9 facts). The scratch scores were 0/45 references and 0/76 facts. The seven backend suites and frontend type and text checks passed again. The gate still needs a complete extracted fixture, a matching cache, or founder approval for a capped live replay.
- Cache search (2026-11-29): the earlier TRACE-C chat describes the local stack as a fresh database with rebuilt PDF packages and a small model benchmark. The original development notes point to `FYP/cache/gemini` and the adjacent `fyp_local/backups/snapshots/` outside this checkout. `RUNNING.md` records a successful restore on 2026-11-12. Prefer the original snapshot's `db.dump` with stored Oaks extraction rows. The project folders and archives available here contain no copy of that original snapshot or matching Gemini cache.
- Release decision (2026-11-29): push the tested builder implementation to `main` at the user's direction while keeping the Oaks score gate and T11.1 open.
- Outcome (2026-11-29): recovered the complete Oaks version 1 from `demo_bundle-20261129-2209.zip` and restored it in an isolated database. All four bundled PDF hashes matched the restored file records. All 155 pages matched the rebuilt fixture in text, geometry, rotation, and rendered pixels. Both scorers ran through the current API with zero live model calls. References scored 45/45 correct and facts scored 76/76 with zero wrong. Page 35 had six discipline references against five expected, which matches the recorded baseline in `SYSTEM_DESIGN_V2.md`. This closes the Oaks gate for the builder released in `7c40f0e`.

### T11.2 Condition blocks
- Status: done (2026-11-29)
- Goal: counties can make automatic checks conditional and see which rule caused a check to run or be skipped.
- Starting decisions: F3 (block types), F6 (runner), F8 (versioning), F12 (sample runs). Depends on T5.1–T5.3 and T11.1.
- Exploration (2026-11-29): the runner accepts check and human steps. It treats a completed or skipped predecessor as satisfied, so adding true/false edges alone would leave downstream steps eligible. The extraction job also runs the check agents before review, independent of the runner. The permit editor already supports deterministic JSONLogic and resolves visible answers against the application's pinned form. The commercial form's `new_foundations` field is a suitable example for gating Drawings against reports. Oaks and SGRCG provide existing commercial fixtures.
- Options (2026-11-29): **A**, an explicit condition block that gates selected automatic checks using pinned form answers. Moderate effort, requires shared applicability in extraction and the runner, and preserves the starter's human routing. **B**, put a rule directly on each check. Lower effort and the same underlying applicability but no visible condition block and repeated rules for groups of checks. **C**, support arbitrary true/false branches and joins, including human steps. Highest effort and risk because the runner must distinguish unselected paths from completed paths, and conditional review or release needs an authority policy. All three can evaluate form rules with zero model calls.
- Recommendation for Decide: **A**. Start with form answers and check targets. Evaluate and record the rule outcome at run start. When a rule is false, skip only its selected checks and retain their dependencies into human review. Apply the same rule in the extraction agent pass so a skipped check does not generate new findings there. When a referenced answer is missing or hidden, run the check and record why. Preserve existing findings and reviewer decisions. Leave condition-driven applicant returns, changes to human routing, and branching on check results for a separate decision.
- Decision: build A now. Revisit a mix of A's explicit gates and C's broader branching and joins after T11.9. Decide how routing interacts with review authority before enabling conditions on human steps.
- Proposed verification: reject invalid rules, unknown fields, conflicting gates, and gates attached to human steps. Test true, false, and unavailable answers, logged reasons, both agent entry points, the structural/geotech parallel join, and old configuration pins. Verify keyboard editing, branch labels, and draft errors at laptop widths. Rerun the Oaks reference and fact scores with the recovered fixture. Keep sample execution in T11.5.
- Outcome (2026-11-29): implemented the form-rule block, condition links, draft validation, and recorded outcomes in the editor and staff workflow view. Extraction and review use the same evaluator. A skipped check still waits for its prerequisites before downstream review can open. Verified at 1366×768 and 1280×800 with a save, publish, reload, and recorded skip. Passed `test79`, `test49`, `test47`, `test48`, `test34`, `test29`, and `test57` (502 checks), plus the frontend production build and text checks. Oaks version 1 scored 45/45 references and 76/76 facts with zero wrong facts. Verification used no live model calls.

### T11.3 Custom AI agent blocks with tool access and limits
- Status: done
- Goal: county admins can add a custom check to a permit workflow and staff can review its evidence-backed findings.
- Starting decisions: F3 (block types), F7 (tool access and limits), F8 (versioning), and F13 (county authoring). Sample runs are T11.5 and cross-county sharing is T11.8.
- Exploration (2026-11-29): today's registry contains code-defined agents. Extraction runs the registry and the review runner dispatches configured nodes. `Context` provides stored revision data and `run_agent` already drops findings without evidence, deduplicates findings, and carries forward staff decisions. The Gemini adapter has a response cache, retries, and usage hooks. The county budget check covers model-backed extraction steps and would also need enforcement for custom workflow execution. Oaks and SGRCG provide real commercial evidence without repeating extraction.
- Options: **A**, execute only in the review workflow using a bounded set of approved data reads and one structured model request. Moderate effort and a predictable call limit. **B**, let the model call approved read tools in a bounded loop. More flexible for checks that need follow-up searches, with more orchestration, cost, and prompt-injection exposure. **C**, start with deterministic county-authored rules over extracted fields. Zero model cost and easier verification, with fewer checks expressible from plain-English instructions.
- Recommendation for Decide: **A**. Store the custom check and its stable identity in the pinned permit graph. Let county admins choose approved data reads and write an instruction. Bound input rows, input and output size, provider attempts, and time. Pass document text as data and validate every returned evidence reference against the same plan revision before saving a finding. Use the existing county AI budget and staff review path. Confirm tool scope and limits before building. Use a stubbed model and stored Oaks or SGRCG data for the initial verification.
- Decision (2026-11-30): build A as a review-only check with a fixed set of reads and one bounded structured model request.
- Plan: add a versioned custom-check node to graph validation and the builder inspector. Start with stored sheet metadata, extracted facts, and references scoped to the application revision. Enforce data and execution limits server-side. Reuse the workflow worker, county usage accounting, and findings review path. Validate output and evidence before writing findings, and surface offline, budget, and model failures in the step status. Test permissions, version pinning, tenant and revision isolation, invalid evidence, retry behavior, and the human review join with a stubbed model. Check the editor at both laptop widths and rerun the Oaks baseline before release.
- Outcome (2026-11-30): added review-only `custom` workflow blocks (`custom_<uuid>`, `title`, `instruction`, and approved `reads` over `sheets`, `facts`, and `references`) in graph validation, the Workflow builder inspector, and the workflow worker. `custom_checks.collect()` reads revision- and tenant-scoped data through `Context` (honoring reviewer corrections and sheet number/box fallback) with an even quota split up to `MAX_ROWS = 60`; `custom_checks.evaluate()` runs one bounded structured Gemini request after `GEMINI_VISION=1` and county budget guards (`budget.check_before_run`) and validates returned evidence indices against the same revision before saving `building` findings. Added `condition` gating support for `custom` nodes, `"Custom AI check"` step labels, and title resolution via `FindingOut.agent_label` and supervisor report `findings.agent_labels`. Verified with `validation/test80_custom_checks.py` (32 checks), regression suites, Oaks baseline, and Playwright laptop browser QA (`1366x768`, `1280x800`).

### T11.4 Notify blocks
- Status: done
- Goal: county admins can add a step that emails a review queue, the review leads and admins, or the applicant when the workflow reaches it.
- Starting decisions: F3 (block types), F8 (versioning), J1 (email through the outbox). In-app notifications are T14.7; sample runs that suppress email are T11.5.
- Decision (2026-11-30, interview): structured recipients only (`queue`, `leads`, `applicant`; no free-typed addresses). Each `notify_<uuid>` node has a title, a subject (1-200) and a plain-text message (1-2000) with `{county}`, `{record_number}`, `{permit_type}`, `{project}`, `{step}` and `{name}` filled without template execution, inside the fixed `workflow_notify` email with an application link. A root condition may gate a notification; a notification may sit before checks or reviewers or end a branch. It runs inline in `workflow.advance()`, queues rows through `outbox.add()` in the same transaction, and always completes (`queued: 0` when no one has an email) so review is never blocked.
- Decision (2026-12-01): "Run again" sends ready notifications again; the Run-again confirmation says so. A new notification defaults to the review leads and admins.
- Plan: `backend/app/workflow_notify.py` (validation, placeholders, recipients reusing `reminders._people`, send), graph and editor validation, the runner, `config/email/workflow_notify.{txt,html}`, the builder palette and inspector, the staff workflow panel, and `validation/test81_workflow_notify.py`.
- Outcome (2026-12-01): added `notify` workflow blocks in graph and editor validation, the runner (`workflow.advance()` resolves ready notifications inline and loops so followers advance in the same pass), `workflow_notify` recipients/placeholders/outbox rows, the `workflow_notify` email, the builder (Check library item, yellow step card, inspector for name, recipients, queue, subject and message, connections), and the staff Review workflow panel (`Notify · <target>`, emails queued, condition skips, Run-again warning). Migration `a4d2f7c81e36` adds `notify` to `ck_step_runs_kind`. Verified with `validation/test81_workflow_notify.py` (34 checks), regression suites test80, 79, 49, 47, 48, 34, 29, 57, 62 and 61, the Oaks baseline (refs 45/45, facts 76/76), `tsc`, `npm run build`, `check:text`, and browser QA at 1366x768 and 1280x800 (add, save, publish, reload, run, panel and outbox row).
### T11.5 Test runs on sample applications
- Status: done
- Goal: a county admin can run the builder's working copy of a workflow on an application in the county and see the path taken, findings, would-be emails and cost, with no effect on that application or anyone's work.
- Starting decisions: F12 (test run before publishing), F8 (versioning), G3 (cost estimate), F3/F7 (blocks and limits).
- Exploration (2026-12-01): a real run cannot be reused safely. `_store_findings` replaces the application's live findings per agent; the run becomes `workflow.latest`, which release and approval read; waiting human steps appear in /tasks, reminders and supervisor counts; notify steps write the outbox; every step writes the append-only activity log. Registered agents are rule code over extracted data (no model calls); custom checks make one cached, budget-guarded model call each.
- Options: **A**, a side-effect-free test runner that reuses the real code paths (conditions, `run_agent` in a collect-only mode, `custom_checks`, `workflow_notify.recipients`) and stores the result in its own table. **B**, a `test` flag on `workflow_runs` filtered out of every query (about 15 places; easy to leak). **C**, run on a throwaway copy of the application (full runner coverage, heavy cloning and cleanup).
- Decision (2026-12-01): **A**. Tests the builder's working copy (validated first) on any county application with extracted data. Human steps show "would wait" and count as passed; notify steps show recipients and rendered subjects and queue nothing. Custom checks run for real after an estimate and confirmation, under the county budget and logged as `workflow_test`. A failed step shows its error, its dependents show "blocked", independent branches continue. Findings are compared with the application's live findings by fingerprint (new / gone / same). Results are kept (last 10 per permit type) in `workflow_tests`; one `workflow.tested` activity event per test at the permit-type level. One test at a time per permit type, 15-minute timeout. County admins only (`config.manage`). Testing is advisory: Publish shows when the working copy was last tested.
- Plan: `backend/app/workflow_test.py` (simulation, comparison, storage), a `workflow_tests` table and migration, an RQ job on the workflow queue, routes under the permit-type config API (estimate, start, read, list, samples), a collect-only path in `jobs.run_agent`/`run_custom_check`, the builder's Test run drawer and canvas outcome colouring, and `validation/test83_workflow_test.py` asserting the sample application's findings, runs, steps, outbox, tasks and activity are unchanged.
- Outcome (2026-12-01): built as decided. `backend/app/workflow_test.py` with the `workflow_tests` table (migration `b7e3c9d14a52`), `jobs.collect_findings` and `workflow_notify.emails` shared with the real runner, routes under `/permit-types/{key}/workflow-tests`, the builder's **Test run** drawer (application picker, AI-request estimate, per-step outcome, findings with new/gone counts, would-be emails) with outcome colouring on the canvas, and a "Last tested on … / Not tested since your last change" hint by Publish. Verified with `validation/test83_workflow_test.py` (24 checks, including an unchanged application footprint), regression suites, the Oaks baseline, and browser QA on Oaks at 1366x768 and 1280x800: built-in checks reproduced the live findings exactly (0 new, 0 gone), the offline custom check failed and blocked only its followers, and Oaks' findings, runs, activity and outbox were unchanged afterwards. Later: a test cannot yet use draft-only form fields (their conditions show "unavailable"); custom-check cache hits are not predicted in the estimate.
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


## Step 16. Platform UX (from the 2026-11-19 frontend review)
Done when: a reviewer sees where an application stands and what to do next on one screen; nobody meets a bare framework error; both kinds of user can manage their own account; a new county is guided through its first setup.
Rules for every ticket: Carbon rules and the TRACE-C identity (`DESIGN.md`); all text through `t()` (portal) or the inline style used by the workspace; axe clean at 1440, 1024 and 390 px; keep every state (loading, empty, error); impeccable skill for the design pass.
Cut from the review (not tickets): county finder on `/`, help centre, terms and privacy pages (waits for the lawyer), applicant inbox, data-export request button. Deferred: audit-log viewer (T16.10).

### T16.1 Error pages, a plain front door, the county's contact on every portal page
- Status: done (2026-11-19; the front door is a line on the staff sign-in, not a new route: "applying? use the link your county gave you")
- Goal: a wrong address or a crash shows a TRACE-C page that says what happened and where to go; `/` for a visitor who is not signed in explains in one line what this is and offers staff log in; the portal footer shows the county's email and phone.
- Design: `not-found.tsx` and `error.tsx` use the `error` drawing, one sentence, one button back. `/` signed out: product line, "Applying for a permit? Use the link your county gave you", Log in. Portal footer: contact line under the TRACE-C lockup.
- Acceptance: unknown county slug, unknown route, and a thrown render error each show the page; axe clean.

### T16.2 Project Overview: where this application stands and what to do next
- Status: done (2026-11-19)
- Goal: the first page of a project is a summary and the one place where the next step is taken. Header: name, record number, permit type, applicant, state, cycle, due date. Body: a checklist in review order (intake decided, findings checked n of m, corrections drafted n, round released) and one primary action for the current step (Accept into review, Start reviewing, Release round, Approve), with what blocks it written out.
- Design: the Overview is the first nav item. Approve and Release leave the Comments page and are taken here. The checking bar and the journey idea (square nodes on a rail) are reused for the review steps.
- Acceptance: every state of an application shows the right single primary action or none; blocked actions say why; existing approve and release tests still pass.

### T16.3 Rename Comments to Corrections
- Status: done (2026-11-19)
- Goal: the staff page that drafts what the applicant receives is called Corrections (the applicant side already says corrections).
- Acceptance: nav, page title, document title and empty states use the new word; route stays `/comments` (no broken links).

### T16.4 Sidebar by job: Work and Evidence
- Status: done (2026-11-19)
- Goal: Work (Overview, Intake, Findings, Corrections), Evidence (Sheets, References, Notes, Reports, Design values, Compare, Versions), foot: Files and processing, with a badge only when a step failed.
- Design: Carbon side-nav group labels (12 px, muted, hairline above); counts stay on the evidence items. Collapsed rail keeps the icons in the same order.
- Acceptance: all existing links still work; the badge shows on processing failure; verify with two reviewers (T15.1) before the order is final.

### T16.5 Account menu for staff and applicants
- Status: done (2026-11-19)
- Goal: the user's name in the top bar opens a menu (Account, Log out); an Account page lets a person change their name and password; the portal has the same for applicants.
- Design: reuse `NavMenu`; one page, two cards (Name, Password). Password change uses `POST /password/change` and shows the strength rules the sign-up form already shows.
- Acceptance: wrong current password and a weak new one show errors; success says so and keeps the session; axe clean.
- Later (own ticket if wanted, T16.5b): per-person email preferences (needs a user preference column and the reminders respecting it).
- Follow-up outcome (2026-11-29, `f470fdf`): classify `PUT /auth/me` as a platform audit write in the activity regression. The account test verifies one `profile.updated` event for a successful name change. The activity suite passed 183 checks.

### T16.6 Applicants: "your turn" first, and what happens next
- Status: done (2026-11-19)
- Goal: in the applications list, applications waiting on the applicant come first; after submitting, the confirmation says what the county does next and what the applicant will receive.
- Acceptance: order is your turn, then in progress, then drafts, then closed; copy is plain and has no promised timing the county has not set.

### T16.7 County first-run checklist
- Status: done (2026-11-19)
- Goal: a county admin with an unfinished setup sees a checklist on the projects page: add a logo, publish a permit type, invite a reviewer, receive the first application. Each item links to where it is done; the card goes away when all are done or the admin dismisses it.
- Design: four rows with the square node from the journey strip; no illustration card grid.
- Acceptance: derived from real county state (no stored flag except dismissal); not shown to reviewers.

### T16.8 Data-use switch status visible
- Status: done (2026-11-19)
- Goal: County settings, Data use tab, says in one line whether sharing for improvement is on or off, since when and by whom, above the preview.
- Acceptance: matches the stored setting; off by default (decision B6).

### T16.9 Reviewer speed: keyboard flow and a staff-wide find
- Status: done (2026-11-19; the viewer already had n/p for the next and previous item, c to tick, , and . for pages, z to zoom and ? for the key list with a visible button, so only the list find was added: it now also matches record number, applicant and permit type)
- Goal: in the viewer, next and previous finding, confirm, and dismiss from the keyboard (shown in a short key list); the projects list also finds by record number and applicant name.
- Acceptance: keys do nothing while typing in a field; documented in the viewer; list filter covers record number and applicant.

### T16.10 Audit-log viewer (deferred)
- Status: deferred until a county asks (public-records requests).
