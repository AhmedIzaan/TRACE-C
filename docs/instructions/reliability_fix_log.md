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

## Remaining sequence

1. ST-005: enforce render resource limits on both cached and fresh pages.
2. ST-002: preserve approximation and distinguish lab observations from requirements.
3. ST-003: recover explicit readable footing criteria without unsafe text joining.
4. ST-004: retain structured applicability/section conditions for bearing criteria.
5. ST-006: incremental checkpoints, safe resume and explicit interruption handling;
   investigate the known docTR runtime failure separately.
6. Rerun bounded then full San Gabriel/Oaks regression checks; independently reviewed
   accuracy references and a new untouched blind-test project remain necessary.

No remaining issue is considered fixed by completing ST-001.
