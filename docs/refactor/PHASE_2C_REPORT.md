# Phase 2C — source-grounded engineering context assembly

## Pre-implementation audit (recorded before application changes)

The clean branch starts at `13b05852f72bba4354313efd5db1152d5b03d799`, the
GitHub merge of Phase 2B PR #3. Published Phase 2B commit `2b70620` is an ancestor
of fetched `origin/main`. Local main was fast-forwarded, then the dedicated
`refactor/phase-2c-context-assembly` branch was created. No AGENTS.md applies.
Baseline: 421 tests passed in 69.819 seconds, with no skips or failures.

Integration contracts inspected:

- `ocr/artifacts.py`: immutable native block observations flatten original lines;
  tokens retain source hash, rotated-page geometry and reader provenance. Recover
  native lines only from an exact matching source PDF block, never from guesses.
- `ocr/models.py`, `ocr/regions.py`: existing token line/region/table identifiers,
  integer row/column/spans and polygons remain authoritative. Legacy cell sidecars
  lack a top-level authoritative digest; do not trust them as association evidence.
- `ocr/integration.py`, `structural/processing.py`: opt-in routing has independent
  hash-bound geometry/coverage artifacts. Preserve this mode and its unknowns.
- `ocr/checkpoints.py`: reuse the existing durable SHA-256 envelope/store in a
  separate context namespace, binding original inputs, absence, configuration and
  rules. Do not alter inference/checkpoint contracts or raw tokens.
- `evidence/extract_evidence.py:load_run`, `validate_evidence.py:validate_run`:
  authoritative input/source/canonical output validation can guard offline assembly.
- `evidence/grounding.py:safety_reason`: preserve reader REVIEW/ABSTAIN, primary
  hypothesis and seam safeguards; new layout relationships do not authorize claims.
- `evidence/continuations.py`, `tables.py`, `context.py`: existing narrow, verified
  extraction rules remain untouched. Context assembly is a parallel representation,
  never a replacement for those rules or an input to confirmed evidence.
- `pipeline/run_structural.py`: add a default-off post-extraction hook and offline
  structural-only exporter. Do not alter OCR settings or existing v1 summaries.
- `structural/run_diagnostics.py`: additive context diagnostics must bind artifacts
  and distinguish missing context from changed/corrupted context.

Planned acceptance: deterministic source-cited objects and typed relationships;
supported, REVIEW, unresolved and competing states; exact text separate from
normalization; explicit reference scope; conservative topology; legacy byte parity;
interruption/resume and rehashed-tamper rejection. No cloud, new dependencies,
semantic acceptance changes, reserved data or later-phase implementation.

## Implementation and data flow

Phase 2C adds an explicit structural-only `--context-assembly` flag and an offline
`python -m src.structural.run_context` exporter/validator. Routing is optional.
Raw observations and canonical extraction run first. Context is assembled into a
fresh independent directory, then the existing diagnostic exporter binds it.
Neither candidates nor confirmed evidence consume the new objects. Every record
has `comparison_ready: false`, `engineering_verified: false` and
`evidence_status: ASSEMBLED_CONTEXT_ONLY`.

Data flow: validated source PDF + canonical observations + existing reading
decisions + cell assignments → exact native block/line matching or OCR line
grouping → notes, assigned table cells, quantities and explicit scoped references
→ independent context JSONL, diagnostics, summary and durable page checkpoints.
Existing OCR, confidence thresholds, seam repair, geotechnical extraction,
comparison, semantic rules and confirmed-evidence validation are unchanged.

Created:

- `src/structural/context_schema.py`: frozen dataclasses/enums, finite canonical
  JSON, content IDs, independent record envelope and configuration limits.
- `src/structural/context_assembly.py`: pure deterministic assembly, explicit
  criteria, original source citations and unresolved/competing/REVIEW links.
- `src/structural/run_context.py`: validated structural input adapter, exact
  native line recovery, durable checkpoints/export, authoritative rebuild and CLI.
