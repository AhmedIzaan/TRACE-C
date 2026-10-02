# TRACE-C: geotechnical and structural evidence extraction

TRACE-C is an FYP research pipeline for finding traceable, comparable information in
geotechnical reports and structural drawing sets. It currently:

1. discovers and separates project PDFs by document type;
2. extracts page-level, source-linked evidence candidates;
3. builds an inventory of engineering topics that have candidates in the geotechnical
   documents, structural documents, or both; and
4. provides the contracts and benchmark corpus needed to develop and evaluate a more
   reliable structural-drawing OCR engine.

This README is the main onboarding and operating guide for students, contributors, and
coding agents. Read it completely before changing or running the repository.

> Important: TRACE-C currently produces **candidates for engineering review**. It does
> not prove design compliance, replace an engineer, or turn an OCR reading into verified
> evidence automatically.

## Current development status

| Area | Status |
| --- | --- |
| Document discovery, classification, and separation | Implemented and tested |
| Duplicate PDF detection | Implemented and tested |
| Native-PDF candidate extraction | Implemented and tested |
| Selective Tesseract fallback in the baseline | Available, but not the final OCR engine |
| Geotechnical/structural comparison inventory | Implemented and tested |
| OCR Module 1: contracts and selection policy | Complete |
| OCR Module 2: reproducible benchmark | Automatic validation passes; human review is 0/50 |
| OCR Modules 3-10 | Not started |

Development must remain on OCR Module 2 until its human-reviewed ground truth is
complete and the strict validator passes. The detailed module plan is in
[docs/instructions/ocr_development_plan.md](docs/instructions/ocr_development_plan.md).

## Repository map

```text
TRACE-C/
├── README.md
├── requirements.txt
├── data/                           # Original project datasets; ignored by Git
├── outputs/                        # Generated pipeline runs; ignored by Git
├── benchmarks/
│   └── ocr/                        # OCR manifests, labels, suggestions, validation
├── docs/
│   └── instructions/
│       ├── project_context.md      # Original project requirements and boundaries
│       ├── extraction_guidelines.md
│       └── ocr_development_plan.md
├── src/
│   ├── ingestion/                  # PDF discovery, classification, separation
│   ├── extraction/                 # Baseline candidate extraction
│   ├── comparison/                 # Cross-document comparison inventory
│   ├── ocr/                        # OCR contracts, policy, backend, benchmark tools
│   └── pipeline/                   # End-to-end orchestration
└── tests/
    ├── ingestion/
    ├── extraction/
    ├── comparison/
    ├── ocr/
    └── pipeline/
```

Keep source documents under `data/` and generated project runs under `outputs/`.
Both directories are intentionally ignored by Git. The small, reviewable benchmark
manifests under `benchmarks/ocr/` are versioned; the source PDFs are not copied there.

## How the system flows

```text
project folder containing PDFs
            |
            v
document discovery, hashing, classification, duplicate control
            |
            +--> selected/geotechnical/
            +--> selected/structural/
            +--> review_required/
            +--> excluded/other and excluded/duplicates
            |
            v
native PDF text extraction
            |
            +--> optional legacy Tesseract fallback on low-text pages
            |
            v
page_inventory.csv + evidence_candidates.jsonl
            |
            v
comparison inventory for 12 engineering coordination topics
            |
            v
human/semantic review (not automated compliance)
```

The OCR development branch of the flow uses completed pipeline outputs to build a
representative benchmark. Future OCR modules will render, recognize, evaluate, and
integrate traceable OCR tokens, but those modules must pass the gates in the OCR plan
before being called complete.

## 1. Set up a development environment

Run all commands from the repository root.

The repository is currently tested with Python 3.12.3. Create the project environment
and install the Python dependency:

```bash
python3 -m venv projenv
projenv/bin/python -m pip install --upgrade pip
projenv/bin/python -m pip install -r requirements.txt
```

Confirm the package and test environment:

```bash
projenv/bin/python --version
projenv/bin/python -m unittest discover -s tests -v
```

The expected current result is **55 passing tests**.

The commands in this guide use Linux/macOS paths. On Windows, replace
`projenv/bin/python` with `projenv\Scripts\python.exe`.

### Optional Tesseract requirement

The `--ocr` option in the existing baseline uses Tesseract through PyMuPDF. Tesseract
is a system dependency and is not installed by `requirements.txt`. Verify it with:

```bash
tesseract --version
```

A missing Tesseract installation does not prevent native-text extraction, document
separation, comparison inventory generation, or OCR benchmark validation.

## 2. Add a project dataset

Create one folder per project and preserve its internal folder structure:

```text
data/
└── my_project/
    ├── Plans/
    │   └── structural_drawings.pdf
    ├── Specs/
    │   └── geotechnical_report.pdf
    └── Addendums/
        └── addendum.pdf
```

The input folder may contain PDFs at any nesting depth. ZIP files and individual PDFs
are supported by the standalone extractor, but the full pipeline expects a project
directory.

Always quote paths containing spaces or shell characters. The current Oaks dataset
folder also has a trailing space in its name, so use shell tab-completion or copy its
path exactly:

```bash
"data/Oaks Stairway & Overlook Project "
```

## 3. Run the full pipeline — recommended workflow

For a new project:

```bash
projenv/bin/python -m src.pipeline.run_pipeline "data/my_project" \
  --output "outputs/my_project"
```

For the two current projects:

```bash
projenv/bin/python -m src.pipeline.run_pipeline data/san_gabriel \
  --output outputs/san_gabriel_pipeline

projenv/bin/python -m src.pipeline.run_pipeline \
  "data/Oaks Stairway & Overlook Project " \
  --output outputs/oaks_stairway_overlook
```

A nonempty output directory is rejected by default. Add `--overwrite` only when the
rerun is intentional:

```bash
projenv/bin/python -m src.pipeline.run_pipeline "data/my_project" \
  --output "outputs/my_project" \
  --overwrite
```

The full pipeline performs separation, baseline extraction, and comparison inventory
construction in one command.

Useful options:

| Option | Meaning |
| --- | --- |
| `--separation-mode copy` | Copy selected PDFs; safest default |
| `--separation-mode hardlink` | Save disk space on the same filesystem |
| `--overrides FILE.json` | Apply reviewed document-classification overrides |
| `--native-text-threshold 80` | Mark pages below this text count as needing OCR |
| `--max-candidates-per-side 20` | Cap references per comparison side |
| `--strict` | Stop on unreadable PDFs/page failures |
| `--ocr` | Enable the current selective Tesseract fallback |
| `--ocr-language eng` | Select the Tesseract language |
| `--ocr-dpi 300` | Set Tesseract render resolution |
| `--tessdata PATH` | Point to Tesseract trained-data files |
| `--overwrite` | Replace artifacts generated by this pipeline |

### Full-pipeline output

```text
outputs/my_project/
├── separated_documents/
│   ├── selected/
│   │   ├── geotechnical/
│   │   └── structural/
│   ├── excluded/
│   │   ├── other/
│   │   └── duplicates/
│   ├── review_required/
│   ├── document_manifest.csv
│   ├── document_manifest.jsonl
│   └── separation_summary.json
├── page_inventory.csv
├── evidence_candidates.jsonl
├── comparisons/
│   ├── comparison_inventory.csv
│   └── comparison_inventory.jsonl
└── pipeline_summary.json
```

After every run, review in this order:

1. `pipeline_summary.json` for counts, errors, review-required files, and settings.
2. `separated_documents/document_manifest.csv` for classification mistakes.
3. `page_inventory.csv` for `needs_ocr`, `ocr_applied`, and processing errors.
4. `evidence_candidates.jsonl` for source text, page, bounding box, and extracted values.
5. `comparisons/comparison_inventory.csv` for topics ready for human comparison.

## 4. Run individual stages

Use the full pipeline for normal work. Run stages separately when debugging or
regenerating one artifact.

### 4.1 Document separation only

```bash
projenv/bin/python -m src.ingestion.separate_project_documents \
  "data/my_project" \
  --output "outputs/my_project/separated_documents"
```

Available materialization modes:

- `copy`: copy categorized PDFs without touching the originals;
- `hardlink`: create hard links where the filesystem permits it;
- `manifest`: classify and write manifests without materializing PDFs.

Ambiguous/image-only files without decisive metadata go to `review_required/`.
Byte-identical files go to `excluded/duplicates/` and reference their canonical file
in the manifest, so the same PDF is not processed twice.

If a human reviewer knows the correct type, create an override file whose keys are
paths relative to the project folder:

```json
{
  "reports/report-final.pdf": "GEOTECHNICAL",
  "issued/100-percent-set.pdf": "STRUCTURAL_OR_DRAWING_SET",
  "administration/bid-form.pdf": "OTHER",
  "scans/unknown.pdf": "REVIEW_REQUIRED"
}
```

Then rerun:

```bash
projenv/bin/python -m src.ingestion.separate_project_documents \
  "data/my_project" \
  --output "outputs/my_project/separated_documents" \
  --overrides document_overrides.json \
  --overwrite
```

