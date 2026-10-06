# Reliability fixes

These fixes address the findings in
[the 6 October testing report](system_testing_findings_2026_10_06.md).
Each issue is handled separately with regression tests and a local commit. No
frontend, VLM, compliance decision, threshold tuning or dependency change is included.

## 1. ST-001 — Complete citation validation (6 October 2026)

Status: **fixed and regression-tested**. Accuracy/release gates remain unmet.

The literal validator now reconstructs citations from the authoritative Module 8
tokens, the ordered declared source-token IDs and the exact observation span.
It rejects altered or omitted citation fields, including source, engine/model
versions, line/region/tile IDs, table indices/spans, polygons, confidence and review
action. JSON type checks prevent booleans impersonating numerical metadata.
It also checks source context, document/page/role identity, duplicate/unknown token
IDs, citation order and location; identical text elsewhere cannot replace the cited
source. No source text or evidence values are changed by this fix.

Verification:

- Full controlled suite: 225 tests pass; Module 9: 31 tests.
- New regressions mutate every copied citation field (populated and absent/null
  metadata), remove fields, substitute another source identity or repeated-text
  span, duplicate citations, and forge metadata with recomputed output hashes.
- Existing San Gabriel evidence: 648 records, 81 FOUND / 567 ABSTAIN; passes.
- Existing bounded Oaks evidence: 677 records, 155 FOUND / 522 ABSTAIN; passes.
- The saved intentionally corrupted `adversarial_only_forged_metadata` fixture
  now fails with `Literal grounding failed` (exit 1), instead of passing.

The saved runs are integrity regressions, not fresh OCR inference or independent
accuracy measurements. Original PDFs, benchmark references and saved artifacts
remain untouched. Artificial regression fixtures stay in tests only.

## 2. ST-005 — Cached render budget enforcement (6 October 2026)

Status: **fixed and regression-tested**. Accuracy/release gates remain unmet.

The page-size/DPI pixel estimate is now checked against the current caller's limit
before cache lookup, blank-page rasterization or full rendering. A reused cache
record's actual pixel dimensions are checked as well. Fresh, cached and refresh
requests obey the same policy; an over-budget cached page cannot reach OCR model
initialization. Budget changes do not change the content key or delete cache files.
Once a sufficient limit is supplied, the original cached pixels remain reusable.

Verification:

- Full controlled suite: 228 tests pass.
- Renderer regressions cover 300/400 DPI, all four cardinal rotations, fresh/warm/
  refresh requests, just-below and equal/above limits, actual cached dimensions,
  rejection before cache lookup/rasterization, and byte-identical retained cache files.
- Integrated regression records one failed OCR page and retains the successful
  native page without initializing either OCR backend on the over-budget page.
- Real San Gabriel geotechnical page 2: both fresh and existing shared-cache requests
  reject `8,415,000 > 1` pixels. The normal limit reuses the original cache; the
  original PDF hash remains unchanged. No OCR inference or model download is needed.
- Real strict pair guard run at
  `outputs/system_testing/reliability_st005_san_gabriel/`: exits 1 as expected,
  records the cached page-2 budget failure, processes zero OCR pages, and preserves
  native observations, pipeline summaries and downstream evidence for inspection.
  This intentionally failing safety run is not a full-project OCR success.

The default resolution, default limit, pixels, model configuration and confidence
thresholds are unchanged. The OCR code change intentionally invalidates older
Module 10 development freezes; new evaluations require a new completed development
freeze. Historical evaluation outputs remain historical, not current-engine results.

## 3. ST-002 — Approximation and laboratory compaction context (6 October 2026)

Status: **fixed for explicit compaction passages and regression-tested**.
Accuracy/release gates remain unmet; this is not a general semantic reasoning layer.

Adjacent approximation and bound qualifiers are retained in the extracted qualifier
and cited span, including combined wording such as `minimum of approximately`.
The `maximum dry density` test basis is not mislabelled as a maximum limit. Supported
`not less than` wording is not mistaken for a negated construction statement.

Compaction within an explicitly laboratory/direct-shear/remolded/remoulded/specimen
source passage stays in review with `NON_DESIGN_LABORATORY_CONTEXT` and
`LABORATORY_OBSERVATION_NOT_DESIGN_REQUIREMENT` applicability. Normalized values/units
are null, comparison readiness is false, and raw readings, qualifier, quote and
source context are retained. Mixed lab/design passages conservatively abstain.
No context is borrowed across blocks/pages; absent context remains unresolved.
Field density testing alone does not imply a laboratory observation.

Verification:

- Full suite: 234 tests pass; Module 9: 37 tests.
- Regression cases cover approximation variants, combined/minimum/maximum/lower-bound
  qualifiers, laboratory context variants, mixed passages, field testing, attempted
  promotion of lab records to FOUND and attempted removal of approximation.
- Regeneration from unchanged Module 8 inputs confirms San Gabriel page 8 and Oaks
  pages 79, 80 and 108 now ABSTAIN with raw 90%, `approximately`, and exact citations.
