# Demo Milestone A — sample-library refinement

Date: 2026-10-15. Branch: `feat/demo-sample-refinement-audit`.
Verified base/HEAD at preflight: `90ae67c3d6477c583e5b45639b3b23b8ed3aec77`,
merge PR #11 from `feat/demo-backend-samples`. Phase 4 is already in this ancestry.
Implementation commit: `0704b199b55f557a411597b2ccff9b811a5eadfb` (code/tests; reports committed separately).

## Result and boundaries

Prepared **five single-sided examples / five validated crops**: Oaks three, San Gabriel
two. Both document roles are represented in both datasets. The library includes native
notes, explicit quantities/units, conditions, a geotechnical design table with its
visible footnote, and a source-bound visual annotation with no native text.
**Zero verified matches, zero fresh OCR/model calls, zero cloud requests.**

This is preparation and review, not execution of the complete extraction pipeline.
All engineering applicability remains UNRESOLVED. Local image inspection is recorded
separately from owner review, independent-reader verification, and cloud authorization.
The richer manifest is not yet accepted by the current native-only FastAPI adapter.
No API, OCR, Gemini, semantic-discovery or evidence-verification implementation was changed.

## Repository safety and baseline

Read the migration plan, existing demo guides/report, Phase 3/4 reports and actual
sample/extraction/provider interfaces. No applicable AGENTS.md was found. Fetched
origin, verified the previous branch was pushed and merged, safely fast-forwarded main,
and created this branch. No implementation was committed on main or history rewritten.

Two known owner files were already untracked: `RELATED_REPORT_SAMPLES.md` and
`docs/refactor/PHASE_2C_REAL_WORLD_VALIDATION.md`. Both remain unchanged and excluded.
No unexpected changes were present. A preservation snapshot covers 1,353 existing
files, including .env, sources, frozen references, reports, historical demo campaigns,
evaluation outputs and consumed Gemini admissions.