Valid override values are `GEOTECHNICAL`, `STRUCTURAL_OR_DRAWING_SET`, `OTHER`,
and `REVIEW_REQUIRED`.

### 4.2 Baseline candidate extraction only

The standalone extractor accepts a PDF, ZIP, or directory:

```bash
projenv/bin/python -m src.extraction.baseline_candidate_extractor \
  "outputs/my_project/separated_documents/selected" \
  --output "outputs/my_project"
```

It writes:

- `page_inventory.csv`: page metadata, native/extracted character counts, OCR need,
  extraction method, and page errors;
- `evidence_candidates.jsonl`: candidate type, page/sheet, source text, context,
  coordinates, candidate quality, and parsed value hints.

Enable the current Tesseract fallback only if Tesseract is installed:

```bash
projenv/bin/python -m src.extraction.baseline_candidate_extractor \
  "outputs/my_project/separated_documents/selected" \
  --output "outputs/my_project" \
  --ocr \
  --ocr-dpi 300
```

This fallback is useful for experiments, but it is not the planned robust OCR engine.
The structured, evaluated OCR pipeline begins in later OCR modules.

### 4.3 Comparison inventory only

```bash
projenv/bin/python -m src.comparison.build_comparison_inventory \
  --page-inventory "outputs/my_project/page_inventory.csv" \
  --candidates "outputs/my_project/evidence_candidates.jsonl" \
  --output "outputs/my_project/comparisons"
```

The inventory currently covers 12 coordination topics, including bearing pressure,
footing width/embedment, compaction, site class, seismic parameters, groundwater,
settlement, expansive soil, lateral pressure, foundation systems, and slab/subgrade
coordination.

Interpret `status` carefully:

| Status | Meaning |
| --- | --- |
| `VALUE_CANDIDATES_ON_BOTH_SIDES` | Compatible value hints exist on both sides |
| `TEXT_CANDIDATES_ON_BOTH_SIDES` | Relevant text exists on both sides |
| `GEOTECHNICAL_ONLY` | Candidate found only in geotechnical documents |
| `DRAWING_ONLY` | Candidate found only in structural/drawing documents |
| `NOT_FOUND` | No candidate found on either side |

`comparison_possible: true` means there is material for a reviewer to compare. It
does **not** mean the values agree, that qualifiers match, or that the design complies.
Every such record still has `requires_semantic_validation: true`.

## 5. OCR development workflow

The OCR architecture and acceptance gates are defined in
[docs/instructions/ocr_development_plan.md](docs/instructions/ocr_development_plan.md).
Do not skip modules or mark one complete merely because code runs.

### Module 1

Module 1 provides:

- engine-neutral page, region, token, and result models;
- deterministic OCR token IDs;
- source polygons and provenance;
- confidence and result validation; and
- an auditable policy for choosing native text or OCR.

Its implementation is in `src/ocr/models.py` and `src/ocr/selection.py`.

### Module 2 benchmark

The current benchmark contains 50 pages from San Gabriel and Oaks. It includes
development/holdout splits, OCR-required pages, native-text controls, and
post-OCR-classification pages. Source PDFs remain under `data/`.

Rebuild the benchmark from the existing pipeline outputs:

```bash
projenv/bin/python -m src.ocr.build_benchmark \
  --pipeline-output outputs/san_gabriel_pipeline \
  --pipeline-output outputs/oaks_stairway_overlook \
  --output benchmarks/ocr \
  --overwrite
```

Regeneration preserves existing ground-truth records. If a page leaves the manifest,
its record is retained and marked `orphaned_from_manifest: true`.

Generate non-authoritative native-text suggestions for control pages:

```bash
projenv/bin/python -m src.ocr.build_native_suggestions \
  --manifest benchmarks/ocr/benchmark_manifest.jsonl \
  --workspace . \
  --output benchmarks/ocr/native_text_suggestions.jsonl
```

Suggestions reduce transcription effort but are not ground truth. Never fill benchmark
truth from an OCR engine's own predictions.

Run structural validation:

```bash
projenv/bin/python -m src.ocr.validate_benchmark \
  --benchmark benchmarks/ocr \
  --workspace . \
  --report benchmarks/ocr/validation_report.json
```

The current expected result is:

- `structurally_valid: true`;
- 50 pages;
- 12 source documents;
- no structural errors or warnings;
- `ground_truth_complete: false`; and
- 50 unreviewed pages.

Run the strict Module 2 completion gate:

```bash
projenv/bin/python -m src.ocr.validate_benchmark \
  --benchmark benchmarks/ocr \
  --workspace . \
  --report benchmarks/ocr/validation_report.json \
  --require-complete
```

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | Structurally valid; and, in strict mode, ground truth is complete |
| `1` | Invalid manifest, source, hash, page, polygon, or annotation structure |
| `2` | Structurally valid but human ground truth is incomplete |

