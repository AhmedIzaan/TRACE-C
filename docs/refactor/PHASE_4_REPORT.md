# Phase 4 — Open-world semantic discovery and within-document links

## Pre-implementation audit

Date: 2026-10-13. Branch: `refactor/phase-4-semantic-discovery`.
Base: `ffc8fb4fa72ec0d8161877443a6f6c58a932604c`, PR #9 merge;
Phase 3B commit `b6b4d1c` is an ancestor of fetched `origin/main`.
Main was fast-forwarded, then the feature branch created; no direct main commit.
The owner's untracked Phase 2C validation report is preserved unchanged.

Read the complete migration plan, README architecture/operating policies,
structural-only instructions and reviewed Phase 1–3 implementation reports,
including stabilization and the real-sample follow-up. No AGENTS.md applies.
Baseline: **658 tests passed in 204.678 seconds**, Python 3.12.3;
wrapper wall time 206.68 seconds, peak RSS 413,768 KiB. No live inference.

Integration decisions recorded before application changes:

| Existing contract | Phase 4 use / compatibility |
|---|---|
| `evidence.extract_evidence.load_run` / diagnostics `prepare_run` | Authoritative structural source/token/evidence integrity through existing context preparation |
| `run_context.prepare_context`, `_page`, `context_assembly` | Reuse validated observations and deterministic note/table relationships; no dependency on an exported context directory |
| `visual.samples.inspect_result` / `load_sample` | Independently revalidate existing source-bound crop proposals offline, with no inference |
| `evidence.schema` / `grounding.verify_claim` | Preserve v1; independently reverify any explicit legacy conversion |
| `ocr.checkpoints.Checkpoints` | Reuse atomic envelopes, code/config/source bindings and reconstruct persisted semantics on resume |
| `pipeline.run_structural` | Add one default-off semantic sidecar hook after canonical extraction |
| OCR/routing/context/visual readers, confidence/verification, paired comparison | Preserve; new discovery has no confirmed-evidence writer or cloud transport |

Planned new boundaries: typed v2 contracts; immutable observation adapters;
deterministic open-label numerical/specification discovery; explicit/reference and
context-topology links; offline export/revalidation CLI. Unknown predicates retain
source wording, missing values/units/scope remain unresolved, and numerical parsing
uses Decimal without speculative conversions. Implementation results follow below.

## Implementation and completion status

Implemented and validated locally on 2026-10-13. Owner review and PR merge remain
pending. Phase 5 has not begun. Implementation commit: **11bc075423e6c18a8011005ac6dce0f89f0685e3**;
the report is committed separately so this identifier can refer to the reviewed code.
No automatic push, merge, dependency installation or live provider request occurred.

The implementation is deliberately narrower than general natural-language engineering
interpretation. It discovers numerical and specification candidates using open source
labels, retains unknown meanings, and links explicit references or already supported
context topology. It does not invent canonical concepts, engineering applicability,
missing units, values or component identifiers. Existing closed deterministic rules
continue to run unchanged. New candidates are not evidence confirmations.

### Exact files

Created:

- `src/structural/semantic_schema.py`: typed v2 envelopes, source/geometry validation,
  bounded configuration, stable identifiers and strict record validation.
- `src/structural/semantic_observations.py`: immutable native/OCR/context/secondary-reader
  and saved visual-proposal adapters, preserving original citations and reader state.
- `src/structural/discovery.py`: deterministic open-label quantities, specifications,
  qualifiers, conditions and conservative component-reference parsing.
- `src/structural/relations.py`: explicit document-local references, inherited supported
  context links, unresolved/competing associations and conflicting requirements.
- `src/structural/run_discovery.py`: offline entry points, exports, authoritative replay,
  checkpoint/resume, diagnostics and explicit v1 conversion.
- `tests/structural/test_semantic_discovery.py`: 70 new regression tests.
- `docs/instructions/semantic_discovery.md`: commands and trust/compatibility guide.
- `docs/refactor/PHASE_4_REPORT.md`: this report.

Modified:

- `src/pipeline/run_structural.py`: default-false argument and `--semantic-discovery`
  opt-in; emits independent sidecars after existing extraction/context.
- `README.md`: Phase 4 status and guide; corrects historical live-pilot status.
- `docs/instructions/structural_only_extraction.md`: additive opt-in instructions.
- `docs/instructions/ocr_development_plan.md`: current downstream scope above historical
  milestone descriptions.

