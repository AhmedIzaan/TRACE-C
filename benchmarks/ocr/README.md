# OCR benchmark data

This directory contains manifests only. Source PDFs remain under `data/`.

- `benchmark_manifest.jsonl` identifies every selected page and why it was selected.
- `benchmark_manifest.csv` is the review-friendly equivalent.
- `ground_truth_template.jsonl` is the annotation shell. A page remains
  `UNLABELED` until a human reviewer supplies verified annotations.
- `benchmark_summary.json` reports project, role, and split counts.
- `native_text_suggestions.jsonl` contains non-authoritative blocks from control
  pages. These reduce transcription effort but still require independent review.

Ground-truth annotation objects will use this shape:

```json
{
  "annotation_id": "stable-id",
  "text": "#5 @ 12\" O.C.",
  "polygon_pdf": [[10, 20], [80, 20], [80, 35], [10, 35]],
  "evidence_type": "reinforcement",
  "value": "#5 @ 12\" O.C.",
  "unit": null,
  "reviewer": "name-or-id",
  "notes": null
}
```

Do not populate ground truth from an OCR engine's own predictions. It must be checked
against the rendered source page.

Regenerating the benchmark preserves existing annotation records. Records whose pages
leave the current manifest are retained with `orphaned_from_manifest: true` instead
of being deleted.

Validate the corpus with:

```bash
projenv/bin/python -m src.ocr.validate_benchmark \
  --benchmark benchmarks/ocr \
  --report benchmarks/ocr/validation_report.json
```

Add `--require-complete` for the Module 2 completion gate. Exit status 2 means the
sources and manifest are valid but independent human labeling remains unfinished.
