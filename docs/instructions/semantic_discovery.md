# Offline structural semantic discovery (v2)

This opt-in path discovers candidates, not confirmed engineering evidence. Existing
deterministic v1 rules and exports remain unchanged. It needs no new dependency,
OCR model, Gemini key or cloud call. Visual inputs are previously saved proposals;
this command cannot request inference.

## Structural-only integration

```bash
projenv/bin/python -m src.pipeline.run_structural \
  --structural /path/to/authorized.pdf --project-id my_project \
  --output outputs/my_project --semantic-discovery
```

Legacy defaults remain off. Context assembly and region routing remain independent
options. Discovery reconstructs context from validated observations without an
exported context directory. An opted-in semantic failure stops with canonical
outputs preserved; a missing semantic summary is incomplete work.

Export and validate an existing structural run offline:

```bash
projenv/bin/python -m src.structural.run_discovery \
  --run outputs/my_project --workspace . --output outputs/my_project_semantic
projenv/bin/python -m src.structural.run_discovery \
  --validate outputs/my_project_semantic --workspace .
```

Optional `--visual-output outputs/my_project_visual` consumes a validated export
from that exact source/run. Optional `--convert-v1` produces parallel legacy copies
after original grounding revalidation. Missing subject/scope/conditions stay null;
original values, units and statuses are preserved, not reinterpreted. No newly
discovered candidate becomes FOUND. Original v1 files remain untouched.

## Bounded source-bound samples

Register a locally approved PDF crop with the existing [sample workflow](visual_samples.md),
then discover from fully included original native blocks:

```bash
projenv/bin/python -m src.structural.run_discovery \
  --sample outputs/my_registered_sample/sample.json --workspace . \
  --output outputs/my_sample_semantic
```

Add `--visual-output outputs/my_existing_sample_visual` to consume saved proposals
from this exact registered crop. It does not grant cloud consent or invoke a provider.
An arbitrary PNG or transcription cannot be an authoritative input. The source PDF,
geometry and crop hash are independently revalidated. Intersecting but partially
clipped native blocks are explicitly omitted, not turned into complete requirements.
Raster-only samples without saved observations yield zero candidates and disclose
missing coverage. Existing registration/ingestion protection of reserved sources applies.

## Outputs and trust

| File | Meaning |
|---|---|
| `semantic_candidates_v2.jsonl` | Source text/spans, open labels, exact numbers, observed units, qualifiers/conditions, associations and unresolved reasons |
| `semantic_relationships_v2.jsonl` | Explicit document-local reference/topology links; missing/competing targets remain visible |
| `semantic_v1_conversions.jsonl` | Optional v2 copies retaining original v1 records/statuses; empty unless requested |
| `semantic_diagnostics.json` | Per-page source/observation counts and processing states, review/link counts, unsupported conversions |
| `semantic_summary.json` | Source/input/config/code/output bindings; written last |
| `checkpoints/` | Existing atomic page/progress envelopes, never confirmed evidence |

Candidates retain REVIEW_REQUIRED, ABSTAIN or AMBIGUOUS. SUPPORTED describes a
limited source relationship, not confirmed evidence. Visual JSON/coordinate
validity does not establish text accuracy. `comparison_ready` and
`engineering_verified` remain false. FOUND appears only in explicitly converted,
independently reverified legacy records. Nothing writes confirmed evidence.

Unknown labels remain SOURCE_LABEL / SOURCE_HEADER_CHAIN; absent labels are UNKNOWN.
Canonical predicates are not invented. Parsing removes grouping commas and uses
Decimal strings. Ranges, tolerances, dimension pairs and exact rational
numerator/denominator remain distinct; no scaling or speculative calculations occur.
Compound feet/inches and ambiguous forms stay unresolved. Qualifiers retain wording
and spans. A parsed phrase does not establish design applicability.

Component links need explicit source-scoped mentions, quantified scope or existing
SUPPORTED schedule rows. Proximity and model confidence cannot support applicability.
Detail links require explicit detail/sheet labels and observed target definitions;
duplicate targets remain competing. Header/unit inheritance uses existing supported
topology. Conditions without defensible scope stay unresolved.

## Resume, integrity and limits

```bash
projenv/bin/python -m src.structural.run_discovery \
  --run outputs/my_project --workspace . --output outputs/my_semantic_resumed \
  --resume-from outputs/my_semantic_interrupted
```

Use fresh, non-overlapping outputs. Resume checks source/config/rules/runtime and
reconstructs semantics even for cached pages; this repeats cheap local discovery,
not inference. Rehashing fabricated records cannot authorize them. Missing/corrupt
or incompatible artifacts fail closed. Do not overwrite prior exports.

Limits: 10,000 observations, 16,384 characters per observation, 20,000 candidates
and relationships (`DiscoveryConfig` can tighten them). Exhaustion records
interrupted work and produces no complete summary. Counts describe available
observations, not engineering completeness or production readiness. Existing routed
checkpoints bind structural code and reject changed bindings; inference integrity
is never weakened to permit reuse.