No changes to OCR backends/rendering/thresholds, routing, context assembly, Gemini
transport, verification, geotechnical extraction, paired comparison, frozen references,
reserved test data or existing application tests. The pre-existing untracked
`docs/refactor/PHASE_2C_REAL_WORLD_VALIDATION.md` stays unchanged and outside these commits.

## Architecture and discovery algorithms

```text
validated structural run OR registered PDF crop
    -> immutable native/OCR/context observations
    + independently validated saved visual proposals (optional; no inference)
    -> source-label/numerical/specification candidates
    -> explicit component/reference and supported topology relationships
    -> strict v2 validation + source-bound replay/checkpoints
    -> separate semantic JSONL, diagnostics and summary

existing deterministic extraction -> existing v1 evidence/verification (unchanged)
```

The run adapter reuses context preparation and page observation construction. Routing
and previously exported context files are not required. It includes independent reader
hypotheses without treating them as primary observations. The sample adapter revalidates
the original PDF and registered crop, and uses only fully enclosed original native
blocks. Partially intersecting blocks are omitted with explicit token IDs; their text
cannot safely establish a complete requirement. Raster samples need available saved
observations; a crop image alone does not manufacture evidence.

Discovery parses source syntax rather than extending a closed concept vocabulary.
Unknown labels remain `SOURCE_LABEL`, `SOURCE_HEADER_CHAIN` or `UNKNOWN`, with the
canonical predicate null. Numerical forms include scalar, range, exact rational,
tolerance and two-dimensional values. Decimal strings preserve exact arithmetic;
grouping commas and scientific notation normalize deterministically without changing
units or performing engineering calculations. Decimal exponents and digit counts are
bounded before expansion. A finite spelling map distinguishes pressure, force, length
and percentage units; unknown or absent units are never supplied from convention.
Compound feet/inches remain explicitly unresolved rather than becoming a false scalar.

Raw source strings, punctuation and spans remain separate from normalized values.
Minimum, maximum, nominal and other qualifiers retain source spans; negations and
exceptions are not discarded. Continuation across source lines requires explicit
unfinished syntax; unrelated lines do not donate parameter labels. Sheet/detail
identifiers and malformed numeric fragments do not become engineering quantities.

Component applicability requires an explicit scoped component mention, literal
quantified scope such as “All footings”, or an existing supported schedule-row
relationship. “Near footing F9” does not establish applicability. Multiple possible
components remain competing. Existing supported header/row/condition/footnote links
are carried with their original context IDs and scope. No new table topology is guessed.

Detail and sheet links require explicit labels and actually observed targets in the
same source document. Missing targets are unresolved; duplicate targets are competing.
A supported callout-to-detail lexical link does not establish that a numerical
requirement applies to that detail. Conflicting source requirements are retained with
competing relationships, without choosing a governing value. Vector leaders and
unlabelled drawings are not semantically interpreted.

## Version 2 schema and trust

Each candidate has `schema_version: 2`, artifact type
`TRACE_C_STRUCTURAL_SEMANTIC_V2`, a deterministic ID, `subject`, `predicate`,
`raw_value`, `normalized_value`, `unit`, `qualifier`, `conditions`,
`component_reference`, `source`, `provenance`, `association_status`,
`evidence_status`, `unresolved_reasons`, original text/spans and citations.
Relationships have typed `kind`, `from_id`, `target_ids`, supporting `signal`,
observation IDs and citations. All relationship endpoints must exist in authoritative
inputs or the same candidate bundle. Schema fields and source identities are validated.

New evidence statuses are `REVIEW_REQUIRED`, `ABSTAIN` or `AMBIGUOUS`;
association states are `SUPPORTED`, `REVIEW`, `UNRESOLVED` or `COMPETING`.
`SUPPORTED` describes the limited source relationship, not confirmed engineering
truth. `engineering_verified` and `comparison_ready` are false. Visual proposals
always remain `REVIEW_REQUIRED`, even when coordinates and JSON are valid.

Source data retains document ID/SHA-256, page, rotated-page dimensions/rotation,
`ROTATED_PAGE_POINTS` geometry, original token/context references, reader/model
provenance and available configuration. Saved visual proposals additionally retain
crop identity/hash, local pixels and transformed page geometry. Inspect the cited
PDF page/region directly or the registered crop; no opaque semantic ID substitutes
for a source citation.

