# System testing findings — 6 October 2026

Status: **INITIAL AGGRESSIVE CAMPAIGN CONCLUDED; readiness gates NOT MET**.
This is not completion of the entire testing plan or production validation. It
records current-engine testing, not a VLM or compliance implementation.

Follow-up: ST-001, ST-005, ST-002 and the explicit-text ST-003 cases were subsequently
fixed and regression-tested on 6 October. ST-004 subsequently gained source-cited
context preservation with governing applicability explicitly unresolved.
ST-006 subsequently gained scoped page/secondary-region checkpoints, and the
separate docTR negative-stride failure was reproduced and fixed. Full-run and
independent accuracy gates remain unmet; follow the fix log for current limitations.
The historical results below describe the pre-fix campaign. See the
[reliability fix log](reliability_fix_log.md) for verification and remaining issues.

## Reproducibility and scope

- Tested engine commit: `18606c16b8c28a37ba2b366247561357af0258ae`.
- Working repository: `/mnt/data2/Documents/FYP/TRACE-C`.
- Current campaign: `outputs/system_testing/run_002/` (Git-ignored).
- `run_001/` preserves the earlier user-interrupted attempt; it is not a completed
  accuracy evaluation. Restarted runs use fresh destinations, not overwrite.
- Python 3.12.3; PyMuPDF 1.28.2; PaddleOCR 3.7.0; PaddlePaddle 3.3.1; PaddleX
  3.7.2; docTR 1.1.0; torch 2.8.0+cpu; torchvision 0.23.0+cpu; four logical CPUs.
- `environment.json` records source-code hashes and versions. Original pair and
  benchmark/reference hashes are in `source_reference_hashes.sha256`.
- No engine code, model configuration, confidence threshold, dependency, or
  benchmark reference was changed. No VLM/cloud calls or dependency installs.
- Both original pairs are in scope: San Gabriel (76 geotechnical + 89 drawing
  pages) and Oaks (111 geotechnical + 44 drawing pages). Oaks is an exposed
  regression project, not a new blind test.
- Expensive runs overlap on this CPU; measured wall time includes contention and
  must not be presented as isolated backend throughput.

## Completed mechanics and safety checks

| Check | Observed result | Meaning |
| --- | --- | --- |
| Full controlled suite | 220/220 passed; 8.623 seconds test time | Mechanics, not real-report accuracy |
| Installed dependency consistency | `pip check`: no broken requirements | Missing optional executable/model coverage remains separate |
| Real benchmark validator | 14 pages, 331 native annotations, no errors/warnings | Source/reference integrity passes |
| Folder fallback | Both folders classified; ambiguity refused | No silent report-version selection |
| Same source for both roles | Exit 1, rejected | Pair guard passes |
| Legacy and integrated OCR together | Exit 1, rejected | Configuration guard passes |
| Evidence extraction without integrated OCR | Exit 1, rejected | Token-citation prerequisite enforced |
| Structural page selector 999 | Exit 1, rejected | Page-range guard passes |
| Oaks evidence without explicit source authorization | Exit 1, rejected | Held-out source protection retained |
| Oaks impossible render budget | Exit 1 in strict mode; complete error artifacts retained | Failure isolation passes in this test |
| Original San Gabriel evidence validation | Passed | Historical integrity/literal grounding only |
| Repeated Oaks evidence extraction | Evidence and review JSONL byte-identical | Deterministic downstream extraction |
| Ten in-memory attacks on a real bearing record | All rejected | Invented values/units/quotes/qualifiers, changed polygon/confidence/token, unresolved OCR states rejected |
| Ten extended citation metadata attacks | All accepted by literal checker | **Validation gap**, described below |
| Full validator on a forged citation-version fixture | Exit 0, `valid: true` | **Validation gap reproduced end to end** |
| Same render limit, fresh versus cached raster | Fresh rejected, cached accepted | **Cache-dependent budget gap**, ST-005 |

