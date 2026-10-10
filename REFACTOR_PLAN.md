# TRACE-C Structural Evidence Extraction — Phased Refactor Plan for Codex

**Prepared:** 2026-10-10  
**Status:** PROPOSED — review and approve each phase before implementation  
**Repository snapshot reviewed:** user-provided `TRACE-C-main.zip` 
**Mission:** increase the breadth, recall, and traceability of **structural-document evidence extraction**, without compromising existing provenance/integrity protections.

> **CODING-AGENT EXECUTION RULE:** Do **not** implement the entire plan in one run. When first given this document, execute **Phase 0 only** (re-audit the actual current checkout, collect baseline, design concrete interfaces, and report). Do not edit application code during Phase 0. Ask for approval before Phase 1 and separately before every subsequent phase. Do not push, merge, or run uncontrolled cloud calls without explicit approval.

## 0. Scope, goals, and non-goals

### In scope

- Structural engineering **PDF** input: drawing sets, general notes, schedules, sections, foundation plans, structural reports, and calculation pages, including native-text, image-only, mixed raster/vector, and outlined-lettering PDFs.
- Adaptive processing per **page and region**: native PDF text; optional OCR; tables; high-resolution visual crops; Gemini interpretation when enabled.
- Broad/open-world engineering fact **discovery** (not limited to predefined keyword patterns), followed by typed interpretation.
- Within-document association of component/detail/schedule references and applicable qualifications.
- Grounded citations to source PDF coordinates and immutable source observations.
- Explicit unresolved/needs-review states, coverage accounting, checkpointed processing, and measurable evaluation.

### Out of scope for this migration

- Cross-document geotechnical comparison, compliance judgments, code enforcement, engineering approval, and design safety conclusions.
- New DWG/DXF/IFC ingestion now. Use pluggable interfaces and document PDF-only support explicitly; these can be future adapters.
- Replacing the existing paired-report workflow or frontend/database wholesale.
- Cloud uploads without user authorization, spending money, automatic billing upgrades, or enabling public source-document uploads.
- Retraining a vision or OCR model before we have diagnostics and an accuracy baseline.

### Success definition

1. From an unfamiliar structural PDF, produce **source-grounded engineering claims** with correct subject, parameter, raw/normalized values, units, qualifiers, conditions, sheet/page, and region coordinates where resolvable.
2. Distinguish `FOUND` (existing mechanically source-verified semantics), unverified proposal, ambiguous, and abstention from *professional verification*. **Never imply engineering approval.**
3. Detect and disclose unprocessed/unresolved engineering regions; do not silently report extraction success.
4. Improve positive recall on frozen development cases **without worsening false positives**; report all metrics on a project-level holdout, separately from regression fixtures.
5. Runs remain reproducible, rate-limited, bounded, resumable, and usable **offline** with Gemini disabled.

## 1. Current repo — treat these as the compatibility baseline

The following paths were confirmed in the supplied ZIP. On your first run, verify they still exist in the **actual working branch**; if the repository differs, update this plan and stop rather than blindly applying stale paths.