Parallel artifacts:

| Artifact | Purpose |
|---|---|
| `semantic_candidates_v2.jsonl` | Source-grounded discovery proposals |
| `semantic_relationships_v2.jsonl` | Explicit links and unresolved/competing alternatives |
| `semantic_v1_conversions.jsonl` | Empty by default; explicit, independently revalidated v1 copies |
| `semantic_diagnostics.json` | Processing limitations, counts and unresolved conversions |
| `semantic_summary.json` | Input/source/code/config/runtime and output integrity bindings |
| `checkpoints/` | Existing atomic checkpoint/progress envelopes |

`--convert-v1` is an explicit parallel conversion, not a canonical export replacement.
It preserves the complete original record and original status/value/unit, leaves
unsupported subject/scope/condition fields null, and independently reverifies original
FOUND grounding. Missing source tokens are reported as unsupported conversions.
No new candidate becomes FOUND, and no confirmed-evidence file is written.

Validation reconstructs the semantics from authoritative inputs; simply changing an
output and recalculating its hash cannot authorize it. Source, crop, observations,
configuration, code and runtime bindings must match. These hashes establish integrity,
not a digital signature or independent proof of text accuracy.

Resume uses the existing atomic checkpoint infrastructure. Compatible cached pages
are reconstructed and compared; this repeats cheap deterministic discovery, not model
inference. Corrupt/missing/incompatible journals and fabricated records fail closed.
Interrupted work remains explicit and lacks a complete summary. Historical routed OCR
checkpoints already bind all structural module files: adding these modules therefore
invalidates incompatible routed bindings by design. Legacy unrouted OCR code is unchanged;
checkpoint integrity is not weakened to improve reuse.

## Demonstrations and source inspection

Fresh local outputs: `outputs/evaluations/phase4_20261013_03/` (ignored).
`demo_results.json` contains complete candidate/citation records, diagnostic counts and
measurements. Earlier `_01`/`_02` rehearsals remain preserved; their code bindings are
historical and are not the final measured outputs. All demonstrations are offline.

### Synthetic source, page 1, rotation 0

Source SHA-256:
`865b5b262a6a6d372b82768cffd1e4ae9162e76edd85587acd16f01c26e46535`.
The native PDF has 12 source blocks and 13 context observations. It produces nine
REVIEW_REQUIRED candidates, three supported component associations and six unresolved
ones; 15 relationships comprise eight supported and seven unresolved links.
Coordinates below are bounding extents in `ROTATED_PAGE_POINTS`.

| Exact input / candidate | Typed fields and result | Original token / page-region extent |
|---|---|---|
| Footing F1: Adhesion restraint minimum 12 kPa. | Novel source label; scalar `12`, `kPa`, MINIMUM; explicit F1 association supported, evidence still review | `ocr-cfcbb8df8dd1a5c798ad`; `[30,57.25,243.97,70.99]` |
| Beam B2: dimensions 12 x 24 in. | DIMENSIONS `12`,`24`, `in`; explicit B2, review | `ocr-491911912372a1450336`; `[30,85.25,176.18,98.99]` |
| #4 @ 18\" O.C. | Scalar `18`, `in`; source label retained, component unresolved; bar identifier preserved as raw text | `ocr-c4e45180fc607dd156c1`; `[30,113.25,94.84,126.99]` |
| Maximum drift allowance: 1/3 in; except at joints. | Exact rational `1`,`3`, MAXIMUM; exception retained, scope unresolved | `ocr-3f886512b33eb3b83498`; `[30,141.25,245.08,154.99]` |
| Material specification: galvanized steel. | Specification text, no invented numeric normalization/unit/component | `ocr-931dbcc22bf1297c8103`; `[30,169.25,203.40,182.99]` |
| Clearance 12 in near footing F9. | `12 in`; F9 applicability rejected as unsupported proximity | `ocr-90c351745169d4634b99`; `[30,197.25,172.85,210.99]` |
| Novel pressure: 3,000 psf. | Exact normalized `3000`, distinct `psf`; component unresolved | `ocr-f76e882cf5d50f5f5ba5`; `[30,225.25,146.72,238.99]` |
| Depth 12 in, see Detail 2 / S-101. | `12 in`; observed detail/sheet targets linked, parameter applicability unresolved | `ocr-081d24f17056f1483c3a`; `[30,253.25,177.30,266.99]` |
| All footings shall have minimum depth 12 in. | Literal quantified scope, MINIMUM; no fabricated footing identifier | `ocr-ec265b1c69743d018875`; `[30,337.25,225.08,350.99]` |