San Gabriel classification found four geotechnical and three drawing-set candidates;
Oaks found one geotechnical and two drawing-set candidates, plus one duplicate PDF.
These include addenda/alternate drawing sets, so refusing automatic pair resolution
is expected safe behavior. Testing uses the existing explicitly confirmed pairs.

The impossible-budget Oaks run deliberately uses `--ocr-page structural:20`,
`--ocr-max-pixels 1`, `--ocr-allow-holdout`, `--extract-evidence`, and `--strict`.
It preserves all 155 page identities: 145 SUCCEEDED, nine REVIEW_REQUIRED, one FAILED.
The failed page records `77,760,000 > 1` pixels. It loads no OCR model and reads no
OCR-only drawing page. This is not a normal-resolution OCR success or full coverage.

That run produces 677 evidence records: 155 FOUND and 522 ABSTAIN. The FOUND set
contains 126 references, 27 numeric/category observations, and two quoted notes.
Its validator passes and explicitly reports `accuracy_measured: false`. Repeated
extraction uses unchanged Module 8 observations; it is not repeated OCR inference.

## New findings from adversarial testing and direct source inspection

### ST-001 — Citation metadata is not fully validated (high priority)

The literal checker rejects altered polygon, recognition confidence, engine name,
text spans, value/unit/qualifier, and unsafe token status. However, it does not compare
all the additional citation metadata against the actual source token.

In-memory mutations of `source`, `engine_version`, `model_name`, `model_version`,
`region_id`, `line_id`, `tile_id`, `table_id`, `table_row_index`, and
`table_column_index` were individually accepted on real Oaks bearing record
`evidence-e6c6c6efa3df36fd74d2`.

For an end-to-end reproduction, the isolated test fixture
`adversarial_only_forged_metadata/` copies one real statement, changes its citation
engine version to `INTENTIONALLY_FORGED_TEST_ONLY`, and recomputes that test copy's
output hashes/counts. The existing validator still reports `valid: true`:

```bash
projenv/bin/python -m src.evidence.validate_evidence \
  outputs/system_testing/run_002/adversarial_only_forged_metadata
```

See `extended_citation_attack_checks.json` and `forged_metadata_validator.log`.
The fixture is intentionally corrupted validation-test data, NOT genuine evidence,
an accuracy reference, or a production output. Original outputs/PDFs are untouched.
This demonstrates that validation plus consistent output hashes does not guarantee
all citation provenance fields are truthful. Proposed next work: validate every
copied provenance/association field against authoritative tokens and require the
citation token identities to agree with the evidence's declared source identities.
No fix was implemented during this campaign.

### ST-002 — Approximation and laboratory context are lost in normalized claims

Directly inspected real source renders show:

- San Gabriel geotechnical PDF page 8 describes a laboratory sample remolded to
  **approximately 90%** of maximum dry density.
- Oaks geotechnical PDF pages 79, 80, and 108 describe shear-test specimens
  remolded to **approximately 90% relative compaction**.

The current extractor emits these as FOUND compaction observations with `value: "90"`,
`qualifier: null`, and `comparison_ready: true`. The literal text and full context
remain cited, but approximation is absent from the normalized qualifier, and the
schema does not distinguish laboratory preparation from a construction requirement.
The four examples are not evidence that a project specifies exactly 90% compaction.

This is a context/qualifier risk, not invented digits or an OCR reading failure.
`comparison_ready` currently means a grounded quantity can be considered by a
professional, not automatic applicability; nevertheless downstream code must not
treat these observations as construction requirements. Proposed next work: preserve
approximation and identify/exclude non-design test context from automatic comparison.

These are agent source spot-checks, not an independently reviewed/exhaustive truth
corpus. No precision/recall percentage is derived from them.

### ST-003 — Readable footing recommendations are missed

San Gabriel geotechnical PDF page 20 visibly specifies a minimum 12-inch embedment
and a minimum 2-foot width for isolated pad foundations. Neither is FOUND in the
existing normalized evidence. Running the current rules on the real native block
also returns no embedment/width observation.