| Existing path | Role / instruction |
|---|---|
| `src/pipeline/run_structural.py` | **KEEP** structural-only CLI; still accept exactly one structural PDF and no geotechnical guidance. |
| `src/pipeline/run_pipeline.py`, `src/comparison/` | **DON'T CHANGE** during extraction-only migration. |
| `src/ingestion/document_pair.py` | **KEEP** source identity, SHA-256 and `StructuralInput` semantics. |
| `src/extraction/baseline_candidate_extractor.py` | **KEEP** native-text/positioned candidates; expand with separate semantic discovery adapters, not a destructive replacement. |
| `src/ocr/selection.py`, `src/ocr/integration.py` | **EXTEND** region-level routing and orchestration while preserving normal behavior by default. |
| `src/ocr/rendering.py`, `src/ocr/tiling.py` | **KEEP** rendering/coordinate transforms and tile geometry; add resumable tile-level inference. |
| `src/ocr/paddle_backend.py`, `src/ocr/doctr_backend.py`, `src/ocr/disagreement.py` | **KEEP** as OCR baselines and independent-reader safeguards; don't globally relax confidence gates. |
| `src/ocr/regions.py`, `src/ocr/ruled_tables.py`, `src/ocr/pp_structure_backend.py` | **EXTEND** note/table topology; benchmark before adding another layout dependency. |
| `src/ocr/checkpoints.py`, `src/ocr/artifacts.py`, `src/ocr/models.py` | **KEEP** integrity-bound checkpoint/source provenance; extend metadata safely. |
| `src/evidence/rules.py`, `src/evidence/tables.py` | **KEEP** deterministic rules and verified table checks; add an independent discovery path. |
| `src/evidence/proposals.py`, `src/evidence/grounding.py` | **KEEP** existing proposal and literal-citation gates. Gemini results must enter as unverified proposals. |
| `src/evidence/schema.py`, `src/evidence/validate_evidence.py`, `src/evidence/extract_evidence.py` | **KEEP v1** until a versioned, backward-compatible schema migration has tests. |
| `src/evaluation/`, `benchmarks/diagnostic_crops/oaks_v2/`, `tests/` | **PRESERVE** frozen references and regression tests. Do not edit source-checked truth to make new output pass. |
| `docs/instructions/structural_only_validation_2026_10_10.md` | Reference baseline/limitations; verify current checkout rather than assuming later changes. |

Historical development result in ZIP: 6/6 selected native structural facts recovered; **0/6 OCR-dependent** structural target facts recovered in the October 10 crop benchmark. Twelve selected structural facts total; this is a small *development* evaluation, not blind accuracy. A documented 24-tile image-only page was interrupted without reusable in-progress tile results. Historical full test suite in audit: 333 passing tests; **re-establish the baseline on the checkout before implementation.**

## 2. Target logical architecture

```text
             Structural PDF (source hash, project ID)
                            |
                 Document / Page Profiler
            [native, raster, vector, size, rotation]
                            |
                   Region Manifest + Router
           /                 |                 \
  Native Text + Layout   OCR/Charts/Tables     Visual Crops
  (PyMuPDF; existing)    (Paddle/docTR)     (Gemini opt-in)
           \                 |                 /
                 Source Observations Store
            [immutable tokens/boxes/crops/hashes]
                            |
             Candidate Engineering Fact Discovery
            [existing rules + open-world proposals]
                            |
              Typed Semantic / Component Linking
              [conditions, tables, references]
                            |
           Independent Source-Grounding Validation
                 /                     \
         Validated existing         Unverified / Needs Review
         evidence path             (explicit failures)
                 \                     /
              Evidence + Coverage + Diagnostic Export
```

Important distinction: Gemini can propose spatial links or clarify unreadable content, but **a well-formed model JSON response is not evidence**. Explicit evidence identifiers, coordinates, and independent source checks are required. If an OCR-positive cannot pass existing checks, retain it in review rather than silently promoting it to `FOUND`.

**Minimal new boundaries (illustrative only; Codex should finalize during Phase 0):**

```text
src/structural/
  __init__.py
  profiler.py              # PDF and page/region manifest
  router.py                # policy-driven bounded region dispatch
  diagnostics.py           # stage-by-stage reason codes
  discovery.py             # broad engineering proposal discovery
  relations.py             # same-document detail/component links
  orchestrator.py          # thin integration around existing services
  visual/
    __init__.py
    provider.py            # small typed provider protocol
    gemini_provider.py     # OPTIONAL Google Gen AI SDK adapter
    prompt.py              # versioned prompts and schema
    proposal_schema.py     # constrained model output
    grounding.py           # crop -> PDF and evidence anchors
```

Do not introduce a second backend, distributed queue, message broker, graph database, or mandatory vector database merely to support extraction.

## 3. Cross-cutting invariants (NON-NEGOTIABLE)

