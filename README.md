# TRACE-C document evidence extraction baseline

This repository currently implements a deterministic research pipeline for:

1. separating project PDFs into geotechnical, structural, other, and review-required groups;
2. retrieving traceable evidence candidates from the selected PDFs; and
3. building an inventory of cross-document questions that have candidates on one or both sides.

The outputs are candidates for engineering review. They are not compliance decisions or validated evidence.


## Run the full pipeline

From the repository root:

```bash
projenv/bin/python -m src.pipeline.run_pipeline data/my_project \
  --output outputs/my_project
```

The input may contain PDFs in any nested folder layout. The default separation mode copies selected files without modifying the originals. To save disk space on the same filesystem, use `--separation-mode hardlink`.

OCR remains optional and is only applied to pages below the native-text threshold:

```bash
projenv/bin/python -m src.pipeline.run_pipeline data/my_project \
  --output outputs/my_project \
  --ocr \
  --tessdata projenv/share/tessdata
```

Use `--overwrite` when deliberately rerunning into a nonempty output directory. Generated artifacts are replaced, but unrelated files in the output root are not deleted.

## Separation only

```bash
projenv/bin/python -m src.ingestion.separate_project_documents data/my_project \
  --output outputs/my_project/separated_documents
```

Separation creates:

```text
separated_documents/
├── selected/
│   ├── geotechnical/
│   └── structural/
├── excluded/other/
├── excluded/duplicates/
├── review_required/
├── document_manifest.csv
├── document_manifest.jsonl
└── separation_summary.json
```

Ambiguous or image-only documents without a decisive filename are routed to `review_required`; they are not silently treated as engineering inputs.
Byte-identical PDFs are preserved under `excluded/duplicates` and linked to their canonical relative path in the manifest, but are processed only once.

For unusual filenames, provide a JSON override file whose keys are paths relative to the project folder:

```json
{
  "reports/report-final.pdf": "GEOTECHNICAL",
  "issued/100-percent-set.pdf": "STRUCTURAL_OR_DRAWING_SET",
  "scans/unknown.pdf": "REVIEW_REQUIRED"
}
```

Then pass `--overrides document_overrides.json`. Supported values are `GEOTECHNICAL`, `STRUCTURAL_OR_DRAWING_SET`, `OTHER`, and `REVIEW_REQUIRED`.

## Full-pipeline outputs

In addition to the separated files and manifests, the combined runner writes:

- `page_inventory.csv`
- `evidence_candidates.jsonl`
- `comparisons/comparison_inventory.csv`
- `comparisons/comparison_inventory.jsonl`
- `pipeline_summary.json`

Run tests with:

```bash
projenv/bin/python -m unittest discover -s tests -v
```