- `tests/structural/test_context_assembly.py`: controlled positive, false-link,
  integrity, resume, rotation and legacy compatibility tests.
- `docs/refactor/PHASE_2C_REPORT.md`: this report, including the pre-edit audit.

Modified:

- `src/pipeline/run_structural.py`: default-off post-extraction flag/hook.
- `src/structural/run_diagnostics.py`: optional context binding, missing-artifact
  traces and context coverage; internal assembly avoids recursive context checks.
- `README.md`: current phase status and report links.
- `docs/instructions/structural_only_extraction.md`: commands, artifact meanings,
  integrity/resume behavior, limits and compatibility.
- `docs/instructions/ocr_development_plan.md`: current phase boundaries.

No dependencies or other application modules changed. The plan, all prior phase
reports and all 14 tracked benchmark/reserved-data metadata files were compared
byte-for-byte with `origin/main`; all 19 protected files are unchanged. No reserved
documents were inspected. Runtime logs/measurements are under `/tmp/trace_c_phase2c_*`;
synthetic source/output directories are temporary, not committed.

## Independent schema

`structural_context.jsonl` is stable sorted JSON, one object or relationship per
line. All IDs use a 24-hex-character prefix of SHA-256 over the typed body. Ordered
lines/header inheritance retain order; source token input ordering is canonicalized.

| Field/type | Meaning |
|---|---|
| `schema_version: 1`, `artifact_type: TRACE_C_STRUCTURAL_CONTEXT_V1` | Independent context schema, not a v1 evidence replacement |
| `record_type: OBJECT/RELATIONSHIP` | Separates source observations from proposed contextual links |
| Object `kind` | LINE, NOTE_BLOCK, SECTION, TABLE, ROW, COLUMN, CELL, QUANTITY, UNIT, CONDITION, FOOTNOTE |
| Relationship `kind` | CONTAINS, CONTINUES, HEADER_TO_CELL, ROW_IDENTIFIER, QUANTITY_TO_UNIT, FOOTNOTE_APPLIES, CONDITION_APPLIES |
| `state` | OBSERVED, SUPPORTED, REVIEW, UNRESOLVED, COMPETING |
| `source`, `citations` | Project/document/hash/path/page/frame, token IDs/polygons, exact raw token text, normalized citation spans, engine/model/version/confidence, reader role/action, comparison/render/region/line/tile/cell/seam lineage |
| Object `data` | Exact text, constituent lines, observed topology, row/column/spans, reference markers/scopes, raw and normalized quantity/unit representations |
| Relationship `from_id`, `target_ids`, `data`, `reason_codes` | Endpoints, explicit inheritance/applicability, competing cell IDs, observed alternatives and missing prerequisites |

Native lines retain exact PDF line strings, original block line indices, normalized
character offsets into the original token, rotated polygons, and unclipped bounds
when clipping occurred. Quantity character spans are explicitly relative to parent
text; token citation spans remain relative to whitespace-normalized original tokens.
No character-level glyph box is claimed. Normalization removes numeric grouping
commas using Decimal and applies explicit unit aliases only; no unit scaling,
engineering computation or assumed unit occurs. Source strings remain separate.
Ranges, fractions, compound dimensions and compound units retain unresolved,
unnormalized quantity fragments with their complete parent source text. Qualifier
wording has explicit source spans and unresolved quantity applicability; a word
such as maximum is never globally assigned to every quantity in a passage.

`structural_context_diagnostics.json` reports page/source processing state,
represented/unrepresented tokens, unavailable native line boundaries, object and
relationship counts, REVIEW/competing/unresolved causes and zero added evidence.
`structural_context_summary.json` binds inputs, absent artifacts, layout, rules,
configuration, dependencies, upstream model provenance and both output hashes.
It is written last. `SUPPORTED` is a relationship state, never FOUND or approval.

## Association and abstention criteria