Baseline offline suite: **778 passed in 221.342 s**; time wrapper 223.64 s,
peak RSS 433,332 KiB. Baseline command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
```

## Authorized source datasets

These are the same exact local development documents used by the previous demo.
Only their existing inventories and bounded source pages were used; no reserved
`test_data` PDFs or reference answers were opened. Oaks is historically hash-listed
holdout material but explicitly exposed/approved development data. This grants no
new cloud authorization. No other project documents were admitted.

| Dataset / role | Original PDF, relative to repository | Pages | SHA-256 |
|---|---|---:|---|
| Oaks / geotechnical | `data/Oaks Stairway & Overlook Project /Specs/RMC22022_RFB_2026-01_Exhibit_D_Geotechnical_Reports.pdf` | 111 | `710d6a192f78903570e4aa638d2cf3e72406d5a056d35ec7465be22b4e166c7a` |
| Oaks / structural | `data/Oaks Stairway & Overlook Project /Plans/Plans.pdf` | 44 | `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af` |
| San Gabriel / geotechnical | `data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf` | 76 | `9c2debf449f4593a79418c697f826845e4e21ce3603c7fe749fbe3930b90ae1a` |
| San Gabriel / structural | `data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf` | 89 | `2866a5f8a000229e77518ffe667085f75f60353f75f837ca6c5403b17f3b25e0` |

The space before `/Specs` and `/Plans` in the Oaks directory is intentional.
Existing paired runs: `outputs/oaks_pair` and `outputs/san_gabriel_pair`. Source hashes,
pair/summary IDs, candidate inventories and comparison inventories are bound into the
new artifacts. The inventory is a retrieval aid; no existing comparison status is
promoted to engineering equivalence.

## Selection algorithm

`src/demo_library/ranking.py` deterministically ranks actual native source observations:

- Existing explicit rule quantity syntax: 40 points; parameter diversity up to 12.
- Literal units: 12; qualifiers: 8; conditions: 6; literal scope: 4.
- A possible label/number/unit combination without an explicit rule: 20, accepted
  for preparation only when a complete vector grid can also be captured.
- Complete bounded vector-grid context: 16 additional points.
- Laboratory context: rejected, with a 70-point penalty. Reference-only, missing-unit,
  unsupported label/value associations and over-budget crops are excluded.

Scores are capped at 100; the threshold is 42. They measure preparation relevance,
not extraction confidence or correctness. Unit/qualifier/condition spans and all reasons
are inspectable. Equal values across documents never contribute to a score or pairing.

Duplicate source geometry merges candidate references rather than increasing score.
The stable tie-breaker is a source/configuration-derived key. Selection reserves one
existing visual investigation when available, prefers one complete table, then covers
dataset/role diversity within five samples. It does not inspect benchmark answers.
The visual example is reused from validated registered geometry; visual discovery across
arbitrary raster sheets is not newly implemented.

The native decision log has **954 distinct source-geometry groups**: 913 rejected,
37 eligible alternatives not selected, four selected. The fifth sample is the separately
registered visual region and is represented in the manifests, not as a native candidate.
Common rejection reasons overlap: 874 missing supported parameter quantities,
718 missing explicit unit text, 27 unsupported label/value associations outside a table,
three laboratory contexts, two oversized anchors. Rejection is about this small demo
library, not a claim that those source passages contain no engineering information.

## Context expansion and compatibility

`src/demo_library/context.py` expands original PDF geometry with bounded padding.
Unambiguous vector lines locate a visible grid; this creates no cell/header/footnote
associations. Connected source blocks may be included for viewing when reading order,
column geometry and literal continuation wording support the expansion. Numbered
new notes and unrelated columns are not declared continuations. An outdented wrapped
paragraph may be included when its shared right edge and overlap support the same column.

All fully contained native blocks retain their original token IDs, polygons, exact
normalized native observation text and reader/version metadata. Original candidate
text/inventory hashes remain available. Partially visible neighbors are listed as
omitted partial tokens. Their text must not be interpreted as complete requirements.
Native observations are not rewritten and no new semantic relationships are created.

The extension is explicitly `TRACE_C_CURATED_DEMO_EXTENSION_V1`, schema version 1,
extension version 1, with `legacy_reader_compatible: false`. It reuses source, page,
render and coordinate concepts. A separate extension is necessary because the strict
existing API manifest requires one fixed-padding native anchor and cannot represent
expanded multi-block context or a zero-native-token visual region. Existing v1 manifests,
selection defaults, old campaigns and API request schemas are unchanged. Legacy readers
fail closed on the extension. A next-milestone adapter is required; changing the API
root to this campaign alone will not make full-pipeline extraction work.

Independent validation reconstructs selection from original inventories/native blocks,
replays deterministic ranking/configuration, checks all selected identities, verifies
source/crop/PNG hashes and code/runtime bindings, and rerenders each crop independently.
Rehashed fabricated token/geometry, promoted trust states, duplicate samples and changed
configuration are rejected. Checksums are integrity bindings, not cryptographic owner
signatures or a defense against an attacker controlling every trusted local input.

## Original versus curated library

| Campaign | Oaks groups / crops | San Gabriel groups / crops | Two-sided groups | Verified engineering matches |
|---|---:|---:|---:|---:|
| Historical `outputs/demo_samples_20261015_v3` | 5 / 10 | 5 / 9 | 9 | 0 |
| Final `outputs/demo_samples_curated_02` | 3 / 3 | 2 / 2 | 0 | 0 |

All new entries intentionally use SINGLE_SIDED and UNRESOLVED. Displaying documents
side by side later must not establish a match. Fewer, stronger source demonstrations
are preferable to forced counterpart passages.

| Dataset / role / PDF page | Intended demonstration | Score | Context review |
|---|---|---:|---|
| Oaks / geotechnical / 14 | Foundation design table: dimensions, reinforcement, units and starred qualification | 66 | Full detected grid visible, relevant labels and footnote legible; title touches upper crop edge; outside-table scope remains unknown |
| Oaks / structural / 31 | Foundation notes, depth qualifier, lower-of condition and inspection requirement | 74 | Target notes 4–6 fully legible; detected wider grid exceeds budget. Not a pressure-table demonstration |
| Oaks / structural / 23 | Small visually challenging percentage annotation and arrow | 80 | Source-bound rotated-page crop is legible, has zero native observations; annotation meaning remains unresolved |
| San Gabriel / geotechnical / 20 | Bearing/loading wording and continued pad-foundation paragraph with dimensions and qualifications | 74 | Preceding block plus continuation captured; following note c is partial and excluded |
| San Gabriel / structural / 14 | Material strengths, maximum qualifier and conditioned compaction requirement | 78 | Target notes 1–3 readable; next pole-height note is partial and excluded; vector probe budget exhausted |

Full source excerpts remain in ignored local manifests/gallery, not this tracked report.

## Exact source coordinates and review locations

Frame: **ROTATED_PAGE_POINTS**. Pages are 1-based original PDF pages, not printed
report page numbers. The visual crop is rotated 270 degrees; other selected pages are 0.

| Sample ID suffix | Role / page | Crop bounds, PDF points | PNG pixels |
|---|---|---|---|
| `908de3265f2e6815e2412160` | Oaks geo / 14 | `[60.0,104.0475845336914,547.592280461238,264.2886962890625]` | 2032 × 669 |
| `a35daf4bbedcb089180e834d` | Oaks structural / 31 | `[1785.94921875,1142.2896728515625,2328.811767578125,1269.2803955078125]` | 2263 × 530 |
| `b3598d84656d6f9b53a5739b` | Oaks structural / 23 | `[328,346,398,404]` | 293 × 243 |
| `9cbc0051db6b2f6e1de7ff7c` | San Gabriel geo / 20 | `[60.02400207519531,60.55998229980469,572.81201171875,259.58001708984375]` | 2137 × 830 |
| `7194fb235379bf056740b33b` | San Gabriel structural / 14 | `[1400.0394287109375,717.5773315429688,1629.1966552734375,884.9771728515625]` | 956 × 699 |

Full IDs start `curated-sample-`. Native anchors respectively:
`ocr-17b4685f63184d4fc8d3`, `ocr-e0584505b75251c2e8ef`, no native anchor for visual,
`ocr-8d7126191410a3acf6b2`, `ocr-a56a38d6d8452982e5bf`.
The visual region retains registered selection `visual-selection-d48a82feb6e1654e3c680838`
and original sample hash rather than fabricating OCR token IDs.
Every manifest includes complete context/candidate references, PNG SHA-256 and render transforms.

The first campaign, `outputs/demo_samples_curated_01`, is preserved as an interim
artifact. Final review found a missing PNG-to-render-hash cross-check; fixing it changed
the code binding. Campaign 01 is therefore explicitly stale under final code and must
not be used as the current validated library. Campaign 02 uses the strengthened check
and an added adversarial rehashed-image regression. Its PNGs and sample identities are
byte-identical to those already inspected; source checks and independent rendering were
repeated with final code.

Open locally:

- `outputs/demo_samples_curated_02/review.html`: dataset review index.
- `oaks/review.html`, `san_gabriel/review.html`: actual crops with source metadata.
- `source_review_gallery.html`: side-by-side independent source cards; adjacency is not pairing.
- `selection_diagnostics.html` / `.json`: rejected and alternative selections.
- `independent_validation.json`: all five source/geometry/image checks PASS.
- `local_visual_review.json`: separate local image inspection, limitations and pending owner review.

Preparation's validation and a second independent run both passed. Each reopens the
original PDF, validates page/rotation, reconstructs observations, checks full anchor
containment, rerenders into a fresh temporary directory and compares PNG and rendering
metadata. Local image inspection assessed legibility/context; it is not an engineering
answer key or independent OCR verification. All five have partial/outside context that
must remain unknown. Owners should approve the gallery before the presentation.

## Rejected and ambiguous historical cases

- Oaks recreation/conservation wording: structural page 15 rejected for no supported
  parameter quantity or explicit unit; it is not a compaction demonstration.
- Oaks retaining-wall/general-footing embedment: no cross-document pairing is made;
  scope differences are not resolved by matching dimensions.
- Oaks structural bearing reference: not presented as a recovered pressure table.
  The selected structural example is explicitly foundation notes, with wider table
  context marked incomplete. A separate complete geotechnical grid demonstrates tables.
- San Gabriel structural pressure inspection instruction: no assertion of a design
  pressure quantity. Material notes are used instead.
- San Gabriel sheet-index seismic hit: not used as a seismic parameter demonstration.
- Different compaction percentages/conditions: not paired or compared as compatible.
  The selected structural condition stays within its own source note.

Alternative candidates and original inventories are preserved, not deleted. Excluded
passages may be useful for later bounded discovery with more appropriate scope/context.

## Capability assessment

Every side records native availability/count, OCR need, independent-reader relevance,
Gemini usefulness, context limits, structural-v2 applicability, lack of geotechnical-v2
equivalence, unresolved scope and supervisor-review suitability. These are assessments. Native text availability does not guarantee table-cell extraction;
topology and independently checked OCR may still be needed for table associations.
For the visual-only example OCR is likely needed and Gemini could investigate the
localized annotation. For tables Gemini may assist visual layout inspection. Neither
assessment means a model was run, a fact verified, or cloud permission granted.
All fresh-inference/independent-verification flags are false and cloud authorization is
NOT_AUTHORIZED. Historical consent is not inherited by the newly expanded visual crop.

## Commands and resources

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python scripts/refine_demo_samples.py --prepare \
  --output outputs/demo_samples_curated_02
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python scripts/refine_demo_samples.py --validate \
  --output outputs/demo_samples_curated_02
# A new campaign must use a fresh destination:
projenv/bin/python scripts/refine_demo_samples.py --prepare \
  --output outputs/demo_samples_curated_03 --max-samples 5
projenv/bin/python -m unittest tests.demo.test_curation -q
```

