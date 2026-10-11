# Phase 2C-S — Real-world stabilization

## A. Executive summary

The four reported failures and duplicated timeout identities have targeted fixes. The matched repeat and the final-code local Oaks run completed extraction, context assembly and diagnostics with exit 0. All six previously missing native-text pages now export observations: **511 additional native tokens**, with all 2348 previously exported native records preserved as exactly equal parsed records. Profiling and engineering coverage remain incomplete.

A separate selected-page run completed **two automatically localized primary OCR regions on original page 23**, exporting six OCR tokens without rendering the full sheet. Independent verification did not complete: later profiling consumed the remaining run budget, and four selected secondary regions failed before inference. Their critical readings correctly ABSTAIN. One primary reading is demonstrably wrong: printed `4.5%` became `5%`. Successful bounded rendering is not successful engineering recognition.

The bearing-table block now has **zero SUPPORTED continuation links and five UNRESOLVED links**, replacing five false supported links. A genuine four-line reinforcement note retains its original context ID and exceptions. The revision-heading false positives are removed; legitimate letter and numeric revision references remain covered by positive tests.

Recommendation: **CONDITIONAL GO for separately authorized, disabled-by-default Phase 3 provider architecture; NO-GO for production engineering extraction or live provider evaluation on the strength of this run.** No Phase 3 work was performed.

## B. Root-cause analysis

| Failure | Cause | Correction and observed result |
|---|---|---|
| Native text disappears on profiling timeout | Native extraction was inside the isolated profiling worker, after image/vector profiling. A timeout discarded its whole return value. | Extract and validate native observations independently before profiling. Preserve source IDs, polygons and reader metadata; record native extraction and profiling states separately in the source-bound routing artifact. Page 4 exports 224 tokens despite REGION_TIMEOUT. |
| Large sheets prevent targeted OCR | Routing allocated a full-page raster before cropping. The 2592 × 1728-point sheets require 77,760,000 color pixels at 300 DPI, exceeding the 16-million routing cap. | Render a padded, bounded PDF clip directly with PyMuPDF. Original page dimensions remain in metadata; explicit clip bounds and global pixel origin define the inverse coordinate transform. |
| Table values become multiline prose | Consecutive PDF line indices in one storage block were sufficient for continuation, even when cells occupied separate columns on the same baseline. | Require progression perpendicular to the native reading axis, compatible indentation and spacing, and reject scalar/identifier lists. Authoritatively assigned table tokens are excluded from prose assembly. Unsafe same-block continuations remain UNRESOLVED. |
| REVISIONS supplies revision S | The revision label regex lacked a terminal word boundary and allowed zero separation before the captured letter. The final S inside the heading matched. | Require a complete revision label plus whitespace/delimiter, or explicit `Rev.` syntax, followed by a bounded identifier. Extraction and grounding use the same stricter observable marker rule. |
| Timeout region IDs repeat across pages | The fallback identity hashed document-level source fields without a page number. | Bind the deterministic identity to document source, page number and original page dimensions. Seven matched-run timeout IDs and fifteen selected-run unavailable-profile IDs are unique. |

## C. Implementation and compatibility

Exactly these files are included in the stabilization change:

| File | Change |
|---|---|
| `src/structural/processing.py` | Independent validated native observations; separate extraction/profile state; page-bound fallback identities; bounded padded union selection and direct clip rendering. |
| `src/ocr/rendering.py` | `render_pdf_region`, clip pixel geometry, invertible `RegionCoordinateTransform`, optional validated clip metadata and source-bound cache reuse. |
| `src/structural/resources.py` | Existing isolated renderer dispatches clip requests to the direct-region renderer. |
| `src/ocr/checkpoints.py` | Clip-render identity namespaces the existing tile journal; existing binding and atomic persistence remain authoritative. |
| `src/structural/context_assembly.py` | Conservative native continuation geometry and unresolved relationships; no new table semantics. |
| `src/evidence/rules.py` | Narrow revision-marker lexical correction; no threshold or reader-policy changes. |
| `tests/structural/test_stabilization.py` | Eleven controlled regressions, including nonzero-origin interrupted tile resumption and clip/full-page cache isolation. |
| `docs/refactor/PHASE_2C_STABILIZATION_REPORT.md` | This implementation/evaluation report. |