The relevant wording includes `foundations should be embedded`, whereas the rule
supports a narrower `footing ... shall/must ...` grammar. Native text is split across
blocks; parts of the qualifier/value/subject can therefore be separated. The width
statement shares the preceding foundation subject rather than repeating the exact
supported label. This is an extraction/association coverage gap; broad keyword
retrieval alone does not solve it. Unsafe arbitrary cross-block joining is not a fix.

Proposed next work: source-backed additional explicit grammar with controlled
block/line context, retaining abstention for genuinely unclear associations. Do not
interpret the two spotted misses as an exhaustively measured recall score.

### ST-004 — Bearing criteria retain text but not resolved applicability

Oaks geotechnical PDF page 14 contains an allowable 4,000-psf statement, while page
53 contains a 3,000-psf statement. Their surrounding text includes footing size,
increments, and caps; the extractor preserves these passages but does not resolve
internal report sections/versions or encode all applicability conditions.

San Gabriel likewise contains separate 1,500/2,000-psf statements. Different values
are not automatically errors or contradictions. Do not choose the largest value,
merge them into one project-wide number, or make an automatic compliance decision.
Before future comparison, source section/date and applicable foundation conditions
need explicit treatment. This is a documented interpretation limitation.

### ST-005 — Cached renders bypass the current pixel budget (high priority)

For the same real San Gabriel PDF page 2 and `RenderConfig(max_pixel_count=1)`:

- a fresh cache rejects the 2,550 × 3,300 raster (`8,415,000 > 1`);
- the existing integration render cache returns `cache_hit: true` and accepts all
  8,415,000 pixels instead of rejecting the request.

`render_pdf_page()` returns a validated cache hit before reaching the pixel-budget
check. A San Gabriel integrated guard test consequently initialized PaddleOCR
despite `--ocr-max-pixels 1`; it was stopped with SIGINT after identifying the bug
(exit 130). Its partial files remain in `san_gabriel_budget_guard/`.

No cached image was corrupted: its hashes were valid. The issue is that an explicit
resource cap behaves differently for cached and uncached pages and can still launch
large-image OCR. Proposed next work: define/enforce the cap consistently on cached
rasters before downstream allocation/inference, with a warm-cache regression test.
This does not claim that every cached image causes out-of-memory failure.

## Real OCR and large-sheet execution

| Run | Outcome | Coverage and resource interpretation |
| --- | --- | --- |
| `san_gabriel_full/` | Exit 124 at the 900-second timeout; 15:02 wall time | Primary OCR completed geotechnical pages 2/3/29 with 39/110/31 tokens; stopped during docTR on page 3; no final common artifacts/evidence/summary |
| `oaks_bounded/` | Execution session terminated, exit 143 | Selected geotechnical page 42; no completed primary checkpoint or final artifacts; no accuracy/completion credit |
| `oaks_structural20_selected_tile` | Exit 0; 163.86 seconds measured inference | One of 24 tiles, 30 primary tokens; not full-sheet extraction or normalized evidence |
| `oaks_budget_guard/` | Expected strict-mode exit 1; 29.25 seconds | Complete error/status/native-evidence artifacts, not OCR success |
| `san_gabriel_budget_guard/` | Manually stopped, exit 130 | Demonstrates warm-cache budget bypass; incomplete, not an expected clean budget refusal |

The Oaks bounded command requested a 600-second outer budget, but its log does not
contain a completed timing footer. Record the observed termination rather than
inventing an exact duration or attributing it to an OCR backend exception. No orphaned
campaign inference jobs remain after cleanup.

San Gabriel's primary artifacts and 40 region records survive (13/9/18 regions on
pages 2/3/29). Its interruption occurred in docTR convolution, not a completed
negative-stride error report. Peak process RSS was 7,139,780 KiB (about 6.81 GiB).
The selected Oaks tile process peaked at 4,020,760 KiB (about 3.83 GiB). These include
models/runtime and are not per-backend incremental memory figures.