- San Gabriel: 648 records, 80 FOUND / 568 ABSTAIN (one lab record moved to review).
- Oaks: 677 records, 152 FOUND / 525 ABSTAIN (three lab records moved to review).
  The page-17 minimum backfill compaction requirement remains FOUND; a regression
  prevents its unrelated lift-thickness limit being borrowed as a compaction negation.
- Both new evidence runs pass full integrity/literal validation. Generated outputs
  are under `outputs/system_testing/reliability_st002_{san_gabriel,oaks}/`.

Original PDFs, benchmark references and historical campaign outputs are unchanged.
Only downstream Module 9 extraction was rerun, not OCR inference. Previous evidence
that promoted laboratory values is historical and now fails the stricter literal
validator; re-extract to a fresh output using unchanged Module 8 observations.
No new ground-truth/independent accuracy claims or confidence threshold changes.
The baseline comparison inventory remains provisional candidate retrieval.

## 4. ST-003 — Explicit footing language and safe split text (6 October 2026)

Status: **reported explicit-text cases fixed and regression-tested**. General
paragraph stitching, drawing relations and full-document recall are not claimed.

The rules now recognize foundations/footings with `should`, `shall` or `must`,
including isolated-pad, continuous and spread foundation wording. A full compound
sentence explicitly connects embedment below adjacent grade to minimum width.
Footing sentence/list boundaries prevent a condition in a previous independent
sentence from suppressing the recommendation; a condition on the actual clause
still abstains.

`src/evidence/continuations.py` supports only that explicit compound width sentence
split across two adjacent native-text blocks. It requires the same original source,
page and geotechnical role, primary safe native readings, no table/region association,
aligned right edges, substantial column overlap and a 0–6-point vertical gap.
The sentence grammar must span the boundary. An intervening primary block prevents
the join. No source text is invented and no line IDs are assigned. Derived retrieval
IDs are deterministic; the validator recomputes them from authoritative tokens and
checks both character-span citations. Geometry excludes bad joins; it does not infer
a footing relation on its own. Other split forms remain unsupported and reviewable.

Verification:

- Full controlled suite: 241 tests pass; evidence suite: 44 tests.
- Seven new tests cover subject/modal variants, complete compound sentences,
  conditional clauses, deterministic two-token citations, cross-page/source/column/
  paragraph/table/uncertain-token rejection, intervening blocks and unlabelled width.
- Re-extraction from unchanged Module 8 observations: San Gabriel 649 records,
  85 FOUND / 564 ABSTAIN; Oaks 677 records, 154 FOUND / 523 ABSTAIN.
- San Gabriel page 20: isolated-pad embedment 12 inches and width 2 feet → 24 inches;
  the width retains both actual source token citations. Page 19 also recovers
  continuous-foundation embedment and width of 12 inches each. Two native continuation
  candidates are generated; the separate page-20 interior-footing embedment is retained.
- Oaks pages 15 and 54: explicit foundation embedment of 12 inches recovered without
  any native continuation candidates. Oaks is an exposed regression set, not tuning
  truth or a fresh blind test.
- Both downstream runs pass integrity/grounding validation; benchmark remains ready
  with 14 pages and 331 native annotations. Outputs are under
  `outputs/system_testing/reliability_st003_{san_gabriel,oaks}/`.

No OCR inference, confidence/model changes, source edits or fabricated QA references.
Applicability still requires engineering review; this fix does not make the different
foundation types interchangeable or validate complete document accuracy.

## 5. ST-004 — Preserve bearing applicability context (6 October 2026)

Status: **literal context preservation implemented and regression-tested**.
Governing applicability is explicitly unresolved, not automatically determined.

Bearing records now retain `applicability_context` with exact character-span/token/
polygon citations for section labels, safe same-page native header dates, foundation
type mentions in the bearing design clause, design clauses (including dimensions
and load wording) and immediately attached adjustment clauses. A new numbered
subsection stops capture. No neighboring paragraph/page's type or condition is
borrowed; header dates are observations, not governing revision selections.
Conflicting dates remain listed without choosing the newest.

All bearing records remain review-only: `status: UNRESOLVED` in their context,
`comparison_ready: false`, and explicit reasons for missing/truncated/unsafe context.
The base numeric evidence can still be FOUND. No increments/caps are applied and
no global bearing value is selected. The validator reconstructs the complete context
from authoritative tokens for both FOUND and unresolved bearing observations;
altered context cannot pass with recomputed artifact hashes.

Verification:

- Full suite: 250 tests pass; evidence suite: 53 tests. New cases cover section/date/
  foundation/dimension/adjustment capture, subsection boundaries, conflicting dates,
  unsafe/cross-page/cross-document/body-date exclusion, decimal-versus-section labels,
  tampered context/citations, conditional values and comparison-readiness rejection.
- Regeneration from unchanged Module 8 observations: San Gabriel 649 records,
  85 FOUND / 564 ABSTAIN; Oaks 677 records, 154 FOUND / 523 ABSTAIN.
- Oaks page 14: 4,000 psf with section 5.3.1.1, October 11, 2016 header date,
  continuous/perimeter and pad footing mentions, dimensions and two adjustment clauses.