No application dependencies, model backends, geotechnical modules, paired comparison modules, frozen references, reserved test data or legacy CLI defaults were changed. The existing shared reference rule is corrected; geotechnical numeric extraction and comparison policies are untouched.

### Small additive render contract

A clip render retains schema version 1 and original displayed-page dimensions, adding `clip_bbox_pdf` and `pixel_origin`. Its pixel dimensions describe the actual clip, not an imaginary full raster. For clip scale `s = dpi / 72` and integer global pixel origin `o`, original page point `p` maps to local pixel `s*p-o`; the inverse is `(pixel+o)/s`. All coordinates remain `ROTATED_PAGE_POINTS`.

Legacy full-page metadata omits both optional fields entirely and retains its existing transform and serialization. Source identity, page/rotation, DPI, renderer version, exact clip geometry, image hash, tile configuration, model/configuration bindings and routing code/policy remain checked. Clip journals use the existing checkpoint store with an added render-ID namespace. Incompatible old code-bound checkpoints require a fresh run; integrity was not weakened to increase reuse. Corrupted pixel-cache entries are rejected and rendered anew; corrupted inference checkpoints still fail rather than silently accepting observations.

PyMuPDF's tolerant integer clip bounds are used for estimation and validated against actual pixmap origin/dimensions. Both blank previews and final RGB rasters are clipped. Pixel limits apply before allocation, including cached image reuse. The parent checks render pixels, total accounting, memory headroom, available time and call budget; isolated workers retain deadline and memory enforcement. No global budget was increased to repair rendering.

### Preserved page/raster contract and bounded routing

The downstream page-result contract binds one raster to one page observation. Routing therefore constructs one deterministic padded union of selected OCR/topology regions, admitting regions only while that union fits resource limits. A disjoint region that would exceed the union budget stays explicitly DEFERRED with render-budget exhaustion. It is not cropped to a smaller, misleading area. This preserves existing secondary-reader, topology, tile, seam-repair and deduplication paths without a new persistence system or multi-raster page schema.

Full-page fallback remains available when enabled and within limits. A prohibited full-sheet raster remains rejected. Native-only legacy mode continues to use its original path. Context objects remain independent observations and do not create confirmed evidence.

## D. Before-versus-after evaluation

Authorized source: the same local Oaks development `Plans.pdf`, 44 pages, SHA-256 `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af`. Original PDF and prior evaluation outputs are unchanged. No reserved documents were opened.

Baseline checkout: Phase 2C merged through PR #4 into `origin/main`, commit `2b00c4f836ca3bf03f0e19e403085b0b0dd33188`. Stabilization was evaluated on its dedicated branch; exact source file hashes are in local `environment.json`. Local main remains at that baseline commit.

Environment: Python 3.12.3, PyMuPDF 1.28.2, PaddleOCR 3.7.0, PaddlePaddle 3.3.1, PaddleX 3.7.2, docTR 1.1.0, Torch 2.8.0+cpu, torchvision 0.23.0+cpu; four CPUs, approximately 15 GiB physical RAM. Existing cached PP-OCRv6 detection/recognition and docTR weights were used. No dependencies or models were installed/downloaded.

Initial ignored evaluation root: `outputs/evaluations/phase2cs_oaks_20261011_01/`. Those measurements and validations preceded the final clip/full-page cache-scope guard. A fresh final-source repeat is recorded separately below; earlier outputs are retained, not reinterpreted or overwritten. Both runs used separate output and engine-cache/checkpoint directories. `network_guard/sitecustomize.py` blocks IPv4/IPv6 connection attempts; model-source checks were disabled and Hugging Face offline mode enabled. No cloud inference was performed.

