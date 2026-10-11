# Bounded structural PDF samples (Phase 3B)

This optional path does not run full-document OCR or write confirmed evidence.
All visual interpretations require human review. DISABLED is the default; MOCK
needs no credentials or optional SDK. LIVE requires separately approved cloud
consent, exact document/selection/crop hashes, approved model, free-tier data-use
acceptance and operator confirmation. A key or local-processing approval is insufficient.

## Local registration and inspection

Coordinates use original displayed page points, `ROTATED_PAGE_POINTS`, for all
four page rotations. Select readable context around the desired text, not a full
sheet. Padding defaults to 18 points, clipped to the page. Bounded 300-DPI crops
must fit one million pixels and two million PNG bytes by default.

```bash
projenv/bin/python -m src.structural.visual.run_sample register \
  --pdf /path/to/locally-approved.pdf --project-id demo --page 1 \
  --bbox 10 10 90 46 --padding 6 --task NOTE --reason 'Selected note' \
  --local-source-approved --output outputs/demo/registered

projenv/bin/python -m src.structural.visual.run_sample view \
  --sample outputs/demo/registered/sample.json
projenv/bin/python -m src.structural.visual.run_sample prepare \
  --sample outputs/demo/registered/sample.json
projenv/bin/python -m src.structural.visual.run_sample run \
  --sample outputs/demo/registered/sample.json --output outputs/demo/mock --mode MOCK
projenv/bin/python -m src.structural.visual.run_sample inspect \
  --sample outputs/demo/registered/sample.json --output outputs/demo/mock
projenv/bin/python -m src.structural.visual.run_sample validate \
  --sample outputs/demo/registered/sample.json --output outputs/demo/mock
projenv/bin/python -m src.structural.visual.run_sample report \
  --sample outputs/demo/registered/sample.json --output outputs/demo/mock
```

Tasks: OCR_DISAGREEMENT, NOTE, TABLE, ANNOTATION. The default mock returns empty
observations (UNSUPPORTED), not simulated recognition. Synthetic fixtures through
the Python MockProvider API demonstrate populated outputs. An optional `--reference`
is kept separately and never transmitted; report correctness remains NOT VERIFIED.
`report` adds sample_results.md only if absent, preserving existing reports.

Registration requires explicit local source approval. Reserved test_data paths
are rejected before opening. Hash-listed holdouts are rejected unless the operator
explicitly selects `--allow-exposed-regression` and the document is independently
listed as a source-checked exposed structural regression source. That flag is
local only. No holdout or real engineering source was opened during Phase 3B.

The sample contains the original PDF identity/hash/page geometry, exact crop/render
bindings and source selection reason. Validation independently renders the same
PDF clip and checks the pixels; an arbitrary PNG or rehashed replacement fails.
Keep the PDF, bundle and outputs available and under ignored directories.
All commands independently check the operator --workspace (default current directory)
against the registered workspace. Supply that option when running from elsewhere;
a sample cannot redirect credential loading or pilot accounting.

## Owner-gated live operation

The optional SDK is declared in requirements-vision.txt; it has not been installed
by this implementation. Only after approving installation:

```bash
projenv/bin/python -m pip install -r requirements-vision.txt
projenv/bin/python -m src.structural.visual.run_sample key-status --workspace .
```

Key status prints only GEMINI_API_KEY detected: YES/NO. The process environment
takes precedence over the owner's existing workspace .env. The narrow loader reads
only that variable, supports quoted values/comments, does not expand or execute
values, and preserves the file. No dotenv dependency or credential search is needed.
.env is already ignored. Disabled and mock execution do not load credentials.

Before any real request, prepare and review the exact crop identity, selection ID,
hash, source/page/bounds and intended model. Confirm model access and free-tier
account settings separately. Google currently restricts gemini-2.5-flash to prior
users; no automatic model substitution is implemented.

Create a non-approved consent template:

```bash
projenv/bin/python -m src.structural.visual.run_sample authorization-template \
  --sample outputs/demo/registered/sample.json --model gemini-2.5-flash \
  --pilot-id owner-selected-unique-pilot > outputs/demo/cloud-consent-draft.json
```

The owner must review the source-specific record and explicitly approve
owner_approved and free_tier_data_use_accepted. Do not edit these on the owner's
behalf without consent. The draft defaults to false. Keep consent local and ignored.
For up to three approved crops from one document, approved_crops maps each exact
selection ID to its exact PNG SHA-256; keep the same pilot_id/model/limits throughout.

Only after separate cloud approval:

```bash
projenv/bin/python -m src.structural.visual.run_sample run \
  --sample outputs/demo/registered/sample.json --output outputs/demo/live \
  --mode LIVE --model gemini-2.5-flash \
  --authorization outputs/demo/cloud-consent-approved.json --confirm-live
```

The flag alone cannot authorize a crop. LIVE sends one PNG and task-specific
instructions, no PDF, human reference or full prompt logs. Source observations are
excluded by default; transmitting bounded token ID/text pairs additionally requires
transmit_source_observations=true. Source identity is always attached locally.
The sample CLI deliberately supplies no OCR tokens; optional full-run investigations
use the Python exporter and retain its mandatory-reader gate.

`--limits /path/to/limits.json` supports stricter request/image/output limits and
configurable deadlines. Requested limits must fit consent. Initial LIVE remains
capped at three requests per pilot/document, one concurrent request, one image
per request and zero retries. SDK retries are disabled as well. No tools, uploads,
automatic continuation, paid fallback, billing changes or model switches exist.

Durable pilot admissions live under the registered workspace's
outputs/visual_pilots/. A nonblocking single-writer lock prevents parallel execution;
atomic source/code/model/SDK/consent-bound checkpoints retain admissions across
fresh destinations. Do not remove or modify pilot accounting to reset budgets.
Authentication or quota exhaustion latches unavailable across that pilot.

## Resume and interpretation boundaries

```bash
projenv/bin/python -m src.structural.visual.run_sample run \
  --sample outputs/demo/registered/sample.json --output outputs/demo/resumed \
  --mode MOCK --resume-from outputs/demo/mock
```

LIVE resume additionally needs the same cloud approval and --confirm-live. Reuse
requires unchanged source/crop/sample/configuration/model/SDK/prompts/schema/code.
An interrupted in-flight admission is consumed, even if no result survives. With
one attempt per region and zero retries, repeating that uncertain call requires a
new explicitly approved pilot; it is never silently repeated. Completed compatible
responses are reconstructed and reused without new inference.

Independent outputs: visual_requests.jsonl, visual_proposals.jsonl,
visual_diagnostics.json, visual_summary.json, checkpoints/ and local crop_cache/.
The summary's cloud_requests is a **pilot-wide admitted upper bound**, not an exact
HTTP count: rendering may fail before transmission. Successful responses carry
provider-reported usage and elapsed time; monetary cost is null. Text-byte admission
is a conservative text proxy, not exact image tokenization or a billing guarantee.

Standalone samples explicitly mark mandatory OCR verification unclaimed. Their
independent resources do not consume an OCR RunBudget. In full-run investigations,
missing mandatory independent readers still defer optional work. Neither path
promotes visual findings or model agreement into evidence. Correct coordinates and
valid JSON establish structural provenance, not transcription/engineering truth.

Workflow: PDF → bounded crop → source/consent validation → explicit provider mode
→ local response validation → separate proposals → human review. See
[Phase 3B report](../refactor/PHASE_3B_REPORT.md).