- Oaks page 53: 3,000 psf with its separate section 5.3.1.1, September 11, 2019 header
  date, design dimensions and two adjustment clauses; section 5.3.1.2 passive-pressure
  text is excluded from bearing conditions.
- San Gabriel pages 19/20: March 31, 2022 header date and `a. Design Values:` retained.
  Foundation type and complete load conditions are not explicit in the split bearing
  source passages, so missing/truncated context stays unresolved.
- Both new outputs at `outputs/system_testing/reliability_st004_{san_gabriel,oaks}/`
  pass full integrity validation. These are regression checks, not accuracy metrics.

Original PDFs, benchmark references and historical evidence remain untouched. No
OCR inference, governing-version choice or compliance/VLM implementation. Historical
bearing evidence without the new context must be re-extracted from Module 8 into a
fresh destination to pass current validation.

## 6. ST-006 — Page and secondary-region restart support (6 October 2026)

Status: **implemented with scoped resume support**. The separate docTR runtime fix
and complete real-project inference/accuracy tests remain pending.

Each completed native/primary page and each integrated secondary-region attempt is
saved atomically under `ocr_stages/checkpoints/`. Failures and caught interruptions
are retained but retried. Successful region inference remains reusable when reading
agreement requests review; disagreement is not discarded or upgraded to acceptance.

`--ocr-resume-from PREVIOUS_OUTPUT` restarts into a fresh, non-overlapping destination
with matching original pair, benchmark, settings, OCR code, package versions and
cached model/configuration file hashes. Output materialization paths are excluded
from pair identity; original paths/hashes/roles remain bound. Checkpoint payload
hashes and reused raster hashes are verified. Models need not be initialized to
reuse successful page/region observations; engine provenance is retained. Changed
policies/models or corrupted checkpoints fail safely rather than silently reuse.

Verification: 255 controlled tests pass, including primary interruption, secondary
interruption, lazy complete resume, failure retry, changed settings/model rejection
and checkpoint corruption rejection. Both datasets have real impossible-budget
guard runs and fresh resumed guard runs under
`outputs/system_testing/reliability_st006_{san,oaks}_{guard,resumed}/`.
They intentionally return strict failure for the one over-budget page and reuse
completed other pages; these are safety/resume checks, not full OCR accuracy tests.

Limitations: unfinished page tiles and optional table enrichment are not separately
checkpointed; they can repeat inference. Standalone Module 7 CLI resume is not added.
SIGKILL cannot write a failure event, but earlier completed checkpoints remain
available. Power-loss/filesystem durability is not certified. Older runs made before
checkpoints existed cannot be resumed. A final
Module 8 summary is still required before Module 9 evidence extraction.
Changing OCR code for the subsequent docTR fix invalidates these earlier checkpoints
as intended; do not reuse an older code version's observations as new-engine inference.

## 7. Separate docTR negative-stride runtime failure (6 October 2026)

Status: **reproduced, fixed and regression-tested**. This is a runtime safety fix,
not a claim of correct OCR on the troublesome crop.

The original archived Oaks structural page-17 `SITE LOCATION` control reproduces
the exact failure in docTR recognition preprocessing at `torch.from_numpy`, even
though docTR calls `np.ascontiguousarray`. A negative stride on a singleton axis can
still be marked C-contiguous, so that operation may return the unsafe view unchanged.

TRACE-C now wraps the actual detector/recognizer/orientation preprocessors with
scoped layout guards. Negative-stride or read-only arrays are copied in C order;
pixels, shapes, dtype, orientation, preprocessing attributes and model evaluation
mode are preserved. Torch child-module registration is retained. No global
monkeypatch, installed-package edit, orientation disabling, model change or preferred
reading fallback is used. The policy is recorded in backend provenance.

Verification:

- Four controlled regressions cover singleton negative strides despite contiguous
  flags, all cardinal rotations, read-only arrays, idempotent scoped wrapping and a
  real Torch child-module bridge. Full controlled suite: 259 tests pass.
- Original failing crop: `crop-516398136ed8467b37abd065`, SHA-256
  `71bda7706a71b5210acf83b93ff01643cadb74b4190b31bd968958b630eb7536`, 427 × 99 pixels.
  Cached model files were already present; no downloads/dependency installs.
- Two post-fix real attempts complete without the exception and return identical
  token records. They return nine tokens, including `SITE`, `LC`, `OCATION`, `I`
  and five dash-like marks, several at low confidence. The crop is **not** perfectly
  transcribed; normal disagreement/review logic must still decide whether to retain
  any reading. No normalized engineering evidence is inferred from this diagnostic.
- Source PDFs, archived crops, model weights and historical evaluation outputs are
  unchanged. OCR code changes invalidate earlier freezes and checkpoints as intended.

The preceding real guard/resume checks reused 164 San Gabriel and 154 Oaks pages,
kept the one expected budget failure in each, passed evidence integrity validation,
and produced byte-identical normalized evidence/review JSONL between guard and
resumed runs. Those checks remain historical tests of the checkpoint commit.

## Remaining sequence

1. Rerun bounded then full San Gabriel/Oaks regression checks; independently reviewed
   accuracy references and a new untouched blind-test project remain necessary.

No remaining issue is considered fixed by the context-preservation change.