| Relationship | Required source support | Abstention/REVIEW cases |
|---|---|---|
| Within-line OCR text | Same source page, full reader/model identity, region and explicit line ID; aligned contiguous geometry | Missing identity stays isolated; overlapping/distant fragments do not become one line |
| Native continuation | Exact source block/text/rotated polygon match; consecutive original line indices; no new list marker, heading or sentence boundary | No unique source match means unavailable line boundaries; clipped source lines propagate REVIEW |
| OCR continuation | Same source/reader/model/region, aligned small gap, explicit unfinished phrase plus observed numeric/unit, ASTM or conditional complement | Proximity, unrelated text, changed reader/model, cross-region splits, new bullets/notes or terminal sentences cannot establish a join |
| Section membership | Heading and member notes occupy the same original native block | A nearby heading alone gives unresolved section scope |
| Header inheritance | Existing source-bound row/column/spans, preceding contiguous nested header chain, explicit recognized header/unit text, exact leaf-column span and header above value geometry | Missing/discontinuous headers, data-row borrowing, row spans and overlapping competing cells are unresolved; multiple cell values are not selected |
| Row identifier | Single explicit ID/footing label in the assigned row's first single column | Missing/competing labels stay unresolved; no ID guessed from conventions |
| Quantity/unit | Explicit inline unit or single explicit unit-bearing member of supported header inheritance | Missing, mixed or competing units stay unresolved; unrelated columns cannot supply units |
| Footnote applicability | Explicit matching marker/reference, unique complete definition from same source/reader and assigned table, or bounded below the sole table in that observed region | Duplicate markers, incomplete notes, unrelated tables/readers or unreferenced notes stay unresolved/competing; no global propagation |
| Scope | Full-span marked table title → TABLE; marked first-column row ID → ROW; marked value → CELL; qualifications in constituent note line → NOTE_BLOCK | Section/global applicability is not guessed; inherited conditions are never engineering-verified |

All links preserve the existing per-reading `safety_reason` gates. Unsafe source
tokens, unresolved seams, failed pages, non-primary readers and clipped/review
context cannot become supported relationships. These layout rules do not override
the stricter multi-token `verify_claim` policy because context never enters it.
Secondary hypotheses remain available upstream and are explicitly counted as
unrepresented rather than substituted into assembled primary text.

Successful artificial examples: a numbered negative requirement ending `depth of`
and continuing `less than 12 inches, unless otherwise noted.` becomes one block
with separate lines/citations; a Dimensions parent header with Depth/Width unit
leaves retains its explicit inheritance; `F1*`, a starred table title and a starred
value produce separate ROW/TABLE/CELL scopes when the complete definition exists.
Deliberately unresolved examples: nearby waterproofing after `depth of`, units in
the next column, two competing starred notes, missing headers, `12 / 24` in one
cell, an unrelated adjacent schedule and a cross-region continuation.

## Provenance, persistence and compatibility

The existing Phase 2A `Checkpoints` store supplies atomic replace/fsync, envelope
integrity and code/runtime binding. A separate context namespace has page results
and INCOMPLETE/INTERRUPTED/COMPLETE progress, with committed page IDs. Context rules,
all source-bound inputs, absent comparison files, native layout, configuration and
upstream model metadata are additionally bound. Source checks run before/after
assembly and before publishing the summary. Corruption or changed bindings stop
reuse. Page results are reconstructed on resume/validation to reject rehashed
forgeries; completed checkpoints are recopied durably into a fresh destination.

Interruption after one committed page followed by resume produces byte-identical
context artifacts to uninterrupted export. This is page-level deterministic local
assembly, not a new OCR persistence system. Resume does not promise to avoid
reconstructing context: semantic integrity is favored over avoiding cheap CPU work.
OCR inference is never called by the offline exporter. A resumed OCR run has a
different input summary/path bundle and receives fresh context rather than silently
reusing a stale context result. Existing tile inference/resume remains unchanged.