Separate synthetic table tests cover correct/multilevel headers, explicit/missing units,
row-scoped footnotes and adjacent schedules. Negative fixtures cover wrong columns,
missing topology, competing references, false nearby components and conflicting values.
These are controlled tests, not measurements of real-table extraction accuracy.

### Approved Oaks native development crop

Original PDF: locally authorized Oaks structural development drawing set, 44 pages;
SHA-256 `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af`.
No original PDF modification or upload occurred. Page 4, rotation 0, effective crop
`[1102,987,1556,1042]`; locally inspectable preview and manifest under
`oaks_native_registered/`. Original retained token:
`ocr-868b5a4304501fbb31f0`, extent
`[1106.719970703125,991.7844848632812,1551.693603515625,1037.1322021484375]`.
The intersecting incomplete token `ocr-095ad8f4c71dbeeae92f` is explicitly omitted.

Short source excerpts include `4' REINFORCED PRE-CAST WHEEL STOP` and
`EXISTING GRATE 5' x 7'-7\"`. Independent local crop inspection confirmed these visible
strings. Four candidates retain raw quantities; all remain REVIEW_REQUIRED and
component-unresolved. `4'` normalizes to exact `4`, unit `ft`, with unknown predicate.
The mixed feet/inches fragments are marked `COMPOUND_QUANTITY_UNRESOLVED`, without
normalization or engineering conversion. The separator fragment `-7\"` is not accepted
as a negative engineering value. The observed `L-2.53` sheet reference does not produce
a false numerical quantity. Twelve unresolved relationships expose missing scope and
reference targets; the bounded crop cannot establish document-wide applicability.

### Previously approved Oaks visual proposal, consumed offline

Same PDF identity. Page 23, rotation 270, crop `[340,358,386,392]`, PNG 193 × 143;
image SHA-256 `4dda041c75e0d05917f1680605702ede5a1b867285214906aa2bf33b71ba71fa`;
crop `visual-crop-9a34d1370924cdac2ad22e14`.
Existing Phase 3B proposal `visual-proposal-f0de9ba42f8f49cc47a1851f` reads `4.5%`;
the Phase 4 candidate is `semantic-45aff3126d87d3b910fa1d27`, normalized `4.5`, `%`,
unknown predicate and component, `UNVERIFIED_VISUAL_READING`, REVIEW_REQUIRED.
No OCR token ID is fabricated for this visual-only observation.

Its retained page polygon is
`[[354.75504,371.15616],[373.69992,371.15616],
[373.69992,379.94208],[354.75504,379.94208]]`.
The previous independent review found the proposed box clips the lower percent sign.
This known spatial defect is retained, not repaired or hidden by semantic parsing.
The earlier Paddle `5%` token `ocr-024d792a5f342d314222` had ABSTAIN with unfinished
secondary verification; it is not evidence of completed independent-reader disagreement.
This exercise demonstrates offline adapter/provenance behavior, not a new Gemini
measurement, newly verified engineering value or general extraction accuracy.

## Automated verification and compatibility

All tests used existing installed dependencies. Ordinary tests make no live provider
requests; synthetic integration tests block provider/network paths where applicable.
Baseline command and final command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest \
  tests.structural.test_semantic_discovery -q