Exact matched command, with the same routing settings as the previous successful bounded run (outer safety deadline is separately recorded):

```bash
PYTHONDONTWRITEBYTECODE=1 PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True HF_HUB_OFFLINE=1 \
PYTHONPATH="$PWD/outputs/evaluations/phase2cs_oaks_20261011_01/network_guard:$PWD" \
/usr/bin/time -v -o outputs/evaluations/phase2cs_oaks_20261011_01/matched.time \
timeout --signal=TERM --kill-after=5s 360s projenv/bin/python -m src.pipeline.run_structural \
  --structural 'data/Oaks Stairway & Overlook Project /Plans/Plans.pdf' \
  --project-id oaks_local_validation --workspace . --allow-holdout \
  --region-routing --context-assembly --routing-max-seconds 180 --routing-region-seconds 5 \
  --cache outputs/evaluations/phase2cs_oaks_20261011_01/matched_cache \
  --output outputs/evaluations/phase2cs_oaks_20261011_01/matched \
  > outputs/evaluations/phase2cs_oaks_20261011_01/matched.log 2>&1
```

The selected-page command uses the same environment prefix and executable with these explicit changes: timer/log/output/cache names `selected`, outer timeout `480s`, `--page 23 --routing-no-fallback --routing-max-seconds 240 --routing-region-seconds 120`. Render/crop/pixel/memory caps remain unchanged. Page 23 was chosen from previously observable raster-gap candidates; no crop coordinates or expected answers were supplied to routing. Disabling fallback allows the actual detected regions to be processed under selected-page mode without forcing a prohibited full-sheet raster.

### Final-code repeat after cache-scope hardening

The final implementation was re-evaluated after the cache-scope regression and complete test suite, with fresh output/checkpoint directories under `outputs/evaluations/phase2cs_oaks_20261011_02/`. The initial root remains unchanged. Exact final command:

```bash
PYTHONDONTWRITEBYTECODE=1 PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True HF_HUB_OFFLINE=1 \
PYTHONPATH="$PWD/outputs/evaluations/phase2cs_oaks_20261011_02/network_guard:$PWD" \
/usr/bin/time -v -o outputs/evaluations/phase2cs_oaks_20261011_02/routed.time \
timeout --signal=TERM --kill-after=5s 480s projenv/bin/python -m src.pipeline.run_structural \
  --structural 'data/Oaks Stairway & Overlook Project /Plans/Plans.pdf' \
  --project-id oaks_local_validation --workspace . --allow-holdout \
  --region-routing --context-assembly --page 23 --routing-no-fallback \
  --routing-max-seconds 240 --routing-region-seconds 120 \
  --cache outputs/evaluations/phase2cs_oaks_20261011_02/engine_cache \
  --output outputs/evaluations/phase2cs_oaks_20261011_02/routed \
  > outputs/evaluations/phase2cs_oaks_20261011_02/routed.log 2>&1
```

Final-code results: **44 pages visited, 36 native-token pages, 2859 native tokens, six OCR tokens, two completed primary OCR regions, 222 candidates, 285 evidence records (93 FOUND / 190 ABSTAIN / two AMBIGUOUS)**. Context has 12523 objects, 11713 relationships (7170 SUPPORTED / 4535 UNRESOLVED / eight REVIEW / zero COMPETING), and 25532 formal citation occurrences. Context remains COMPLETE_FOR_AVAILABLE_OBSERVATIONS; engineering completeness remains false. No context conclusions were promoted.

Final profiles: 32 completed, 12 unavailable (pages 33–44 after runtime exhaustion), with 12 unique page-bound unavailable-profile IDs. Routing contains 829 regions: 703 PROCESSED, 125 DEFERRED and one UNRESOLVED. All six previously lost native pages retain the same counts even when later profiling cannot run. The table correction, preserved genuine multiline note and removed revision-heading matches reproduce under final source. All 2348 prior native records remain exactly equal.