1. **Never alter source evidence to match expectations:** no modified benchmark truth, no fabricated citations, no assigning numbers to components without a supported link.
2. Preserve project/document identity, source SHA-256, page/sheet IDs, PDF coordinate frame, raw text, primary OCR polygons, reading actions, model/engine details, and integrity checks.
3. Preserve `raw` -> `proposed` -> `confirmed` -> `review` layering. Existing `FOUND` is *software-source-validated*, **not** professionally approved; `engineering_verified` remains `false`.
4. Preserve the semantics of `comparison_ready`: unresolved scope/conditions cannot be marked comparison-ready. An unverified VLM proposal must be `comparison_ready: false`.
5. No silent breakage of CLI arguments, JSONL filenames, source cited hashes, or existing contracts. New outputs should be **additive** until explicitly approved schema versioning.
6. No geotechnical-document ingestion, guidance, selector, or cross-document matching in `run_structural`.
7. Never upload raw documents, credentials, page images, or OCR text to third parties unless that **run** explicitly enables cloud processing and the source is authorized.
8. Secret handling: `GEMINI_API_KEY` from environment / ignored `.env`; never commit or print credentials, never store them in checkpoints, exceptions, or prompts.
9. Offline default and deterministic mockable provider: tests and normal local extraction work with zero network calls and no cloud key.
10. Strict run budgets (requests, retries, per-region timeout, output size, image pixels, concurrency). Return partial coverage and `UNRESOLVED` on budget/quota failure, never an invented successful extraction.
11. Repeatable inference artifacts: store crop hash, source hash, model ID, prompt/schema version, selection/resize metadata, request options, returned JSON, result status, and timestamps **excluding secrets**. Cache only with explicit policy and authorization.
12. Keep held-out and consent-restricted documents protected. Oaks benchmark is exposed development data. Do not use reserved `test_data` or new private source documents unless explicitly approved.
13. Work on a separate branch. No force-push, destructive cleanup, mass deletion, or unreviewed database/requirements migration. Save a rollback point and meaningful phase commits.

## 4. Gemini free-tier integration specification

### Why and where

Gemini is a **targeted visual proposal generator** for high-information regions (drawing details, unruled tables, difficult annotations, symbol/leader-line relationships), **not** the baseline OCR engine and **not** a substitute for deterministic source verification.

- Use Google's maintained **`google-genai`** Python SDK, installed via a separate optional requirements file such as `requirements-vision.txt`; do not add a mandatory cloud SDK to the base offline environment.
- The model ID must be provided by configuration, e.g. `TRACE_C_GEMINI_MODEL`. Do **not** hardcode an assumed forever-free model or assume the same rate limit for every account. On an explicitly authorized pilot, use a currently available Gemini **Flash class multimodal model** that is listed as free for the project's account in Google AI Studio; log the resolved model ID.
- The key is read from `GEMINI_API_KEY`. `GEMINI_API_KEY` missing while visual mode disabled is normal; missing when Gemini selected is a configuration failure with no HTTP attempt.
- For image calls, prefer a **bounded PNG/JPEG crop** plus relevant OCR/native text and neighboring sheet/detail context. Use SDK image part bytes and schema-constrained JSON output (Pydantic). Avoid full-document upload and huge downsampled drawing pages unless a documented pilot proves it is appropriate.
- Ensure coordinate transforms from rendered crop pixels to original PDF points are invertible and checked. A model-proposed box is **not** considered a verified source box until mapped and tested.
- Prompts prohibit guessing absent dimensions, inventing units, resolving visually ambiguous component links, or claiming code compliance. Ask for `null` / `unresolved` and an explanatory reason when content is unreadable.
- A VLM should primarily target **semantics/associations**; if exact values are machine-readable, pass those ground-truth transcription candidates to it and require citations to source observations.
- Store result status separately from API/network status. `200 OK` with plausible JSON is not a validated engineering claim.

### API safety and free-tier operation