Limits are 10,000 source tokens per page, 32 lines per note and 2,000 assigned cells
per table. Token exhaustion stops the export with an incomplete/interrupted journal;
note/cell limits retain explicit unresolved links and incomplete context coverage.
Source processing status remains separate from context processing status and
engineering completeness, which is always false.

Explicitly disabled secondary OCR permits inspectable REVIEW context despite an
absent comparison artifact, binding that absence. Missing comparisons for checked
OCR or an enabled reader are rejected. Routed artifacts must pass the existing
authoritative summary hashes; missing/corrupted routing inputs cannot be ignored.
Geometry-only topology is not promoted into text/cell associations. Legacy inference
checkpoint bindings are unchanged. Existing routing binds all structural source
modules, so older routed checkpoints correctly require a fresh run after this
migration; their integrity policy was not relaxed.

The baseline compatibility tests load `run_structural.py` from merged commit
`13b0585` without changing the checkout. At identical input/cache/output paths,
all non-diagnostic canonical/intermediate files and function results match byte for
byte for native notes and injected primary-only OCR. Enabling context adds separate
files; additive diagnostics bind them. Independent offline export also leaves every
existing source-run file unchanged. The existing Phase 2B legacy native/raster/mixed
parity tests and Phase 2A tile/seam resume tests remain part of the full suite.

## Tests and measurements