Exit code 2 is the expected current strict result. Module 2 is complete only when an
independent human has reviewed every benchmark page against the rendered source,
recorded traceable text/value/unit/polygon annotations, and the strict command exits 0.
Holdout labels must not be used for OCR tuning.

See [benchmarks/ocr/README.md](benchmarks/ocr/README.md) for the annotation object
shape and benchmark-specific rules.

## 6. Testing and verification

Run the full suite before and after every code change:

```bash
projenv/bin/python -m unittest discover -s tests -v
```

Run one area while developing:

```bash
projenv/bin/python -m unittest discover -s tests/ingestion -v
projenv/bin/python -m unittest discover -s tests/extraction -v
projenv/bin/python -m unittest discover -s tests/comparison -v
projenv/bin/python -m unittest discover -s tests/ocr -v
projenv/bin/python -m unittest discover -s tests/pipeline -v
```

A feature is not verified only because tests pass. For changes involving project PDFs,
also inspect the relevant manifests/JSONL records and confirm that cited pages and
coordinates point to the source document.

For OCR, “perfect” cannot be established by visual impression or generic character
accuracy. It requires the labeled holdout metrics and engineering-critical acceptance
gates in the OCR development plan, especially exact numeric values, units, qualifiers,
page identity, polygons, calibrated confidence, and safe abstention.

## 7. Common problems

### `ModuleNotFoundError: No module named 'src'`

Run commands from the repository root and use `python -m ...` exactly as documented.

### Output directory is not empty

The pipeline protects existing results. Use a new output directory, or add
`--overwrite` only after confirming that the generated artifacts should be replaced.

### No geotechnical or structural PDFs were selected

Review `separated_documents/document_manifest.csv`, then supply a human-reviewed
override file. Do not force an uncertain classification merely to make the run proceed.

### Pages show `needs_ocr: true` but `ocr_applied: false`

This is expected when the baseline is run without `--ocr`. It records the need without
inventing text. If using the legacy fallback, verify Tesseract and its language data.

### The strict benchmark validator returns 2

The benchmark structure is valid, but one or more pages remain unlabeled/unreviewed.
Complete independent human annotation; do not bypass the gate with `--skip-hashes`.

### Paths with spaces fail

Quote the complete path. For the current Oaks folder, remember its trailing space and
prefer shell tab-completion.

## 8. Rules for contributors and coding agents

Before working:

1. Read this entire README.
2. Read `docs/instructions/project_context.md`.
3. Read the stage-specific guide or OCR plan relevant to the task.
4. Check `git status --short` and preserve unrelated work.
5. Run the relevant tests to establish a clean baseline.

While working:

- keep ingestion, extraction, comparison, OCR, and orchestration responsibilities in
  their existing folders;
- preserve source document, page, sheet, text, and coordinate provenance;
- do not silently convert candidates into verified evidence;
- do not tune on OCR holdout labels;
- add or update tests for behavior changes;
- keep `data/` and `outputs/` out of Git;
- do not delete or overwrite user datasets;
- update this README whenever a major capability, command, output, dependency, module
  status, folder, or workflow changes; and
- update the OCR development plan when an OCR module's status or architecture changes.

Before handing off:

1. Run the full test suite.
2. Run any relevant CLI/benchmark validation.
3. Review `git diff --check` and `git status`.
4. Commit all intended changes locally with a descriptive message.
5. Do **not** push. The repository owner will review and push.

A major change is not complete until its command, inputs, outputs, limitations, current
status, verification procedure, and troubleshooting notes are reflected here.

## 9. Git policy

Use focused, descriptive commits. A typical handoff is:

```bash
git status --short
projenv/bin/python -m unittest discover -s tests -v
git diff --check
git add <intended-files>
git commit -m "type: concise description"
```

Examples:

- `feat(ocr): add deterministic page renderer`
- `fix(extraction): preserve rotated-page coordinates`
- `test(ocr): cover benchmark polygon validation`
- `docs: update end-to-end project workflow`

Never push from an agent session unless the repository owner explicitly requests it.

## 10. Reference documents

- [Project context](docs/instructions/project_context.md)
- [Extraction guidelines](docs/instructions/extraction_guidelines.md)
- [OCR development plan](docs/instructions/ocr_development_plan.md)
- [OCR benchmark annotation guide](benchmarks/ocr/README.md)

When this README conflicts with implementation, stop and verify the code and tests.
Correct the documentation in the same commit as the implementation change.
