# TRACE-C system testing plan

Prepared: 6 October 2026. Status: **EXECUTED IN PART — readiness gates NOT MET**.

The user authorized aggressive testing after this plan was written. The initial
campaign is recorded in [6 October findings](system_testing_findings_2026_10_06.md).
It ran the suite, source/reference checks, folder ambiguity checks, real-source
spot audits, deterministic extraction, adversarial citation checks, and bounded
OCR/resource tests on San Gabriel and Oaks. It uncovered two validation/resource
gaps plus extraction/context and runtime limitations. It did not complete full
accuracy validation or start VLM development.

Post-hardening validation was authorized on 8 October. Follow
[the current validation record](system_validation_2026_10_08.md) for rerun outcomes;
the earlier campaign below remains historical. The newly prepared `test_data` must
remain untouched until the San Gabriel/Oaks checks are completed and its fresh blind
test is separately authorized. No inference output becomes independent QA truth.

The subsequent authorized [full San Gabriel pair test](san_gabriel_full_validation_2026_10_08.md)
completed all 165 pages using automatic native/OCR selection in approximately
14 minutes 31 seconds. It passed integrity and nine selected source-value checks,
but retains OCR reading errors and incomplete bearing context. Oaks full-project
testing and independent evidence accuracy remain pending; these spot checks are not
blind or exhaustive references. No VLM development or `test_data` inspection began.

The subsequent [forced structural capability test](structural_ocr_capability_2026_10_08.md)
completed S0.01/page 49 at 300 DPI in about 79 minutes. It reveals mixed native/raster
bypass and tile-fragment/region-localization gaps; final sheet PARTIAL, 25 evidence
abstentions, no accepted sheet evidence. This is diagnostic one-sheet coverage,
not full structural-set validation or independent accuracy. The report saves the
next priorities; testing did not implement those fixes.

## Purpose and boundaries

On 9 October the user authorized **Oaks-only** testing of the five structural
reliability changes, with a **45-minute cap** on the full-project attempt, and
explicitly declined switching to focused structural OCR mid-run. Follow the
[Oaks improved-engine validation record](oaks_improved_validation_2026_10_09.md)
for measured outcomes and remaining gates. This does not authorize code fixes,
San Gabriel reruns, threshold tuning, VLM work or inspection of `test_data`.

Test whether the current document-reading and evidence-extraction engine reads the
reports correctly, keeps trustworthy citations, and exposes uncertainty safely.
This is software QA, not re-approval of the engineering design.

Production input remains exactly one confirmed geotechnical report and one
structural report for the same project. Folder classification is only a fallback.
QA reference files are development test assets, not extra production inputs or a
requirement for government users to label documents.

This plan does not authorize VLM development, compliance checking, dependency
installation, cloud calls, threshold changes, or implementation of missing testing
tools. Record missing capabilities as blockers; obtain direction before development.
Follow the original acceptance gates in `ocr_development_plan.md`, not weaker
targets introduced to make results pass.

## Starting point

- Modules 1–9 are implemented within their documented limits.
- Module 10 tooling exists, but its accuracy/calibration completion gates are unmet.
- The last recorded suite passed 220 controlled tests; rerun to establish the current
  baseline rather than assuming that count still applies.
- Existing OCR measurements cover prelocalized native-text control crops. They do
  not establish full-page detection, scanned-page accuracy, or evidence accuracy.
- Ten OCR-only benchmark challenges lack verified transcriptions. Independent
  engineering evidence references are also absent.
- Known problems include a docTR negative-stride runtime failure, large-crop budget
  omissions, high-confidence reading mismatches, and unavailable local Tesseract.
- Oaks has already been evaluated under frozen settings. It is exposed and can be
  used for regression, not a fresh blind generalization claim.

See `ocr_evaluation_findings.md` for the recorded results. Preserve previous runs.

## Test order

### 1. Record a reproducible baseline

Before running inference, record the Git commit, dirty-worktree state, Python and
backend versions, available model caches/weight hashes, CPU/GPU, memory, source PDF
hashes, confirmed document roles, and benchmark hashes. Confirm source paths exist.
Do not silently substitute models or install an unavailable backend.

Run from the repository root:

```bash
git status --short
projenv/bin/python -m unittest discover -s tests -v
```

Save command, exit status, test count, failures, and elapsed time in a fresh local
test-run folder. Controlled/artificial fixtures test mechanics only; never count
them as evidence extracted from real reports.

Gate: all relevant mechanics tests pass, or failures are documented before real
accuracy claims. No code fixes are implied by running these checks.

### 2. Confirm input selection and benchmark integrity

Check the explicit two-report route and the existing folder-classification fallback.
For San Gabriel, compare the fallback's selections with the confirmed pair. Report
ambiguity or incorrect selection; do not silently pick another report/version.
Use existing controlled tests for missing/duplicate roles, identical PDFs, multiple
versions, source/output overlap, and held-out source protection.

Validate the existing real-document benchmark, writing its report outside the
versioned benchmark directory:

```bash
projenv/bin/python -m src.ocr.validate_benchmark \
  --benchmark benchmarks/ocr \
  --workspace . \
  --report outputs/system_testing/run_001/benchmark_validation.json \
  --require-ready
```

Create the fresh parent output directory first. Gate: roles, hashes, page counts,
splits, rotations, and reference polygons validate. Benchmark readiness is not OCR
accuracy. Do not rebuild references from extractor predictions.

### 3. Prepare known answers from real source pages

Before scoring new results, select and record development pages covering native
text, scanned/outlined text, structural notes, a dense/large sheet, a schedule,
rotated text if present, and a geotechnical table/boring log if present. Mark absent
categories as unavailable rather than inventing examples. Include difficult pages,
not only pages that already look successful. Freeze selection before inference.

Build two separate QA sets through direct inspection of the original PDF/render:

1. **Reading references:** exact visible text and its page coordinates, including
   digits, decimal points, units, primes, bar marks, and qualifiers. Reliable native
   PDF text can provide controls, but visually check it against the rendered page.
   For OCR-only pages, independently transcribe what is actually visible.
2. **Evidence references:** every occurrence of the included supported evidence
   families within declared page scopes, with value/unit/qualifier, role, source
   quote, and polygon. Do not select only successful positive predictions.

A teammate should independently check the reference against the source; use a
domain professional for engineering meaning the developers cannot establish.
Record reviewer, date, source hash, reference version, and unresolved disagreements.
Do not call a reference independently reviewed until that check actually happens.
Unclear source text stays unresolved, with unscored coverage reported separately.

Store approved real-document QA metadata under `benchmarks/ocr/` or
`benchmarks/evidence/`, separated from `tests/fixtures/`. Never copy model output
as truth, fabricate source statements, or add synthetic material to these datasets.

Gate: reference quality and scope are explicit. Without known answers, report
accuracy as **not measured**, not passed. Full-page reference/scoring support is
not yet complete; its missing tooling is a separate blocker, not permission to build.

### 4. Run bounded end-to-end San Gabriel checks

Start with the documented small run to check integration and runtime:

```bash
projenv/bin/python -m src.pipeline.run_pipeline \
  --geotechnical "data/san_gabriel/Specs/EXHIBIT D SGRCG-geotech-rpt.pdf" \
  --structural "data/san_gabriel/Plans/EXHIBIT B 2026-May-06_SGRCG Compiled Bid Dwgs.pdf" \
  --project-id san_gabriel \
  --output outputs/system_testing/run_001/san_gabriel_bounded \
  --ocr-engine paddle \
  --ocr-page geotechnical:3 \
  --extract-evidence
```

Then run the preselected structural/scanned development pages using repeated
`--ocr-page role:N` selectors in a fresh directory. Include a separate
`--ocr-tables` run for an appropriate real schedule to exercise optional table
processing. Record every configuration difference; do not merge different settings
into a single accuracy score. Existing README sections describe all supported flags.

Inspect pair manifest, page inventory, tokens, candidates, review queue, normalized
evidence, comparison inventory, and summaries. Check native bypass, OCR routing,
render/crop transforms, tiling seams and duplicate removal, region/table identities,
secondary readings, and page/sheet provenance against real source images.