Final resource measurements: **343.12 s overall wall time, 1091104 KiB maximum RSS, 1117564928-byte monitored peak worker tree, 9402259 rendered color pixels, two primary inference attempts / 216249 inference pixels**, and a 250.64-second final routing snapshot. The page-23 clip remains 1617 × 711 pixels. Four requested secondary checks fail before inference because the run budget is exhausted, leaving four critical primary tokens ABSTAIN and two noncritical tokens UNCHECKED. The source-verified percentage error remains unconfirmed. Final suite execution overlapped some finishing profiling/export, so these timings are descriptive, not a speed comparison.

The next table retains the initial matched/selected measurements **before the final cache-isolation guard**. Their source/file fingerprints and contemporaneous validations are preserved in root `01`; final-source fingerprints, outputs and authoritative validation are in root `02`. Profile-count variation between the initial selected run and final repeat is timing-dependent and does not measure localization accuracy.

| Metric | Previous bounded run | Stabilized matched run | Stabilized selected-page run |
|---|---:|---:|---:|
| Source pages | 44 | 44 | 44 |
| Native-token pages | 30 | 36 | 36 |
| Native tokens | 2348 | 2859 | 2859 |
| Exported OCR tokens | 0 | 0 | 6 |
| Completed profiles | 34 | 37 | 29 |
| Unavailable/failed profiles | 10 | 7 | 15 |
| Source candidates | 219 | 222 | 222 |
| Evidence records | 306 | 285 | 285 |
| FOUND / ABSTAIN / AMBIGUOUS | 117 / 187 / 2 | 93 / 190 / 2 | 93 / 190 / 2 |
| Confirmed revision references | 54 | 0 | 0 |
| Context objects / relationships | 8957 / 9304 | 12509 / 11705 | 12523 / 11713 |
| Relationship SUPPORTED / UNRESOLVED / REVIEW / COMPETING | 7492 / 1812 / 0 / 0 | 7170 / 4535 / 0 / 0 | 7170 / 4535 / 8 / 0 |
| Formal context citation occurrences | 18994 | 25510 | 25532 |
| Routing regions | 987 | 1080 | 736 |
| Regions PROCESSED / DEFERRED / INCOMPLETE / UNRESOLVED | 875 / 112 / 0 / 0 | 965 / 112 / 3 / 0 | 613 / 122 / 0 / 1 |
| Context available-observation status | INCOMPLETE | COMPLETE_FOR_AVAILABLE_OBSERVATIONS | COMPLETE_FOR_AVAILABLE_OBSERVATIONS |

The six retained pages export respectively: page 4: 224; page 11: 73; page 17: 69; page 18: 60; page 19: 55; page 43: 30 native tokens. Their sum is 511. Page 4 still has the prior 5419 native source characters; independent extraction now survives its profile timeout. All prior native observations are present with exactly equal parsed records, not merely equal text counts.

All 54 previous confirmed revision references contained the REVISIONS heading. Their removal is intentional. Additional retained native source observations produce other literal references, so net FOUND counts alone cannot quantify the revision correction. Fewer FOUND records or more context objects are not accuracy/completeness metrics.

Profile completion counts vary with timing and workload. The selected run has a different selection/fallback/deadline configuration and is not a speed or accuracy comparison against the previous run. COMPLETE_FOR_AVAILABLE_OBSERVATIONS describes assembly of available source observations; it does not certify complete processing, correct relationships, table topology or engineering understanding. More conservative continuation removes the previously reached note-line limit, while unresolved associations remain numerous.

## E. Source-cited extraction examples and independent verification

All coordinates below refer to the original displayed PDF page in points. Native observations have no authoritative table-cell ID unless separately established; none is invented.