- Require explicit `--visual-provider gemini` **and** an explicit privacy/authorization confirmation flag such as `--allow-cloud-document-processing`. No implicit uploads based on presence of an API key.
- Require `--visual-max-requests`, `--visual-max-regions`, and controlled page targeting; use conservative defaults and a dry-run selector before any paid/API-consuming calls.
- Implement exponential backoff **with jitter** for retryable 429/5xx and honor Retry-After when present. Finite retries only; no unbounded retry or automatic paid fallback.
- Maintain a request/crop usage ledger including tokens, latency, provider response, selected region and quota exhaustions. Do **not** log raw sensitive content by default; any stored prompts/images must honor local security settings.
- On free-tier limits reached, stop cloud calls, preserve candidate status and resume capability, and produce an `INCOMPLETE_QUOTA` coverage reason. Never automatically enroll in billing or silently switch to a paid model.
- Gemini free-tier terms warn about use of submitted content to improve products and potential human review. Do not send confidential/private client plans without explicit permission and a suitable privacy arrangement.
- Provider-independent interface makes it possible to replace the cloud model without rewriting extraction/provenance/storage.

### Proposed *conceptual* provider contracts

```python
@dataclass(frozen=True)
class VisualRequest:
    document_sha256: str
    page_number: int
    region_id: str
    crop_image: bytes
    crop_mime_type: str
    crop_sha256: str
    transform_crop_px_to_pdf: dict
    native_ocr_context: list[dict]
    page_context: dict
    requested_capabilities: tuple[str, ...]

@dataclass(frozen=True)
class VisualProposal:
    subject_text: str | None
    predicate: str | None
    raw_value: str | None
    unit: str | None
    qualifier: str | None
    conditions: list[str]
    supported_token_ids: list[str]
    source_crop_bbox_px: tuple[float, float, float, float] | None
    proposed_relation_targets: list[str]
    ambiguity_reasons: list[str]
    status: str  # PROPOSED_UNVERIFIED or UNRESOLVED
```

These are **design sketches**, not an instruction to replace existing JSONL schemas directly. Finalize the actual typed and serialized contracts in Phase 0 and version them before rollout.

## 5. Structural evidence semantic model

Use an **extensible** normalized representation, retaining raw source content and any existing fields:

- `subject`: structural component or applicable scope (`footing`, `retaining_wall`, `beam`, `general_design`, etc.).
- `predicate`: typed engineering parameter such as `allowable_bearing_pressure`, `minimum_embedment_depth`, `reinforcement_spacing`, `concrete_compressive_strength`, or a clearly named novel predicate.
- `value`: raw quote; optional exact Decimal numeric value; normalized unit; `min/max/nominal/range` status.
- `qualifier` and `conditions`: material, foundation type, load case, zone, note override, exception, code edition, and engineering scope **when stated**.
- `source`: file/document hash, page/sheet, region, normalized text-character spans or visual evidence anchor, PDF bounding box, and crop snapshot/hash.
- `association`: component ID, detail ID, schedule row/column, reference target, and an explicit verification state.
- `provenance`: source method (`NATIVE_TEXT`, `PADDLE`, `DOCTR`, `GEMINI_PROPOSAL`, etc.), model/version/config/prompt version, and confidence signals (not a single self-reported certainty).
- `status`: existing compatible evidence/review statuses and detailed reason codes.

Example: `3,000 psf` on S-101 is not interchangeable with `3,000 psi` concrete strength. A footing table's minimum and maximum pressures must not be collapsed into one unqualified fact. Reinforcing `#4 @ 18" O.C.` must **not** be attached to a footing unless the leader/table/detail association supports it.