Explicit selectors force/bound OCR. Unselected OCR-required pages remain unresolved:
this run is not full-project coverage even though reliable native pages are read.
Gate: selected stages execute or fail visibly, citations point to the source, and
unread/failed pages cannot masquerade as successful extraction.

### 5. Check integrity separately from accuracy

Validate each evidence run, for example:

```bash
projenv/bin/python -m src.evidence.validate_evidence \
  outputs/system_testing/run_001/san_gabriel_bounded/normalized_evidence
```

Verify original hashes, consumed/output hashes, token IDs, roles, pages, polygons,
literal spans, exact conversions, summary counts, and unresolved-review membership.
Check that REVIEW/ABSTAIN/UNCHECKED readings are never promoted into FOUND evidence.
Repeat deterministic evidence extraction from unchanged artifacts into a fresh
destination and compare outputs. OCR repeatability is checked separately; document
any runtime/model variability rather than assuming byte-identical inference.

Gate: provenance and deterministic-grounding checks pass. This does not prove that
the source was read correctly or that a drawing relationship is correct.

### 6. Measure reading and evidence accuracy

For the existing bounded native-control diagnostic, run:

```bash
projenv/bin/python -m src.evaluation.run_evaluation \
  --phase DEVELOPMENT \
  --output outputs/system_testing/run_001/development_controls
```

Report character/word errors and exact numbers, units, symbols, and qualifiers with
their denominators. Keep failures, empty readings, unavailable engines, budget
omissions, and unscored pages visible. TOC/crop-target errors must not be presented
as engineering-quantity accuracy. This CLI currently scores localized controls,
not the whole-page OCR-only testing proposed in Step 3.

Once genuinely reviewed evidence references exist, use the existing evaluator:

```bash
projenv/bin/python -m src.evidence.evaluate_evidence \
  --references benchmarks/evidence/reviewed_reference.json \
  --evidence-run outputs/system_testing/run_001/san_gabriel_bounded/normalized_evidence \
  --output outputs/system_testing/run_001/evidence_metrics.json
```

The reference file is currently absent: this command is conditional, not runnable
until Step 3 is complete. Follow the exact schema documented in README Section 15.
Choose reviewed scopes matching the evaluated run and state bounded coverage.
Measure precision (accepted claims that are correct) and recall (known evidence
that was found). Missing/abstained known supported evidence counts as a miss;
duplicates count as false positives. Report per-family counts, not only an average.

Inspect unsupported spatial cases separately: unlabelled footing dimensions,
feet/inch compound notation, unclear callouts, and dimension-to-object associations
must remain unresolved under the current engine. Their safe rejection is not
successful extraction. Record them as future VLM requirements, not ordinary OCR
failures or supported-family successes.

Gate: accuracy is independently measured within stated scopes. Source agreement
and model confidence alone cannot establish correctness.

### 7. Test full-project coverage and robustness

After bounded runs establish practical resource use, run the confirmed San Gabriel
pair in a new destination **without `--ocr-page`**. Agree a runtime/resource budget
before this expensive CPU run. Use the same chosen production configuration;
do not silently lower resolution or disable a failing stage to declare success.

Account for every original page as native-read, OCR-read, review-required, failed,
or explicitly skipped. Inspect tile coverage, table-cell associations, duplicate
evidence, runtime, peak memory, and source citations. Audit against the reviewed
page scopes; unreviewed pages have coverage/status counts, not accuracy scores.

Use existing controlled tests for malformed/missing artifacts, changed source
hashes, unsafe output paths, unavailable backend, conflicting/low-confidence
readings, and budget guards. Real inference must separately establish backend
behavior. Interrupted runs are incomplete; preserve partial output and restart
fresh. Confirm one page failure does not erase successful pages and every failure
appears in the summaries/review artifacts.

Gate: no silently dropped pages, errors, conflicts, or stale outputs. Known docTR
failures and unavailable Tesseract remain open unless separately resolved and
validated; this testing plan does not authorize their fixes/installations.

### 8. Separate regression from blind testing

Recheck saved Oaks measurements and, when explicitly scheduled, rerun Oaks only as
an **exposed-project regression test**. Protected entry points still require their
documented explicit holdout authorization flags; do not bypass those safeguards.
Do not tune thresholds on Oaks or describe this rerun as unseen validation.