| Page | Source citation | Before / after | Source check |
|---|---|---|---|
| 4 | 224 original native token records, source hash above; page routing artifact | Native chars available but zero exported tokens → native tokens exported while profiling is FAILED and coverage INCOMPLETE. | PASS for source identity/observations; this is retention, not complete drawing interpretation. |
| 31 | `ocr-fab71253314a763545ec`, bbox `[1904.16,1083.98,2298.57,1095.88]` | Six separately positioned numeric cells were one note with five SUPPORTED edges → six isolated one-line observations and five UNRESOLVED edges. Old false block `context-28258a5b1e279a33930e7173` is absent. | PASS: fresh visual clip shows distinct table columns. Headers, units and starred scope remain unassociated rather than guessed. |
| 31 | `ocr-bd2e2b433d249edfeae3`, bbox `[1252.80,707.06,1750.90,794.92]`; `context-54bef2ddc78bd3e5cee1ca73` | Genuine four-line reinforcement note remains one block with three SUPPORTED continuations, preserving its final exception “UNLESS NOTED OR DETAILED OTHERWISE.” | PASS: source clip confirms continuous prose and the exception. Context is not a newly confirmed fact. |
| 31 | `ocr-ea61a5ca112320774201`, bbox `[2339.14,89.42,2351.69,302.76]` | Last S in `REVISIONS DATE` previously FOUND as a revision → no confirmed revision identifier from the heading. | PASS: fresh vertical title-block clip shows heading text and no standalone revision marker at this citation. |
| 31 | `ocr-688b53687bbcdb9c61dd`, bbox `[1251.83,126.25,1764.34,259.60]` | Existing explicitly stated concrete strength remains 3000 psi; no context-to-confirmation promotion. | Existing literal source-bound evidence preserved; this run does not establish professional engineering validation. |
| 23 | Raw tile token `ocr-3fc60e41fd1afbd4a096`; exported token `ocr-024d792a5f342d314222`; region `region-0f448dbdd60831653228`; polygon `[[359.76,369.60],[375.84,371.04],[374.64,384.00],[358.32,382.32]]` | Primary reader emits `5%`; actual source is `4.5%`. Exported reading ABSTAIN after secondary budget failure; no confirmed engineering conclusion. | FAIL recognition, PASS localization/source-coordinate check and safe abstention. The failure reason is lack of verification budget, not a completed reader disagreement. |

Fresh source clips are under `source_checks/`; they are ignored and not included in the commit. The page-23 original-source clip independently verifies the incorrect percentage rather than trusting OCR agreement. Six-token localization/recognition does not imply full-page coverage; outlined/vector text outside the localized raster gaps remains unknown.

## F. Automated tests and integrity

Baseline: `PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q` — **483 tests, PASS, 75.698 s** before edits.

New regression coverage:

- Profile timeout preserves validated native observations and resumed exports.
- Page-aware timeout IDs are deterministic across equivalent runs.
- Large-sheet automatic routing uses a bounded clip and retains original page dimensions/source coordinates.
- Nonzero clip-origin interruption after one completed tile resumes only the remaining tile, with identical tokens and primary page results including provenance.
- All four rotations reproduce direct PyMuPDF clip pixels and invert coordinates; render metadata round trips and source/hash/cache bindings remain checked. A clip cache cannot satisfy a full-page request even when other metadata matches.
- Invalid bounds and pixel exhaustion are rejected before rendering; boundary crops use validated integer bounds.
- Adjacent cells, separate columns, scalar lists and schedule identifiers do not form SUPPORTED continuations; ambiguous links are UNRESOLVED.
- Genuine multiline notes, qualifiers and exceptions remain supported across all rotations.
- Revision heading/substrings/ambiguous labels/unrelated letters are rejected; valid letter/numeric markers remain accepted.
- Evidence extraction and independent grounding reject the revision-heading false positive.

Existing tests also exercise overlapping regions/context padding, deduplication, zero-token/unknown/vector content, pixel/region/time/memory exhaustion, full-page fallback, corrupted/missing artifacts, source/code/model/policy mismatch, immutable raw tile persistence, seam repair, table safeguards, independent-reader disagreements, context tampering/resume and legacy integration behavior. Existing test expectations were not changed.