Final command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
```

**483 tests passed: all 421 existing and 62 new, in 76.234 seconds, exit 0.**
Whole-process wall time: 77.74 seconds; peak RSS: 389,356 KiB. No failures or skips.
The initial focused continuation test exposed an overly narrow numeric-line guard;
the rule was corrected and unrelated-complement negatives added. An OCR parity
fixture initially used a mock factory without accepting its positional argument;
correcting that test double restored the intended source observations. No failed
test was bypassed or OCR/evidence threshold changed. CLI help, AST parsing and
`git diff --check` also passed. Existing tests were not edited.

Synthetic tests cover multiline/numbered/bulleted notes and headings, negation and
exceptions, single/multiple/merged headers, explicit/missing/wrong-column units,
header footnote scope, compound/range quantities and unresolved qualifier scope,
exact unconverted quantities, row/table/cell/numbered footnotes, duplicate markers,
unreferenced/incomplete notes, multiple/duplicate/overlapping values, unrelated
schedules, shuffled token order, cross-region splits, model mismatch, all four page
rotations, blank/zero observations, missing/corrupt inputs and routing artifacts,
changed source/layout/config/rules/model binding, interrupted pages, deterministic
resume, rehashed output/checkpoint forgeries, native boundary loss/clipping, source
and symlink guards, explicit CLI opt-in and legacy output parity.

The controlled evaluation uses six positive observation fixtures and ten deliberately
unsupported cases from these tests, plus a native artificial PDF. Expected endpoints
and scopes were checked, including depth-versus-width header/unit citations; counts
alone were not used to classify associations as correct.

| Selected synthetic measurement | Result |
|---|---:|
| Correct wrapped note blocks | 2 (one OCR-observation case, one native PDF case) |
| Correct header/value relationships | 10 |
| Correct quantity/unit relationships | 11 |
| Correct row identifier relationships (selected two schedules) | 4 |
| Correct scoped footnote relationships | 3 (ROW, CELL, TABLE) |
| Correct condition applicability links | 5 |
| False supported associations in ten targeted negative scopes | 0 |
| Unresolved/competing relationships in the selected observation cases | 13 |
| REVIEW relationships | 4 |
| Records with required source/reader/polygon citations | 637 / 637 |
| New evidence candidates / confirmed records | 0 / 0 |

These are synthetic relationship mechanics, not engineering accuracy or exhaustive
precision/recall. Table inputs contain deliberately supplied token cell assignments;
no actual OCR/layout model inferred those assignments during evaluation. Native
line recovery uses a real parser on an artificial PDF. No cloud requests or real
model inference were performed.

Final-code measurements on synthetic inputs, five runs per timed mode where noted:

| Operation | Wall seconds | Resource observation |
|---|---:|---|
| Pure assembly of single-header, multilevel-header and wrapped-note cases (median of five batches, tracemalloc enabled) | 0.180648 | Maximum traced Python allocations: 520,256 bytes |
| Offline native-PDF context export (median of five fresh outputs) | 0.075541 | Includes validation, parser, checkpoint binding and fsync |
| Native context revalidation (one run) | 0.033198 | Reconstructs authoritative objects/relationships |
| Complete native context resume (one run) | 0.080534 | Zero inference; identical three artifact files to uninterrupted export |

The isolated measurement process took 2.05 seconds with 70,448 KiB peak RSS.
This includes imports/fixture creation and is not incremental context memory.
Tracemalloc measures Python allocations only, not native-library/model memory.
These timings were measured after the final full suite finished; they are not
large-sheet throughput, production memory bounds or evidence of a speed improvement.
The earlier 16-case relationship evaluation is separate from this final resource
measurement. Real-model inference and cloud requests were both zero.

The existing exposed Oaks crop run and frozen v2 benchmark directories were
available. The unchanged diagnostic replay guard rejected them with
`Diagnostic source/artifact hash mismatch: checkpoints.py`: historical policy binds
earlier OCR code. No historical result/reference was overwritten, no integrity
check bypassed and no fresh expensive inference was initiated to manufacture a
measurement. Consequently real-document context/engineering accuracy and production
model performance are **unmeasured**. No reserved holdout files were opened.

## Limitations and next review

- Conservative lexical/layout support covers simple assigned schedules and explicit
  prose/reference patterns. It does not infer irregular/unruled table grids, arbitrary
  merged data cells, leaders, graphics, missing units or component semantics.
- Native schedules without authoritative token cell assignments remain source text;
  Phase 2B geometry-only probes are validated/retained diagnostically, but cannot
  establish native header/value membership by themselves. Legacy unbound table
  sidecars are deliberately not consumed as trustworthy topology.
- Unsupported cross-region/cross-block and cross-page continuations remain
  unresolved. A complete sentence is not merged with a subsequent exception merely
  because it is nearby. Section membership requires original block support.
- Conditions are literal source text with explicit supported scope, not a selection
  of governing engineering criteria. Unit aliases are limited; compound units,
  fractions/ranges and engineering calculations are not normalized speculatively.
- Secondary/native-fallback readings are not automatically substituted; provenance
  accounting discloses unrepresented observations. Complete context processing does
  not establish drawing or engineering-evidence completeness.
- Validation requires the original source and complete canonical extraction bundle;
  standalone historical crop outputs are not silently adapted into complete runs.
  Source-code/runtime binding is intentionally strict and not a cryptographic
  signature against coordinated replacement of all authoritative inputs.
- Page results are assembled in memory and rechecked on resume. Limits constrain
  inputs; no full-document streaming, OS memory containment, concurrent-writer
  coordination or durable power-loss hardware test is claimed.
- No newly assembled context is sent to evidence candidate generation; any such
  integration requires separate approved policy and false-association evaluation.

Recommend reviewing/merging Phase 2C first. For separately authorized Phase 3,
design a disabled-by-default provider interface consuming these cited observations
and explicit unknowns, with mock-only schema/anchor/authorization/budget tests.
Any visual output should remain an unverified proposal; no source-reading gate,
confirmed acceptance rule or private-document/cloud authorization may be inferred
from this phase. Real local context evaluation needs a compatible, authorized
completed structural run before accuracy or speed improvements can be claimed.

Git handoff: commit only the ten listed files on the Phase 2C branch. Main remains
at the merged Phase 2B baseline. Push, owner PR review and merge remain pending;
implementation validation alone does not complete the PR workflow. Stop here:
Phase 3 is neither authorized nor implemented.
