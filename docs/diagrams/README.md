# Complete OCR engine workflow

Open the [SVG poster](ocr_engine_workflow.svg) for zoomable text,
[PNG image](ocr_engine_workflow.png) for sharing, or
[PDF](ocr_engine_workflow.pdf) for printing. Each contains the complete workflow
on one page. The status snapshot is Module 10 in progress, 5 October 2026.

![Complete OCR workflow, with implemented and planned modules](ocr_engine_workflow.svg)

## How to read it

Read the main path from top to bottom. Read the right column as a parallel quality
track, not as additional steps that must run on every input page.

1. Supply exactly one geotechnical report and one structural report for the same
   project. The existing folder classifier is an optional fallback; ambiguous
   report versions require explicit selection.
2. Reuse reliable native PDF text. Render only pages that need OCR, preserving the
   original page locations. Read ordinary pages directly or large sheets through
   overlapping tiles.
3. Group text into engineering regions. When enabled, table processing preserves
   rows, columns, spans and cell locations; unprocessed required tables stay visible.
4. Select difficult or high-value regions for an independent reading. docTR is
   the secondary reader; Tesseract is an optional failure/no-text fallback.
   Matching, sufficiently confident readings retain the primary OCR hypothesis.
   Conflicts or low scores request review; failed/empty readings abstain.
   Unselected regions remain explicitly unchecked.
5. Module 8 joins these stages through opt-in `--ocr-engine paddle` and exports
   uniform, traceable OCR artifacts. Opt-in Module 9 extracts explicit-text values and
   units only when the cited source supports them. It does not infer drawing geometry
   or use a VLM. Unsupported, unresolved OCR or ambiguous
   evidence goes to review or abstention.
6. Working professionals can compare overlapping structural provisions against
   geotechnical recommendations. The engine does not certify a design.
7. Module 2 supplies the reference benchmark. Module 10's tools measure bounded
   native-control crops, confidence and runtime. San Gabriel is evaluated before a
   frozen Oaks holdout run. Missing references and insufficient calibration remain
   visible; full accuracy gates have not passed. Never tune on the holdout.

## Module functions and status

| Module | Function | Status |
| --- | --- | --- |
| 1 | Shared text/page contracts and native-text/OCR selection policy | Implemented |
| 2 | Reproducible real-document benchmark; automatic native controls and explicitly unscored OCR challenges | Implemented |
| 3 | Deterministic rendering, rotation, blank-page/memory checks, cache validation and pixel-to-PDF mapping | Implemented |
| 4 | Optional PaddleOCR primary reading with text, polygons, actual scores and model provenance | Implemented |
| 5 | Large-sheet overlap tiling, original-coordinate recovery and border deduplication | Implemented |
| 6 | Region grouping/routing and optional PP-StructureV3 table structure | Implemented |
| 7 | Selective independent OCR, spatial alignment and keep/review/abstain decisions | Implemented |
| 8 | Integrate native/OCR paths with inventory and candidate retrieval; export page inventory, tokens, review queue and run summary without corrupting successful partial results | Implemented |
| 9 | Explicit-text normalized evidence; exact values/units, source-token spans/polygons and shared schema; no spatial inference | Implemented |
| 10 | Frozen native-control crop tests, text/polygon/critical metrics, confidence and runtime diagnostics; independent evidence scoring when references exist | In progress: tools implemented, completion gates not met |

Implemented means code and its recorded verification gates exist, not that all
documents have proven accuracy. Real OCR checks so far are bounded San Gabriel
smoke tests. Table conversion and Tesseract fallback also have controlled tests;
real Tesseract inference was unavailable locally. Artificial fixtures are kept
separate from the real-document benchmark. Unknown OCR text is not treated as
ground truth. Module 9 passes controlled and real San Gabriel literal-grounding
checks, not full-document evidence accuracy. Module 10 now has real bounded
development/holdout measurements, but OCR-only references, independent evidence
truth, full-page evaluation and sufficient calibration support are still missing.
Amber therefore means unmet completion gates, not that no evaluation code exists.

## Editable sources and regeneration

- [Mermaid source](ocr_engine_workflow.mmd): editable logic for Mermaid-compatible viewers.
- [Poster renderer](render_ocr_workflow.py): code-native SVG layout and PNG/PDF exports.
- [Development plan](../instructions/ocr_development_plan.md): authoritative module requirements.

From the repository root, with the base dependencies installed:

```bash
projenv/bin/python -m docs.diagrams.render_ocr_workflow
```

This regenerates the three poster files here using PyMuPDF; it does not run OCR,
download models, access project PDFs, or change benchmark data. Maintain the Mermaid
source, renderer, guide and root README together when the workflow changes. The
Mermaid source and poster convey the same logic, with different presentation layouts.