For a fresh blind test, obtain a new untouched confirmed project pair. Choose and
independently review its test scopes without using them for development. Freeze
code, settings, models, selection rules, and acceptance criteria before inference.
Do not assume the current evaluator can automatically register a new project: its
benchmark/split integration needs verification and may require separately approved
work. Never overwrite the historical benchmark/freeze merely to admit a new project.

Gate: any generalization claim identifies a genuinely unseen project and its scored
coverage. Improvements after viewing that project require another untouched test.

## Acceptance and the decision before VLM work

The original completion targets remain:

- 100% exact values, units, and qualifiers for accepted critical holdout evidence.
- No silently accepted critical OCR disagreements.
- At least 99% precision for automatically accepted evidence candidates.
- At least 98% recall for labeled critical evidence, with misses kept reviewable.

Report sample counts, coverage, and statistical limitations alongside these targets.
An observed percentage on a tiny/correlated sample is not a general guarantee.
Missing references or inadequate calibration support mean **NOT MEASURED / NOT MET**;
never reduce thresholds or exclude failures to claim completion.

End testing with two distinct decisions:

1. **Production/full Module 10 readiness:** requires the original gates and sufficient
   independent coverage/calibration. A successful narrow test cannot establish this.
2. **Readiness for a bounded VLM experiment:** requires a selected region with checked
   OCR text/coordinates, safe uncertainty handling, and trustworthy artifacts. This
   may be feasible while wider accuracy gates remain open, but is not deployment
   approval. User authorization is required before developing or running that pilot.

## Saved results and handoff

Use fresh `outputs/system_testing/run_<id>/` directories for large/private artifacts
and logs; these remain Git-ignored. Never overwrite the earlier Module 10 runs.
Save a concise findings document under `docs/instructions/` containing:

- commit/environment/source/reference/configuration identifiers;
- commands, exit statuses, runtime/resource use, and test-suite results;
- planned versus attempted/scored/unscored page and evidence counts;
- per-role/per-family scores with explicit denominators and scope limits;
- false positives, misses, conflicts, abstentions, and crashes with source citations;
- gate-by-gate PASS / FAIL / NOT MEASURED decisions;
- prioritized fixes or missing QA assets, and the separate VLM-pilot decision.

Track each failure by ID, source/page/region, expected versus actual behavior,
severity, reproduction command, and status. A false accepted value/unit/association,
wrong citation, silent source mutation, or hidden failure blocks a readiness claim.
Unsupported but clearly abstained cases remain documented coverage limitations.

If fixes are later authorized, add regression tests, update README/findings, commit
locally without pushing, and rerun the affected checks. A changed OCR/evaluation
configuration invalidates its old freeze; retain it as historical evidence.

## Execution checkpoint — 6 October 2026

- Steps 1–2: completed current-suite/source/reference checks and both folder
  classifications; ambiguous folder pairs safely refused.
- Step 3: agent source spot-checks performed; independent exhaustive references
  remain pending. No unreviewed examples were promoted to QA truth.
- Steps 4–5: real OCR/native-output and adversarial checks performed in part. Oaks
  deliberate failure artifacts and deterministic evidence validate, but extended
  citation metadata attacks expose a validator gap. Cached render budgets also
  behave inconsistently. Full automatic San Gabriel and bounded Oaks TOC runs did
  not complete; a selected Oaks drawing tile completed, not the entire sheet.
- Step 6: prior frozen diagnostic hashes/metrics rechecked, not newly rerun as an
  accuracy campaign. Independent full-page/evidence scoring remains pending.
- Step 7: attempted full automatic San Gabriel processing hit the 15-minute outer
  test budget during secondary OCR. Partial checkpoints preserved. Full-project
  completion, reliable restart, and full Oaks coverage remain pending.
- Step 8: Oaks used only as exposed-project regression; a fresh blind project has
  not been supplied.

The initial campaign is concluded with readiness gates NOT MET; the broader plan
remains incomplete. Fixes, new evaluation tooling, independent reference review,
and longer full-project runs are separate next actions. Update this checkpoint
after subsequent authorized testing; never convert partial runs into passed gates.
