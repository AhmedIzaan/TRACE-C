# TRACE-C OCR benchmark

This directory is the reproducible Module 2 OCR-quality benchmark. It evaluates OCR
mechanics; it does not decide whether an engineering design complies with a
geotechnical recommendation.

The benchmark is built only from confirmed project pairs:

- exactly one geotechnical report; and
- exactly one structural report or drawing set.

Source PDFs remain under `data/`; they are never copied into this directory.

## Files

- `benchmark_manifest.jsonl`: machine-readable page selection and provenance.
- `benchmark_manifest.csv`: review-friendly equivalent.
- `benchmark_summary.json`: counts by project, split, role, and document type.
- `ocr_reference.jsonl`: deterministic reference records.
- `synthetic_cases.jsonl`: controlled engineering strings with known numbers/units.
- `validation_report.json`: result of the strict Module 2 readiness gate.

## Reference policy

`NATIVE_TEXT_CONTROL` pages use reliable embedded PDF text as an automatic reference.
Each reference contains normalized text and a polygon in rotated page-point
coordinates. These pages will be rendered and passed through OCR in Module 3+, allowing
OCR output to be compared with known PDF text without engineering labeling.

`OCR_REQUIRED` pages are `UNSCORED_CHALLENGE` pages. They preserve difficult
image-only or outlined-text inputs for later OCR experiments, but the benchmark never
pretends their unknown transcription is truth.

`synthetic_cases.jsonl` supplies exact strings for critical notation including
bearing pressure, reinforcement spacing, concrete strength, elevations, compaction,
site class, seismic values, dimensions, groundwater, and lateral pressure. Module 3
will render these cases deterministically.

Engineering evidence correctness is evaluated later, after OCR, candidate retrieval,
and semantic extraction exist. It is not mixed into this OCR benchmark.

## Project-level split

The whole San Gabriel pair is development data. The whole Oaks pair is holdout data.
No PDF or page from one project crosses the split.

Do not tune OCR behavior against Oaks holdout results.

## Rebuild

First generate the confirmed pair pipeline outputs, then run:

```bash
projenv/bin/python -m src.ocr.build_benchmark \
  --pipeline-output outputs/san_gabriel_pair \
  --pipeline-output outputs/oaks_pair \
  --holdout-project oaks_stairway_overlook_project \
  --output benchmarks/ocr \
  --overwrite
```

The builder refuses pipeline outputs without `document_pair_manifest.json`.

## Verify

```bash
projenv/bin/python -m src.ocr.validate_benchmark \
  --benchmark benchmarks/ocr \
  --workspace . \
  --report benchmarks/ocr/validation_report.json \
  --require-ready
```

Exit codes:

- `0`: benchmark is structurally valid and ready for Module 3;
- `1`: source, hash, page, rotation, split, reference, polygon, pair, or synthetic
  case validation failed;
- `2`: reserved for a structurally valid corpus that does not satisfy a future
  readiness condition.

A passing Module 2 benchmark means the OCR evaluation inputs and expected automatic
references are trustworthy. It does not claim that an OCR engine is accurate; OCR
accuracy can only be measured after Modules 3 and 4 produce predictions.