Complete suite after the final cache-scope guard: **494 tests, PASS, 83.169 s**. Final pre-commit full suite: **494 tests, PASS, 90.308 s**, including stronger nonblank-pixel checks for every rotation. Both runs used `PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q`. Initial focused checks found the clip-rounding mismatch, which was corrected using PyMuPDF integer bounds. No failing check was bypassed.

Matched-run authoritative checks passed: evidence validation `valid=true` for 285 records, context reconstruction/validation passed, diagnostics validation `valid=true`, source SHA unchanged. The initial selected-run authoritative validation passed and is recorded in local `selected_validation.json`. Final-source authoritative checks also passed: evidence `valid=true` for 285 records, context authoritative reconstruction passed, diagnostics `valid=true`, and all 2348 prior native records remain exactly equal. Results are in root `02/validation.json`. These validators establish integrity/grounding and reconstruction, not general recognition correctness.

### Controlled legacy comparison against the merged baseline

A separate synthetic native-text fixture was executed in legacy mode against archived `origin/main` source and stabilization source, using the same source/workspace/settings. These four files are byte-identical:

| Artifact | Shared SHA-256 |
|---|---|
| `ocr_tokens.jsonl` | `866f404ea2b61b4193ec9334928e71f9456ca7434b3611438094ec20c659939d` |
| `evidence_candidates.jsonl` | `e92aba69570310c9cd52135e256dc923c3336c299b9275b6da3162211043d71b` |
| `normalized_evidence/normalized_evidence.jsonl` | `08b61462c33dd04630739e13f2eb061d076aa0b7691789a49412702b21572eb4` |
| `normalized_evidence/confirmed_evidence.jsonl` | `08b61462c33dd04630739e13f2eb061d076aa0b7691789a49412702b21572eb4` |

This is controlled compatibility evidence for unaffected source statements, not a real-model legacy benchmark. The intentionally invalid revision interpretation is corrected in both legacy and routed modes.

## G. Resources and performance

| Measurement | Previous bounded run | Stabilized matched | Stabilized selected |
|---|---:|---:|---:|
| Overall wall time | 236.69 s | 269.82 s | 342.60 s |
| GNU time maximum RSS | 640204 KiB | 855032 KiB | 1088516 KiB |
| Routing final snapshot time | 159.76 s | 181.41 s | 251.02 s |
| Monitored peak worker-tree RSS | 438534144 bytes | 708206592 bytes | 1114882048 bytes |
| Rendered color pixels | 0 | 27627368 | 9402259 |
| Actual primary inference attempts | 0 | 3 timed-out calls | 2 completed calls |
| Inference pixels | 0 | 4248276 | 216249 |
| Completed primary OCR regions | 0 | 0 | 2 |

The selected page-23 union render is **1617 × 711 = 1,149,687 pixels**, with original clip `[34.4327,287.5200,422.1687,457.9209]` and original page dimensions 2592 × 1728 points. It avoids the prohibited 77,760,000-pixel full raster. Render totals include other bounded topology/routing renders and are cumulative RUN_TOTAL values, not sums of repeated per-page snapshots. Processing pixel accounting includes topology as well as OCR; clipped low-resolution blank previews, downstream crop copies and manual source checks are not included in the color-render counters.

Worker limits prevent rendering/inference after resource exhaustion; parent native preservation, cleanup/export and later diagnostics/context are not a hard whole-CLI deadline. Final routing snapshots therefore exceed the configured 180/240 seconds. The outer 360/480-second safety deadlines did not fire. This distinction is a remaining resource-policy limitation, not a claim that the entire pipeline met those shorter wall deadlines.

Paddle child termination messages in the matched log correspond to isolated deadline cancellation; the parent completed and records the work as incomplete. In the selected run, all four requested critical secondary regions failed with `RUNTIME_BUDGET_EXHAUSTED` before model inference; two noncritical regions remained unselected. Four primary tokens ABSTAIN, two remain UNCHECKED. The additional OCR observations added no candidates or confirmed evidence.