**Suggested reason codes:** `NOT_LOCALIZED`, `SOURCE_TEXT_MISSING`, `OCR_READING_CONFLICT`, `TABLE_HEADER_UNRESOLVED`, `TABLE_ROW_ASSOCIATION_UNRESOLVED`, `SOURCE_BOX_INVALID`, `COMPONENT_ASSOCIATION_UNRESOLVED`, `CONDITION_MISSING`, `QUALIFIER_CONFLICT`, `GEMINI_UNAVAILABLE`, `GEMINI_QUOTA_EXHAUSTED`, `MODEL_SCHEMA_INVALID`, `UNSUPPORTED_SOURCE_TYPE`, `REGION_NOT_PROCESSED`. Keep existing reason-code compatibility unless explicitly migrated.

## 6. Phase plan (approve one at a time)

### Phase 0 — Re-audit actual checkout and freeze baselines [NO PRODUCTION CODE CHANGES]

**Purpose:** sync this plan against actual repo HEAD; discover changes since user ZIP; determine the exact cause of the six missed OCR facts.

Tasks:

1. `git status`, current branch/commit, tree, docs, dependencies, tests; preserve uncommitted work.
2. Run available offline tests (`python -m unittest discover -s tests -q`) and record exact version, pass/fail, runtime, environment and missing extras. Do not install major OCR dependencies or run cloud calls without permission.
3. Inspect existing structural CLI, ingestion, raw OCR format, extraction candidates, proposals, cited grounding and integrity validation. Map actual data/control flow.
4. Use saved results and frozen Oaks v2 references to trace each of six missed structural OCR target facts from region -> OCR primary/secondary -> review action -> phrase/table reconstruction -> proposal -> verification -> final outcome. If source artifacts are absent, flag missing diagnostics rather than pretend to reproduce them.
5. Produce `docs/refactor/PHASE_0_BASELINE.md` with a preserved/replaced/adapted matrix, source-root path map, exact interface proposals, benchmark and expected risks. Propose phase-specific tests and performance budgets.
6. Do not edit `.gitignore`, input test references or generated outputs; do not silently create billing credentials or secrets.

**Gate / stop:** owner reviews Phase 0 report and authorizes Phase 1. **Do not modify application code** in Phase 0.

### Phase 1 — Diagnostic instrumentation and end-to-end coverage

**Purpose:** understand failures without changing what counts as verified evidence.

Tasks:

- Introduce per-region/per-fact explainable diagnostics, tied to existing tokens/candidates and evidence IDs; distinguish recognition vs layout vs interpretation vs validation failures.
- Add a coverage manifest: page, region type, method attempted, processed/skipped/failed, unresolved reason, duration, citations available, and source hashes.
- Report the six known OCR misses correctly; if an artifact is missing, explicitly mark `DIAGNOSTICS_UNAVAILABLE`.
- Keep existing outputs unchanged; emit new artifacts additively (e.g. `structural_region_manifest.jsonl`, `structural_failure_trace.jsonl`).

**Acceptance:** unchanged previous confirmed claims/tests; deterministically reproducible diagnostics; every known missed fact has a supported explanation or declared missing artifact. Owner approval before Phase 2.

### Phase 2 — Recoverable tile work, region routing, note/table assembly

**Purpose:** eliminate needless reprocessing and restore OCR-positive engineering context.

Tasks:

- Add integrity-bound **tile-level** checkpoints (PDF hash, page, tile geometry, render transform, OCR model weights/config/runtime/code hash) and atomic writes before merging a complete page.
- Support resumable runs from successfully persisted tiles; interrupted/failed sections remain unresolved and visible.
- Add per-region routing: native text by default, OCR for genuinely unread areas, optional table reconstruction, fine-grained hybrid pages, no forced entire-sheet OCR unless required.
- Improve row/header/footnote/units topology and safe paragraph continuation proposals, preserving table source boxes and qualified statements.
- Keep OCR disagreements flagged. Do **not** globally force a token from `REVIEW` to `KEEP_PRIMARY` to raise recall.

**Acceptance:** interrupt/restart matches uninterrupted token outputs/provenance on controlled fixtures; runtime bounded; table assumptions are explicit; frozen negatives remain unresolved; correct complete positive notes/tables improved when genuinely supported. Owner approval before Phase 3.