```

| Check | Result |
|---|---|
| Original complete baseline | 658 passed; 204.678 s; wrapper 206.68 s; peak RSS 413,768 KiB |
| New focused regression tests | 70 passed; 14.215 s |
| Final complete suite | **728 passed; 207.958 s; wrapper 209.47 s; peak RSS 414,832 KiB** |
| Same-path controlled baseline versus opt-in run | All **18 pre-existing files byte-identical**, same v1 returned payload; seven independent semantic files added |
| Historical preservation | 1,097 recorded source/config/report/pilot/output files unchanged by SHA-256, including `.env`, plan and owner report |
| Cloud/model inference during Phase 4 | Zero |
| Newly confirmed engineering evidence | Zero |

The byte comparison loads the pipeline implementation from `origin/main` and compares
both executions on the same disposable synthetic PDF/output path. It includes all
pre-existing canonical and diagnostic files, not just selected evidence fields.
Native integration tests also compare canonical exports with discovery off/on.
All existing model/checkpoint/routing/visual/evidence regressions passed; no real OCR
inference or full Oaks run was repeated, so model-level performance claims are excluded.

The 70 new tests cover open labels and materials, exact grouped/scientific numbers,
unit distinctions, ranges/rationals/tolerances/dimensions, qualifiers/exceptions,
explicit/scoped/proximity-negative/competing component links, schedule/header/footnote
inheritance, detail/sheet references, source/token/visual provenance, deduplication,
rotations, malformed schemas/numbers/geometry, hash/citation tampering, huge-exponent
limits, default-off compatibility, source-bound samples and partial-block omission.
Resume tests cover interruption, corrupt progress, incompatible configuration,
modified PDF, missing outputs, rehashed forged checkpoints and deterministic replay.
Conversion tests preserve legitimate v1 FOUND and reject forged legacy quantities.

Reproduce final local artifact validation without inference:

```bash
projenv/bin/python -m src.structural.run_discovery \
  --validate outputs/evaluations/phase4_20261013_03/oaks_saved_visual_semantic \
  --workspace .
```

## Resource observations

| Local operation | Wall time |
|---|---:|
| Synthetic native pipeline plus opt-in discovery | 0.8553 s |
| Registered Oaks native crop discovery/revalidation | 4.2510 s |
| Saved Oaks visual crop discovery/revalidation | 7.0298 s |
| Complete demo wrapper, including registration/rendering/revalidation | 29.40 s; peak RSS 81,724 KiB |

These operations overlap the regression suite and are descriptive measurements, not
controlled speed comparisons. Source/crop rerender and integrity checks contribute to
sample timings. No model inference, API requests or full-document OCR was required.
Counts describe available observations, not engineering-information completeness.

## Limitations and readiness

- This is deterministic source-syntax discovery, not unrestricted NLP. Complex
  requirements, unusual units and implicit meanings can remain undiscovered or unknown.
- No missing unit/header/reference is inferred. Complex dimensions and compound
  feet/inches remain unresolved; ratios are not evaluated as engineering calculations.
- Context topology is reused conservatively. Real table/header/unit recovery is not
  newly demonstrated here; missing or unsafe topology remains unresolved.
- Explicit references establish lexical links, not universal component applicability.
  Conditions and exceptions with uncertain scope remain reviewable/unresolved.
- Native sample selection requires fully contained blocks; boundary text may be omitted.
  Raster-only samples need saved observations. Vector/leader interpretation is not added.
- Valid provenance/JSON/coordinates do not establish text accuracy; the historical Oaks
  visual box defect persists. Source readers and independent verification remain necessary.
- No holdout accuracy, precision, recall, engineering completeness, production readiness
  or new live Gemini capability is claimed. The development examples are bounded and
  include previously inspected material.
- New routed checkpoint code bindings require compatible reruns rather than silent
  reuse of historical inference. Discovery resume replays deterministic parsing.

**CONDITIONAL GO for owner-authorized Phase 5 evaluation**, not unattended engineering
confirmation. Prioritize independently annotated approved documents with separate
scoring of candidate discovery, exact quantities/units, applicability, false associations
and abstentions. Include ambiguous schedules, missing units, vector callouts and clipped
visual text. Evaluate provenance and source click-through independently of parse rates.
Keep v1 authoritative and discovery opt-in until those results justify any separate
behavioral change. No Phase 5 work was performed.

## Pull request draft

Base: `main`; compare: `refactor/phase-4-semantic-discovery`.
Title: `feat(structural): add source-grounded semantic discovery and v2 exports`.

Description:

> Adds default-off offline semantic discovery with exact numerical parsing, open source
> labels, explicit document-local links and separate validated v2 JSONL artifacts.
> Reuses source observations/context and durable checkpoints; saved visual proposals
> remain review-only. Original v1 extraction and verification remain unchanged.
>
> Validation: 728 tests passed (70 new), all 18 pre-existing controlled output files
> byte-identical, and bounded synthetic/Oaks offline demonstrations with zero new cloud
> requests or confirmed evidence. Complex/unsupported scope, units and references remain
> unresolved; no heldout accuracy or production-readiness claim.
