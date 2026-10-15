# Milestone B — bounded pipeline validation

Date: 2026-10-15 (Asia/Karachi). Branch: `feat/demo-full-pipeline`.
Base: `9b0fbc4` (Milestone A merged in PR #12).
Implementation commit: `1fb3556f5a3ae64563e60c3bb6bb99be7c17ff52`.

## Completion and interpretation

Implementation and offline real-model evaluation are complete, with **four COMPLETED
jobs and one PARTIAL job**. All five crops were admitted, previewed and source-validated;
all returned PaddleOCR and independent docTR observations. San Gabriel's geotechnical
primary output remains PARTIAL because of `UNRESOLVED_TILE_SEAM`. Its bounded continuation
reused durable tiles and left time for docTR; native evidence survived throughout.
Gemini is NOT_AUTHORIZED in all five actual jobs, with zero cloud requests. The known
visible `4.5%` still reads `5%` in both local OCR readers and remains under REVIEW.
This is a demonstrated backend pipeline with explicit limitations, not complete live
Gemini operation or production engineering readiness.

This evaluation distinguishes model invocation, source/coordinate integrity, reader
agreement, software-grounded v1 evidence, structural semantic proposals, engineering
applicability and cloud execution. A completed job or HTTP 200 is not an accuracy score,
a verified engineering match, professional approval or proof of document completeness.
There is no held-out accuracy measurement and no compliance judgment.

## Preflight and preserved baseline

Fetched remote state and verified both previous demo branches were merged into main.
The worktree contained only the two known untracked owner files:
`RELATED_REPORT_SAMPLES.md` and `docs/refactor/PHASE_2C_REAL_WORLD_VALIDATION.md`.
They remain unchanged and excluded. Local main was safely fast-forwarded to the merge,
then this dedicated feature branch created. No application commit was made on main.

Read the refactor plan, demo refinement/audit/backend/validation documentation, relevant
Phase 2–4 contracts/reports, actual model adapters and source/checkpoint/evidence APIs.
No applicable AGENTS.md was found. A 1,396-file preservation snapshot covers original
PDFs, .env, owner files, frozen references, historical reports, sample campaigns,
checkpoints and consumed Gemini pilot artifacts. All 1,396 snapshot entries were rehashed unchanged (PASS).
No reserved `test_data` document or new unapproved private PDF was inspected.

Baseline command:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
```

**811 tests passed in 213.228 seconds**; wrapper wall time 215.09 s,
peak RSS 435,664 KiB. Baseline log: `/tmp/trace_c_milestone_b_baseline.log`.

## Environment and models

Python 3.12.3; PyMuPDF 1.28.2; PaddleOCR 3.7.0; PaddlePaddle 3.3.1;
PaddleX 3.7.2; python-doctr 1.1.0; Torch 2.8.0+cpu; torchvision 0.23.0+cpu;
Google GenAI SDK 2.29.0; FastAPI 0.143.1; Pydantic 2.13.5.
Existing Linux host: four CPUs, approximately 15 GiB physical RAM.
No packages, SDK versions or models were installed/downloaded.

Existing assets were found under `outputs/paddlex_cache/official_models` and
`outputs/doctr_cache/models`. The evaluation uses isolated copies under
`outputs/demo_pipeline_measurement_01/assets`, preserving the originals:

| Asset | Existing file size / purpose |
|---|---|
| PP-OCRv6_medium_det | 62,298,334 bytes including local inference/config files |
| PP-OCRv6_medium_rec | 76,862,530 bytes including local inference/config files |
| PP-LCNet_x1_0_textline_ori | 6,856,668 bytes including local inference/config files |
| db_resnet50-79bd7d70.pt | 102,021,912 bytes |
| crnn_vgg16_bn-0417f351.pt | 63,303,144 bytes |
| mobilenet_v3_small_crop_orientation-f0847a18.pt | 6,233,146 bytes |
| mobilenet_v3_small_page_orientation-8e60325c.pt | 6,233,146 bytes |

All reader subprocesses block Python socket connections and set offline/model-source
check controls. The current worker never reads .env or receives credentials. API key
presence is not used as consent. No Gemini metadata or inference request was made.

## Measured resource decision before changing model-worker limits

The original native FastAPI worker retains its roughly 90-second wall timeout and 2-GiB
address-space restriction. It was not repurposed by blindly raising those limits.
Separate bounded local probes used the approved geotechnical table crop, existing models,
network blocking and a 150-second outer deadline. Each measured model initialization,
then first and second inference on the same bounded input within one process.

| Reader | Cold initialization | First inference | Warm inference | Peak RSS | Final virtual mapping size | Source pixels |
|---|---:|---:|---:|---:|---:|---:|
| PaddleOCR | 14.202 s | 44.007 s | 41.339 s | 2,086,680 KiB | 3,057,324,032 bytes | 1,359,408 |
| docTR | 15.568 s | 11.660 s | 11.257 s | 1,278,660 KiB | 3,458,035,712 bytes | 1,359,408 |

Probe token counts were 16/16 primary and 67/67 secondary for the repeated calls.
These are real installed-model invocations, not mock measurements. They show that
virtual address-space reservation exceeds 2 GiB even though resident memory is lower.
The new isolated model workers use sampled 3072-MiB resident limits and 4096-MiB virtual
allocation headroom, sequential readers, bounded time/calls/pixels and reserved secondary
verification time. This is not an unrestricted increase to the legacy worker.

Model-probe artifacts: `outputs/demo_pipeline_measurement_01/` (ignored).
The probes measure model costs, not general accuracy or engineering completeness.
There is no resident-model pool in the API: fresh jobs initialize isolated models;
compatible saved jobs replay results with **zero new model calls**. The warm probe
measurements must not be presented as fresh API end-to-end latency.

## Authorized original sources and crops

Only the exact development pairs from Milestone A were used. Page counts identify
sources; no 320-page OCR run was performed.

| Dataset / role | Original PDF | Pages | SHA-256 |
|---|---|---:|---|
| Oaks / geotechnical | `data/Oaks Stairway & Overlook Project /Specs/RMC22022_RFB_2026-01_Exhibit_D_Geotechnical_Reports.pdf` | 111 | `710d6a192f78903570e4aa638d2cf3e72406d5a056d35ec7465be22b4e166c7a` |
| Oaks / structural | `data/Oaks Stairway & Overlook Project /Plans/Plans.pdf` | 44 | `b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af` |
| San Gabriel / geotechnical | `data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf` | 76 | `9c2debf449f4593a79418c697f826845e4e21ce3603c7fe749fbe3930b90ae1a` |
| San Gabriel / structural | `data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf` | 89 | `2866a5f8a000229e77518ffe667085f75f60353f75f837ca6c5403b17f3b25e0` |

The exact crop definitions and PNG hashes remain in unchanged
`outputs/demo_samples_curated_02/{dataset}/manifest.json` and in the evaluation artifacts.
All use ROTATED_PAGE_POINTS, original document/page identity and direct source-bound
raster transforms. Full sample IDs have prefix `curated-sample-`.

| Sample ID suffix | Dataset / role / page | Requested PDF bounds | Pixels |
|---|---|---|---|
| `908de3265f2e6815e2412160` | Oaks geo / 14 | `[60.0,104.0475845336914,547.592280461238,264.2886962890625]` | 2032 × 669 |
| `a35daf4bbedcb089180e834d` | Oaks structural / 31 | `[1785.94921875,1142.2896728515625,2328.811767578125,1269.2803955078125]` | 2263 × 530 |
| `b3598d84656d6f9b53a5739b` | Oaks structural / 23, rotation 270 | `[328,346,398,404]` | 293 × 243 |
| `9cbc0051db6b2f6e1de7ff7c` | San Gabriel geo / 20 | `[60.02400207519531,60.55998229980469,572.81201171875,259.58001708984375]` | 2137 × 830 |
| `7194fb235379bf056740b33b` | San Gabriel structural / 14 | `[1400.0394287109375,717.5773315429688,1629.1966552734375,884.9771728515625]` | 956 × 699 |

The library totals 5,071,951 retained raster pixels. Tiling overlap/seam rereads, where
used, are additional bounded processing pixels and are reported separately. No crop
was expanded, replaced, manually redrawn or authorized for cloud transmission here.

## Initial real campaign and investigated failures

`outputs/demo_pipeline_validation_01` is preserved. It produced two completed structural
note jobs, one partial geotechnical paragraph job and two failed side assemblies.
All images/previews were source-validated and the models ran on bounded crops only.

For Oaks geo page 14, PaddleOCR returned 16 tokens and docTR 67. The wrapper then rejected
four docTR polygons touching the PNG top because it compared their source coordinates
against the requested floating-point PDF clip rather than the actual integer pixel grid.
An authenticated offline replay isolated `OCR_SOURCE_CROP_MISMATCH`; no extra inference
was needed for that diagnosis. The actual raster top is 103.92 points, compared with
requested 104.0475845336914. Every rejected polygon was within the true source-bound raster.
The visual-only crop exposed the same containment issue.

The correction preserves original polygons, records the exact rendered extent, validates
page/raster containment, and excludes requested-selection edge observations/support from
evidence. It does not clamp coordinates, relax confidence or upgrade a reading. A regression
covers the exact class of pixel-edge case. Failure progress is now retained even if a
side cannot publish final evidence; safe category/module/line diagnostics exclude raw
exception messages. Partial authenticated observations can still be inspected.

San Gabriel's first paragraph OCR failed inside the primary reader. The original handler
did not retain enough detail to establish the exact SDK cause; memory versus payload
failure cannot honestly be reconstructed from that generic code. Safe classifications
and sampled resource metadata were added, and larger crops now use existing bounded
Paddle tiles/seam repair/durable checkpoints. No rendering/memory budget was raised to
make the crop pass. The final repeat below is the relevant result, not an assertion that
all initial failures were OCR recognition errors.

The first evaluation script could return zero while some job states were FAILED; the
actual failures were not treated as success. Its acceptance check was corrected to require
nonempty results and terminal completed/explicit-partial processing states. Detailed stage
outcomes remain decisive, never exit code alone.

The second campaign (`outputs/demo_pipeline_validation_02`) completed four jobs, but
San Gabriel's geotechnical primary reader reached its 90-second tiled-worker deadline.
Native evidence and completed tile/seam checkpoints survived; secondary OCR was explicitly
deferred. This motivated one bounded local tile continuation with secondary time reserved,
explicit PARTIAL-job resumption, and a durable cumulative primary-call/pixel admission
ledger. No cloud retry or admission reset was introduced. This campaign is preserved.

## Final real-model API evaluation

Command, with fresh local outputs and the existing isolated weights:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python scripts/validate_demo_pipeline.py \
  --output outputs/demo_pipeline_validation_03 --diagnostic-trace \
  --paddle-cache outputs/demo_pipeline_measurement_01/assets/paddle \
  --doctr-cache outputs/demo_pipeline_measurement_01/assets/doctr
```

The server diagnostic profile invokes bounded OCR on native notes for inspection; those
readings cannot replace reliable native evidence. For each source the script lists and
retrieves the sample, verifies its preview hash, submits one sample-ID-only request,
polls stages, retrieves role-correct results, verifies original-source references, then
repeats submission/GET to check compatible replay without changing inference artifacts.
Gemini remains NOT_AUTHORIZED throughout.

| Sample / role / page | State | Native / Paddle / docTR tokens | v1 FOUND / ABSTAIN | Structural v2 | Job seconds |
|---|---|---:|---:|---:|---:|
| `e2412160` / geotechnical / 14 | COMPLETED | 10 / 16 / 67 | 0 / 6 | UNSUPPORTED | 89.901 |
| `180e834d` / structural / 31 | COMPLETED | 1 / 7 / 72 | 3 / 1 | 2 | 79.107 |
| `53a5739b` / structural / 23 | COMPLETED | 0 / 1 / 18 | 0 / 0 | 1 | 44.037 |
| `1de7ff7c` / geotechnical / 20 | PARTIAL | 3 / 12 / 144 | 3 / 2 | UNSUPPORTED | 153.800 |
| `6740b33b` / structural / 14 | COMPLETED | 1 / 15 / 55 | 2 / 1 | 4 | 67.347 |

Startup admission also replays the existing bounded candidate-selection checks and
independently rerenders the unchanged campaign; that local native/layout validation
may inspect additional authorized candidate pages. Model inference is limited to the
five registered crops.

All five preview hashes and original-source/page/coordinate checks passed. Every job
returned HTTP 200 with actual nonempty results. All five repeated submissions reused
the existing job, GET results were identical, and every saved inference artifact hash
remained unchanged after replay. Original source hashes and citations were checked;
this measures source identity/processing coverage, not truth of all text.

Totals: five selected pages/crops, 15 native block tokens, 51 primary OCR tokens,
356 secondary tokens (422 retained observations including independent hypotheses),
18 v1 records (8 FOUND, 10 ABSTAIN, 0 AMBIGUOUS), 7 structural semantic proposals,
all REVIEW_REQUIRED. There are 67 reader comparison records: 15 KEEP_PRIMARY and
52 REVIEW. Geotechnical semantic v2 remains explicitly unsupported. No Gemini
proposals or new confirmed-evidence file were produced. No cross-document matches
or engineering completeness percentage were calculated.


| Sample suffix | Paddle initialization / returned-worker inference s | docTR initialization / inference s | Paddle / docTR peak RSS KiB |
|---|---:|---:|---:|
| `e2412160` | 5.818 / 49.265 | 8.770 / 12.335 | 2,108,760 / 1,127,412 |
| `180e834d` | 6.156 / 37.927 | 8.591 / 11.959 | 1,915,044 / 1,114,896 |
| `53a5739b` | 6.065 / 1.874 | 8.403 / 16.131 | 975,492 / 1,136,628 |
| `1de7ff7c` | 5.936 / 16.031 | 8.511 / 20.315 | 1,065,540 / 1,316,492 |
| `6740b33b` | 6.082 / 26.786 | 8.630 / 11.036 | 1,527,956 / 1,115,040 |

The complete HTTP smoke test took **517.329 s**, 518.43 s including process startup;
wrapper peak child RSS **2,108,760 KiB**. This is a maximum child/reader measurement,
not the sum of all process RSS. Recorded stage metrics also contain sampled worker-tree
RSS. No concurrent model jobs ran. Fresh isolated readers include initialization;
these figures are not comparable to warm resident-service latency.

The geotechnical paragraph's first primary worker timed out after 90 seconds. The
single continuation initialized a new model, reused completed tiles, and finished its
remaining work in 16.031 s of inference. Its displayed primary initialization/inference
and peak RSS describe the returned continuation worker, not the discarded first
worker or aggregate primary cost. Overall stage history includes the earlier timeout.
Two original tiles plus seam rereads admitted **12 primary calls / 3,541,285 pixels**
cumulatively; the continuation admitted five of those calls / 707,317 pixels. An
interrupted in-flight admission remains consumed, so counts are ADMITTED_UPPER_BOUND,
not an invented exact successful-call count. Existing seam rules returned 12 primary
tokens with `UNRESOLVED_TILE_SEAM`; this remains PARTIAL even after docTR succeeded.
No repeated inference is performed merely to remove that status.

Across five crops there were at most 16 admitted primary calls (including the interrupted
admission), five secondary region calls, and 6,839,526 admitted primary processing
pixels. Secondary processed 5,071,951 crop pixels. These counts exclude the separate
cold/warm probes and historical campaigns, which remain documented separately.
No full-sheet raster or whole-document OCR was performed.


## Actual readings, evidence and independent source review

| Source / exact citation | Observed result | Evidence / uncertainty |
|---|---|---|
| Oaks geo p14, numeric tokens `ocr-0debcc6315c48d146e25`, `ocr-ea55b8982dcfd12e5f17`, sample suffix `908de3265f2e6815e2412160` | Both visible `12` entries retained; label/unit/condition linkage incomplete | Table review records ABSTAIN, `TABLE_LABEL_UNIT_OR_CONDITION_UNRESOLVED`; visible cells are not automatically applicable facts |
| Oaks structural p31, native `ocr-e0584505b75251c2e8ef`; sample `a35daf4bbedcb089180e834d` | Footing embedment raw `1'-0"`, existing v1 normalized 12 in; source qualification includes “whichever is lower” | v1 `evidence-8d5055c4103533ae6a8c` FOUND with REQUIRES_ENGINEERING_REVIEW; no professional approval or geotechnical pairing |
| Oaks structural p23, primary `ocr-f6a65caac0304bbbef67`, bbox `[359.52,370.56,375.12,384.0]`; secondary `ocr-f9455875653efe580700` | Actual visible `4.5%`; both OCR readers propose `5%` | REVIEW / low-confidence critical context. V2 `semantic-d1123a5bae1d6b2e809f9b06` remains REVIEW_REQUIRED; zero v1 FOUND records |
| San Gabriel geo p20, native `ocr-829880dc2b205b0d5adb`, bbox `[108.0200,72.5600,560.6438,86.4200]` | Bearing raw `2,000 psf`, v1 normalized 2000 psf | `evidence-5e5f050ad3c85a16be98` FOUND source-grounded. Native source/quote retains loading/safety/transient context; applicability still requires engineering review |
| San Gabriel geo p20, native `ocr-8d7126191410a3acf6b2` and `ocr-d217c26c72459a3f0898` | Minimum width raw `2 feet` → existing v1 24 in; minimum embedment raw `12 inches` → 12 in | Existing v1 FOUND records, role GEOTECHNICAL, no structural semantic v2 and no automatic matched foundation |
| San Gabriel structural p14, native `ocr-a56a38d6d8452982e5bf`, bbox `[1412.0394,729.5773,1617.1967,872.9772]` | 4500 psi concrete and 95% compaction source-grounded v1; v2 also preserves 60,000 PSI and 0.45 | V1 FOUND software grounding; v2 `semantic-f03b55651a4483e82888532d`, `semantic-252a5bfd0fd34c2a10988e5f`, `semantic-aac96763d53858d2c6fe0500`, `semantic-3952d9fcc76b23d84e80e54e` remain REVIEW_REQUIRED with unresolved applicability |

Coordinates are ROTATED_PAGE_POINTS; full polygons, all token IDs, source hashes,
original roles, primary/secondary hypotheses and model metadata are in the per-sample
JSON. The IDs above supplement the exact registered crop rectangles in the source table.
The structural native note and material blocks span multiple lines; precise raw line
observations remain distinct from their proposed semantic interpretation.

The JSON GET delivery uses `cached: true` for an authenticated saved response. This is
not a claim that the original inference was cached: fresh reader stage execution kinds
and `cached_stages` identify that distinction. Repeated POST/GET does not rerun models.

Inspect original source previews and per-sample JSON locally, including raw primary and
secondary observations, comparisons, context limits, v1 records and structural v2.
Visual-only scalar discovery is not source verification: the reviewed source shows
`4.5%`, while this bounded Paddle run still proposes `5%` at high primary confidence.
DocTR also reads `5%` at 0.949836 confidence. The comparison is lexical AGREEMENT,
but `LOW_CONFIDENCE_CRITICAL_READING` / `REVIEW_LOW_CONFIDENCE_CONTEXT` retains
REVIEW; matching wrong readings are not proof of correctness. The system retains REVIEW,
no confirmed v1 fact, and an explicitly unverified semantic proposal. This is a real
recognition limitation, not corrected engineering information. No live Gemini request
was made to try to repair it.

The earlier Phase 3B Gemini result and its known localization defect remain historical
development evidence. No old visual consent/result was silently reused for this newly
expanded curated crop, and no synthetic result is labelled real-model output.

Independent rerender validation passed for all five crops, including original hash,
rotation, registered anchor geometry, PNG hash and renderer metadata. Original source
previews and primary overlays were inspected for all five; the visual percentage was
also checked against its separate secondary overlay. The diagnostic overlays transform
original PDF polygons back into crop pixels; they never alter authoritative images.

- **PASS — source/raster integrity and bounded geometry:** all five exact crops.
- **PASS — selected legible note/quantity examples:** Oaks p31 and San Gabriel p14/p20,
  as cited above; this is a representative inspection, not a full transcription audit.
- **PASS — conservative table handling:** readable source values stay unresolved where
  current rules do not establish label/unit/condition applicability.
- **FAIL — percentage recognition/full-word localization:** the primary box encloses
  the trailing `5%` while missing the full visible `4.5%`. In-bounds coordinates did not
  prove correct recognition. Independent readers did not cure the error.
- **PARTIAL — tiled paragraph:** remaining seam ambiguity and clipped neighboring
  content are explicit; native evidence is preserved and docTR actually ran.
- **NOT VERIFIED — engineering applicability/completeness:** no professionally verified
  matches, general truth percentages or compliance decisions are claimed.

Local review artifacts (ignored):
`outputs/demo_pipeline_validation_03/reader_source_review.html`, ten independent reader
overlay PNGs, `source_review.json`, `evaluation.json`, and five per-sample result JSONs.
All original crops remain in `outputs/demo_samples_curated_02`; no historical crop or
pilot output was replaced.

## Automated tests and compatibility

Focused command:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest \
  tests.demo_pipeline.test_pipeline -q
```

The new suite contains 66 synthetic tests. A resume assertion initially compared
post-verification annotations across a failed and successful docTR attempt, which are
expected to differ. The corrected regression asserts byte-identical saved raw primary
inference and identical original text, IDs, confidence and polygons, while allowing
independent verification to update review annotations. No existing expectation was changed.
The corrected targeted resume regression passed (1 test, 3.850 seconds). All 66 new
tests then passed as part of the complete 877-test suite below; they were not excluded
or bypassed after the focused assertion was corrected.

Tests cover legacy/curated HTTP compatibility, source/image/config integrity, native and
zero-native-token samples, four rotations, source transforms, existing Paddle payloads,
independent docTR comparison, disagreements/failures/timeouts/missing models, reserved
verification resources, stage progress, cancellation/resume, visible unfinished primary
observations, saved-result/commit recovery, source-role separation, structural v2 and
explicit geotechnical absence, normalized visual proposals, malformed/fabricated references,
cloud denial, consumed/stale admission, cross-job admission preservation, no network,
HMAC tampering, bounded original tile/seam resumption and configuration rejection.
All fixtures are synthetic; private engineering documents are not committed to tests.

Final complete suite: **877 passed in 285.887 seconds**, no failures or skips; wrapper wall time
287.83 s, peak RSS 454,956 KiB. This comprises the original 811 tests plus 66 new
orchestration regressions. Final log: `/tmp/trace_c_milestone_b_final.log`.
No existing source/test/dependency/reference file was modified. Existing structural,
paired, geotechnical, provider, checkpoint, v1 and Phase 4 regression behavior remains
covered by the original suite. No new confirmed-evidence file or engineering approval
path was introduced.

## What still requires separate live approval

Live Gemini evaluation is **NOT RUN and NOT AUTHORIZED** for this milestone.
A future pilot needs owner review of:

1. Exact original document identity/SHA-256, source role and page.
2. The registered rectangle, actual preview, PNG SHA-256/dimensions and new role-bound
   selection identity. The expanded curated crop is not the historical Phase 3 crop.
3. Intended provider/model, normalized-coordinate contract, one bounded PNG, requested
   task and exact transmitted scope; no PDF or extra source text is automatically sent.
4. Suitability of this actual content for the applicable free-tier data-use terms.
5. New exact cloud consent, expiry, operator confirmation, one-request/zero-retry budget,
   durable pilot identity and preserved workspace-level admission directory.
6. Explicit enabling of the separately reviewed provider process after approval. An API
   key, model configuration, local OCR approval or HTTP extraction click alone is insufficient.

No paid fallback, automatic model switching, SDK metadata request or provider performance
claim is implied. Expired, denied, exhausted or mismatched consent must remain an explicit
unavailable stage. No refresh or new job is allowed to reset an admission.

## Limitations and frontend readiness

**CONDITIONAL GO for owner review and a subsequent localhost frontend milestone.**
The single-action backend, five-source admission, native/Paddle/docTR processing,
role-correct outputs, structural v2, mocked exact-consent visual boundary, progress,
partial results and compatible replay have been exercised. A live Gemini demo remains
unapproved/unvalidated here. The percentage recognition and paragraph seam defects are
still real limitations. Fresh sample jobs take roughly 44–154 seconds each in this
measurement; a smooth demonstration needs explicit progress and honest cached-versus-fresh
labels. Nothing in these results establishes production engineering readiness.

Before a live demonstration, separately approve and test exact real source/crop consent
through the new role-correct provider boundary. Before claiming OCR completion on the
paragraph, investigate the existing unresolved seam with bounded source review; do not
hide it or weaken thresholds. Never display `5%` as a confirmed replacement for `4.5%`.
Resident model optimization and broader OCR scheduling are outside this milestone.

The existing structural semantic parser splits the compound feet/inches notation in
Oaks' foundation note into separate proposals, explicitly marked
`COMPOUND_QUANTITY_UNRESOLVED`. It must not be presented as one verified normalized
quantity. This limitation was observed, not repaired by changing extraction rules.

Partial context and raster-edge fragments remain excluded/unresolved. Table geometry
and successful OCR do not establish cell/unit/footnote applicability. Native block
citations can span multiple statements. Geotechnical general note assembly/open-world
semantic v2 is unsupported. Caches are conservative and job-scoped; there is no resident
model pool or global cross-profile inference-cache optimization. Linux subprocess/RSS
supervision is not a hostile-code sandbox, authentication service or multi-tenant deployment.
The service remains localhost-only with narrow Next.js development CORS.

No Next.js implementation, source/reference alteration, automatic push/merge, Phase 5
benchmark work, new matching engine or cloud transmission occurred. Owner review is
required before the next milestone or any live provider pilot.