### ST-006 — Long-run completion/restart is an operational limitation

Primary per-page checkpoints survive the San Gabriel timeout, but secondary results
and common artifacts are published after their stage/run completes. An interruption
can therefore leave substantial completed reading work without a consumable Module 9
input or final page accounting. Cache reuse does not resume completed inference.
Do not count those partial directories as valid end-to-end runs. Proposed next work:
explicit bounded processing, persistent progress/failure records, and reliable resume
or incremental publication. These are future changes, not implemented fixes here.

The short budgets were safety bounds for this first campaign, not benchmark accuracy
thresholds. A timeout under CPU contention does not prove a longer isolated run would
fail. Longer full-sheet/full-project runs remain pending; no full Oaks run completed.

Oaks page 20 has no native text and a 270-degree PDF rotation. Rendering at 300 DPI
produces 10,800 × 7,200 pixels. Default tiling creates 24 tiles; a second pass verifies
24/24 cached tile hashes. Native text absence is not a blank page: direct visual
inspection confirms readable drawing/title text. The selected tile is row 3, column
5, `tile-b3ae4825bd34c5a0f6f49062`. One tile cannot establish whole-sheet extraction
or drawing-dimension reasoning. The eight OCR-only Oaks sheets remain without
independently reviewed transcription references.

The selected tile's 30 tokens retain original-page polygons (all within bounds),
real scores, engine identity, model hashes, and tile identity. It reads the visually
inspected `C-1.00`, `04/27/23`, `K.H.`, and other title text; it also emits uncertain
stamp/signature fragments such as `whuiu`. A readable sheet label does not validate
every word. This primary-only diagnostic creates no normalized accepted evidence;
no secondary agreement or transcription accuracy percentage is claimed. Its actual
Paddle model hashes equal the prior frozen holdout model hashes.

## Historical evaluation checks, not new accuracy measurements

The prior Module 10 development/holdout policies still match current OCR/evaluation
code and benchmark references. Completed-report hashes, case/token hashes, and the
copied holdout freeze revalidate. Backend metrics recomputed from the saved cases
equal both stored reports exactly. Existing mismatch/docTR failure evidence is
therefore retained; it was not replaced by this campaign's mechanics successes.

Those original runs remain **prelocalized native-control diagnostics**, not full-page
or engineering-evidence accuracy. See `ocr_evaluation_findings.md` for their rates.
No calibration threshold or production policy changed.

## Remaining gates and decision

| Gate | Current result |
| --- | --- |
| Controlled mechanics | PASS, 220 tests |
| Pair/reference/source integrity | PASS for checked inputs |
| Deliberate page failure visibility/isolation | PASS in Oaks budget test |
| All citation metadata trustworthy after validation | FAIL — ST-001 |
| Consistent render budget on fresh/warm caches | FAIL — ST-005 |
| Normalized approximation/context suitable for automatic comparison | NOT MET — ST-002/ST-004 |
| Broad supported evidence recall | NOT MEASURED; actual misses documented in ST-003 |
| Full-project OCR completion and coverage | NOT MET in this campaign — ST-006; partial attempts retained |
| Independent critical accuracy/precision/recall/calibration | NOT MEASURED / NOT MET |
| Fresh blind generalization | NOT MEASURED; new untouched project needed |
| Production/Module 10 completion | NOT MET |
| VLM pilot | Not started; candidate-region readiness must be assessed separately |

Full-page transcription/detection scoring is not implemented by the current bounded
control evaluator. Real PP-Structure table-model weights are not cached locally;
real table inference remains unverified. Tesseract is unavailable. The known docTR
negative-stride error remains unresolved. No absent backend/reference is scored as
success, and no engine output is copied into an `INDEPENDENT_REVIEWED` reference.

Priority after testing: close provenance validation first, then approximation and
context handling, source-backed grammar misses, runtime/restart reliability, and
independent scored references. Changes require separate authorization and regression
checks. Do not relax the original 100% accepted-critical/99% precision/98% recall
targets to call the engine complete.