Preparation: **47.12 s**, peak time-wrapper reported RSS **178,600 KiB**.
Separate validation: **23.53 s** wrapper, 22.622 s measured validation,
peak RSS **153,812 KiB**. Five retained crops total **5,071,951 pixels**, no individual
crop exceeds four million. These are local source/native/vector/render operations,
not OCR or Gemini latency/memory measurements. `/usr/bin/time` maximum RSS is not a
simultaneous summed model/worker memory measurement.

Configuration: 300 DPI, four million pixels/eight million bytes per image, 12-point
padding, maximum 32 candidate-localizations per role, 20 context blocks, 1,200 vector
paths and 5,000 native blocks per page. A 180-second per-dataset budget is checked between candidate
operations; the curation script does not provide a hard preemptive timeout for a single
PyMuPDF vector operation. Installed PyMuPDF 1.28.2 line-based table probing is used;
no ML layout model or dependency was added. See official
[Page.find_tables documentation](https://pymupdf.readthedocs.io/en/latest/page.html).
Rotated grid localization is conservatively unsupported by this helper, while crop
coordinates/rerendering are tested at all four rotations. Vector-heavy pages can exceed
the localization budget; they retain explicit limitations.

## Automated tests and exact changes

New focused suite: **33 passed in 7.491 s**. Coverage includes source-only relevance,
literal spans, reference/index rejection, deterministic ordering, repeated concepts and
source geometry, invalid config, duplicate IDs, missing sides, no network, v1 compatibility,
historical preservation/no overwrite, config changes, source/inventory/code/PNG tampering (including a rehashed modified PNG),
missing images, symlinks, rehashed fabricated geometry/tokens, trust promotion, duplicated
samples, diagnostic integrity, escaped review HTML, complete/over-budget grids,
continuation versus unrelated columns/new numbered notes, and all four rotations.

Final full regression: **811 passed in 221.507 s**; wrapper wall time 223.72 s, peak RSS 436,596 KiB.
No test expectations or existing extraction code were changed. Existing structural,
geotechnical, paired comparison, evidence, provider and backend tests remain in the suite.
Ordinary curation tests block socket connections; provider tests use mocks, not live inference.

Added files only:

- `src/demo_library/__init__.py`
- `src/demo_library/ranking.py`
- `src/demo_library/context.py`
- `src/demo_library/campaign.py`
- `scripts/refine_demo_samples.py`
- `tests/demo/test_curation.py`
- `docs/demo/DEMO_SAMPLE_REFINEMENT_REPORT.md`
- `docs/demo/GEOTECHNICAL_PIPELINE_AUDIT.md`

No existing tracked file was modified. The package is separate from `src/demo` so the
legacy backend's glob-based code binding and historical manifests remain compatible.
Generated manifests/PNGs/source excerpts/gallery/review files stay ignored and local.

## Recommendation

**GO for owner source review and the next separately authorized bounded integration
milestone; NO-GO for claiming the complete OCR/Gemini demo already works.**
The new library has stronger source content and explicit limitations, but has not been
freshly OCR-processed, reader-verified or cloud-authorized. Structural and geotechnical
schema/capability differences must be preserved by the future adapter. No broader
accuracy, recall, compliance or production-readiness claim follows from five crops.
