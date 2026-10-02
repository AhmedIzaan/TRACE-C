# TRACE-C Document Evidence Extraction Engine

This repository currently contains the first-pass evidence **candidate retriever**.
Its JSONL output is an intermediate artifact and must not be treated as verified
engineering evidence or a compliance decision.

## Setup

```bash
python3 -m venv projenv
projenv/bin/python -m pip install -r requirements.txt
```

On Windows, use `projenv\Scripts\python.exe` in place of `projenv/bin/python`.

## Run the San Gabriel baseline

```bash
projenv/bin/python -m src.extraction.baseline_candidate_extractor \
  data/san_gabriel \
  --output outputs/san_gabriel
```

The command atomically writes:

- `page_inventory.csv`: one row per PDF page, including document/page type,
  page dimensions, native/extracted character counts, sheet number, OCR state,
  extraction method, and any page-level error.
- `evidence_candidates.jsonl`: one candidate per line with document and page
  provenance, a tight source bounding box, an expanded spatial-context bounding
  box, matched text, typed value hints, and `VALUE_BEARING` or `MENTION_ONLY`
  quality.

Malformed PDFs and page-level extraction errors are reported to standard error
without stopping the rest of the dataset. Add `--strict` when failure should stop
the run.

## Optional OCR fallback

OCR is never run on pages with sufficient native text. To enable it for low-text
pages, install the Tesseract executable and its English language data, ensure
`tesseract` is on `PATH`, and run:

```bash
sudo apt-get update
sudo apt-get install tesseract-ocr tesseract-ocr-eng
```

If the language files are installed outside the usual system or virtual-environment
locations, pass their directory explicitly with `--tessdata /path/to/tessdata`.

```bash
projenv/bin/python -m src.extraction.baseline_candidate_extractor \
  data/san_gabriel \
  --output outputs/san_gabriel \
  --ocr
```

Without Tesseract, omit `--ocr`; affected pages remain explicitly marked with
`needs_ocr=True`. The threshold can be changed with
`--native-text-threshold`, whose default is 80 characters.

## Tests

```bash
projenv/bin/python -m unittest discover -s tests -v
```

The baseline deliberately retrieves mention-only candidates. Final semantic
resolution, deterministic validation, and normalized `FOUND`/`AMBIGUOUS`/`ABSTAIN`
evidence are separate pipeline stages.

## Build the cross-document comparison inventory

This step identifies engineering topics that have candidates in both geotechnical
documents and drawing sets. It does not compare values or determine compliance.

```bash
projenv/bin/python -m src.comparison.build_comparison_inventory \
  --page-inventory outputs/san_gabriel/page_inventory.csv \
  --candidates outputs/san_gabriel/evidence_candidates.jsonl \
  --output outputs/san_gabriel/comparisons
```

It creates `comparison_inventory.jsonl` with complete candidate provenance and a
flattened `comparison_inventory.csv` for review. A `VALUE_CANDIDATES_ON_BOTH_SIDES`
status means compatible value hints exist on both sides, but semantic validation is
still required. `TEXT_CANDIDATES_ON_BOTH_SIDES` means both sources discuss the topic
but one or both normalized values are still missing.