### Phase 3 — Optional Gemini visual proposal adapter (pilot on bounded regions)

**Purpose:** interpret structural details that OCR alone cannot associate.

Tasks:

- Add `VisualEvidenceProvider` contract, fake/offline provider for tests, explicit Gemini adapter with `google-genai`, and configuration validation.
- Start with a **small owner-authorized** collection of structural crops from the Oaks development set (e.g. bearing table, reinforcement callout, footing detail), then later unseen sources.
- Version prompts and JSON schema, pass only relevant source regions + text, request possible component associations, text/visual anchors, and unresolved reasons.
- Store the returned claims as `PROPOSED_UNVERIFIED`; **never** bypass original source-token/claim validation.
- If literal OCR token provenance is absent (outlined lettering or badly scanned annotation), store a distinct visual-anchor proposal with precise crop/hash/transform. Do **not** stuff fictional OCR token IDs into source citations or force it into existing `FOUND` v1.
- Only after a dedicated independent source-anchor verification mechanism exists, propose a separately versioned visual-confirmed evidence class for owner review.
- Implement authorization, quotas, retries, provider errors, disabled-mode behavior, and fixture-based tests with **zero** real API usage in CI.

**Acceptance:** reliable schema handling on mocked outputs, no secret leakage, coordinate tracebacks, coherent incomplete statuses, and **measured** benefit from a bounded authorized pilot. Owner approval before Phase 4.

### Phase 4 — Open-world semantic discovery, versioned schema and within-document links

**Purpose:** support unseen engineering concepts instead of only fixed `STRUCT_CONCEPTS`/`RULES`.

Tasks:

- Add generic candidate discovery across native/OCR/visual regions; keep existing rules as high-precision baselines.
- Normalize subject/predicate/value/unit/qualifier/condition/source. Unknown engineering concepts should be retained as typed candidates, not silently dropped.
- Resolve only *within-document* relationships: sheet ↔ detail; callout ↔ component; schedule row ↔ member; general notes ↔ scoped component. Carry explicit unresolved association where ambiguous.
- Validate numerical values and unit conversions deterministically; do not infer missing conditions from code or geotechnical recommendations.
- Introduce a `schema_version: 2` only through additive serializers, parallel outputs, migrations, tests, and independent re-verification. Existing v1 exports and CLI remain available.

**Acceptance:** demonstrate new categories on held-out engineering notations without inventing facts; source click-through to actual page region; no migration breakage. Owner approval before Phase 5.

### Phase 5 — Multi-project blind evaluation and controlled rollout

**Purpose:** quantify actual generalization and operational cost before declaring reliability.

Tasks:

- Assemble consented, source-verified cases from **multiple firms/projects**, mixing native PDFs, mixed raster/vector, scan-only, note-heavy, table-heavy, graphical annotations, and structural calculations.
- Project/document-level holdout, not random page splits from the same drawing set. Keep Oaks as development regression.
- Score candidate recall and validated-fact precision/recall separately; numerical exactness, units/conditions, table associations, component linking, source-box localization, duplicate rates, coverage, abstention, runtime, memory, cloud requests and spend.
- Evaluate 3 configurations on **identical** cases: current baseline, enhanced text/OCR, enhanced text/OCR + opt-in Gemini. Report confidence intervals on small samples where feasible.
- No automatic switch of the production default until owner reviews benefits, false-positive risks, costs, and privacy implications.

**Acceptance:** publish an honest test report with failure examples, frozen settings, representative unseen cases and regression outcome; explicit go/no-go decision.

## 7. Test requirements per PR/phase

At minimum:

- `python -m unittest discover -s tests -q` completes; record test count (the 333 baseline is historical, not guaranteed for this checkout).
- Old structural CLI works with one structural PDF and zero cloud configuration.
- Paired `run_pipeline.py` behavior and comparisons unchanged; no geotechnical guidance enters structural-only extraction.
- Raw/preliminary/review/confirmed exports retain integrity-bound meaning; tamper tests fail on modified source/citation/proposal payloads.
- Mock Gemini provider returns correct normalized typed *proposals*; simulated bad JSON, absent source, quota failures, 429, timeout, and hallucinated text remain unresolved.
- Visual crop/source coordinate mapping tested on rotated/scaled/large sheets.
- Interrupted tiles produce resumable, integrity-bound partial state; results after resume match a complete run.
- Wrong unit, wrong number, wrong row, wrong component, unsupported cross-note merge, invisible crop and missing qualifier test as **negative cases**.
- Benchmark scores are reported **for selected executed cases only**, with skipped tests excluded; distinguish native, OCR, VLM-assisted, and fully visual-only evidence.
- No actual cloud API calls in unit tests, CI, or phase reports without explicit owner consent.

Suggested **quality targets** for later owner approval (not guarantees): zero fabricated/unsupported accepted critical numerical claims on the evaluation sample; improvement over the OCR-positive 0/6 development benchmark; higher recall with no degradation in held-out critical-digit/unit/component accuracy. Define statistically meaningful thresholds after collecting sufficient independent data.

## 8. Repo workflow for Codex

1. Read this plan, `README.md`, `docs/instructions/project_context.md`, `docs/instructions/structural_only_extraction.md`, `docs/instructions/structural_only_validation_2026_10_10.md`, and affected source/tests. The user may also supply `TRACE_C_REPOSITORY_AUDIT.md` as a reference audit; prefer current checkout source over that snapshot.
2. During **Phase 0**, inspect only and write the audit deliverable. If the worktree is dirty, STOP and report rather than changing/overwriting it. If `docs/refactor/` doesn't exist, creating only the requested Phase 0 report is allowed.
3. Propose phase-specific new dependencies with licensing, RAM/CPU/API cost and integration consequences; do not install by default in Phase 0.
4. For approved implementation phases, start a fresh branch (suggested `refactor/structural-evidence-v2`) only after confirming the worktree/owner preferences. Use minimal, easily reviewable commits.
5. Each phase's final response must state modified files, tests run (and failures), evidence of acceptance criteria, known limitations, privacy/API usage, and exact next-phase proposal.
6. **STOP after each approved phase**. Never continue to the next phase on your own.

## 9. Explicit first Codex task (copy/paste)

```text
Read REFACTOR_PLAN.md carefully, then inspect the actual current TRACE-C repository.
Execute PHASE 0 ONLY. Do not modify application code, dependencies, tests, fixtures,
benchmarks, Git history or output files. Do not call Gemini or any other cloud API.
Re-run offline tests if dependencies permit, map the current structural extraction
path, diagnose the six missed OCR-dependent development facts using the frozen
artifacts if present, and produce docs/refactor/PHASE_0_BASELINE.md.
Your report must include: current commit and worktree status, diagram/data flow,
exact functions/files to preserve or change, unresolved failure explanations,
proposed interfaces for adaptive region routing and Gemini visual proposals,
security/privacy constraints, prioritized implementation milestones, and tests
needed for each milestone. Clearly mark anything not inspected or not run.
Finish with a go/no-go recommendation and ask for approval before Phase 1.
```

## 10. External implementation references (verify against current official docs before coding)

- Google Gen AI maintained Python SDK: https://github.com/googleapis/python-genai
- Gemini structured outputs: https://ai.google.dev/gemini-api/docs/structured-output
- Gemini image understanding: https://ai.google.dev/gemini-api/docs/image-understanding
- Gemini rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
- Gemini pricing/Free Tier and data usage: https://ai.google.dev/gemini-api/docs/pricing
- Gemini unpaid services data terms: https://ai.google.dev/gemini-api/terms

---

**Decision recorded:** Gemini free-tier API is permitted as an *optional*, **explicitly enabled**, bounded image-understanding provider. The owner has **not** yet authorized any source-document upload or a live cloud API run; only an architectural planning choice has been made. First Codex run = Phase 0 only.
