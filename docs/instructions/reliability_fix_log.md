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

## Remaining sequence

1. ST-002: preserve approximation and distinguish lab observations from requirements.
2. ST-003: recover explicit readable footing criteria without unsafe text joining.
3. ST-004: retain structured applicability/section conditions for bearing criteria.
4. ST-006: incremental checkpoints, safe resume and explicit interruption handling;
   investigate the known docTR runtime failure separately.
5. Rerun bounded then full San Gabriel/Oaks regression checks; independently reviewed
   accuracy references and a new untouched blind-test project remain necessary.

No remaining issue is considered fixed by completing ST-001/ST-005.