These runs provide observed costs, not a speed-improvement claim. Different recovered native workloads, timing variation, configuration differences and some overlap with independent validation/checking prevent a controlled performance conclusion. Model-internal resize/retry operations are not counted as individual calls by the routing attempt counter. Real-model interrupted/resumed inference was not benchmarked; resumption equivalence is synthetic/test-backed.

## H. Remaining limitations

1. **Verification scheduling:** document-wide profiling can consume the run budget before post-primary secondary verification. Primary localization/recognition can succeed while verification remains unavailable. Budget reservations must never be converted into confirmation.
2. **Recognition:** page 23 demonstrably misreads a percentage and splits a decimal observation. No threshold or disagreement policy was relaxed. No accuracy, recall or engineering completeness percentage is calculated.
3. **Localization:** vector/outlined lettering is not reliably localized. Unknown geometry, unavailable profiles and unprocessed regions remain visible. Seven initial matched profiles, fifteen initial selected profiles and twelve final selected profiles are unavailable, for different configurations/timing.
4. **One-raster page binding:** widely separated eligible regions may be deferred when their padded union exceeds render limits even if individual crops could fit. Supporting several raster bindings per page requires a separate, compatible contract design; this phase preserves the functioning downstream contract.
5. **Table/source interpretation:** native cells still lack authoritative cell/header/unit/footnote assignments. The bearing table is no longer false prose, but its engineering quantities and starred scope are not recovered by guessing. Native citations often identify a whole original text block rather than a verified cell.
6. **Cross-stage diagnostic IDs:** raw tile observations and deterministic deduplicated exported tokens can have different IDs. Both artifacts retain source geometry, text, tile and model provenance, but raw route-token IDs are not always directly joined to final IDs in aggregate routing diagnostics. A missing aggregate citation/secondary association is not evidence that the raw checkpoint disappeared. Do not use region-ID-only or raw-token-ID-only joins to claim verified coverage.
7. **Source guarantees versus truth:** successful source/hash/context validation does not certify every interpretation. The percentage error is source-located yet wrong, and assembled relationships remain separate from confirmed evidence.
8. **Evidence scope:** the repeat covers one explicitly authorized development PDF. It is not holdout evaluation or production readiness. Legacy real-document timing comparison remains unavailable; the comparison supplied here is controlled and synthetic.

## I. Phase 3 readiness and review boundary

**CONDITIONAL GO** only for a separately approved provider architecture that remains disabled by default, retains independent verification/abstention, and treats context as proposed observations. **NO-GO** for production claims or live provider evaluation justified solely by this single-document run.

Priorities supported by observed results:

1. Reserve enough budget for required independent readers before spending it on additional profiling/primary work; page 23 currently yields six observations but zero completed secondary reads.
2. Repair explicit raw-to-deduplicated token mapping in coverage diagnostics without changing deterministic seam merging or treating raw tokens as verified.
3. Design compatible multiple bounded-render page bindings if deferred disjoint-region coverage must be expanded; retain source/geometry/model/policy checks.
4. Obtain authoritative table topology/cell citations before linking bearing values, units and footnote scope. Continue to reject unsupported prose links.
5. Measure model initialization and interpretation on bounded, source-verified samples; the printed 4.5% error must remain an abstention until independently resolved.

Artifacts: matched/selected exports and independent context under their respective directories; `matched_metrics.json`, `selected_metrics.json`, environment, validation results, logs/timers, source checks and `parity/comparison.json` and `parity/comparison_final.json` under root `01`. Final source also reproduces all four baseline canonical hashes above; its independent outputs are in `parity/after_final/`. Final-code metrics, environment fingerprints, logs, timer and validation results are under root `02`. Original evaluation outputs, original PDF and the untracked real-world validation report are preserved. The original validation report SHA remains `5af9967e242e7d97b656279726eeb429c8691432fc458f8d1db316867f42b378`.

Only stabilization code, tests and this report are intended for the stabilization commit. The pre-existing real-world validation report stays untracked and unmodified. No PDF, model, secret, image, runtime output or log is included. No push/merge or later phase is authorized by this report; owner review is required.
