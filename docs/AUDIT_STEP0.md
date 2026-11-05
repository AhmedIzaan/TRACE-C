# Step 0 audit: what in `pipeline/` is general, and what was fitted to samples (2026-11-05)

Rule (PHASE_A_SPEC §3): platform code must work on a project we have never seen. Each module is
rated **general** (keep, platform may use it), **general with assumptions** (keep, but the noted
assumption is replaced in the step named), or **prototype** (written for Oaks tests 9–17; the
platform must not import it; replaced, then deleted with its validation test).

| Module | Rating | Sample-fitted parts | Replaced in |
|---|---|---|---|
| `geometry.py` | general | none | — |
| `text.py` | general | none (stacked CAD fractions, annotations) | — |
| `values.py` | general | none (lengths, rebar, SEE, flags) | — |
| `tables.py` | general | none (ruled grid from drawn lines) | — |
| `report_tables.py` | general | none (PyMuPDF grid + words, page-break join) | — |
| `gemini.py` | general | cache folder on local disk | §11 "consider later" (DB cache at deployment) |
| `phrases.py` | general with assumptions | `TITLE_SIZE = 15` pt is a fixed size; title size should be relative to the sheet's own text sizes | step 3 |
| `references.py` | general with assumptions | callout wording list (DETAIL A/S-1.50, SEE SHEET…) is common US practice but should live in a vocabulary file; detail-mark sizes (15 pt) fixed | step 3 |
| `intake.py` | general with assumptions | uses `sheets.py` corner rule for sheet numbers | step 3 |
| `sheets.py` | general with assumptions | title block assumed in the **bottom-right corner** (`RIGHT, BOTTOM = 0.82, 0.80`); `BAD_PREFIX` list taken from Oaks false hits | step 3 (title block found on any layout) |
| `title_block.py` | general with assumptions | crops fixed to a **right-hand strip** layout (`STRIP`, `CORNER`); Gemini fields are general | step 3 |
| `seals.py` | general with assumptions | same fixed crops; `DISCIPLINES` list short; "Renewal" label wording | step 3 |
| `reports.py` | prototype | report start = Oaks firm's letter format (Attention/Subject/Dear/Project No); running header regex `Project No.`; citation format `2019b, "Title" … dated`; report id = its date | step 4 |
| `facts.py` | prototype | `TYPES`/`SEISMIC` are a good first fact catalog (move to YAML); but `DRAWING_SEISMIC`, `TABLE_HEADERS` (BASIC ALLOW, MIN DEPT…), `notes_facts` (ONE-THIRD INCREASE…, REFER TO GEOTECHNICAL REPORTS BY) and `seismic_from_report` ("Spectral") copy Oaks wording | step 6 (catalog-driven) |
| `footings.py` | prototype | FTG/TOF/THK labels, "FOUNDATION PLAN"/"FOOTING DETAIL" titles, S-101 note 4 wording; also does checking (Phase C) | step 6 (values) and Phase C (check) |
| `checks.py` | prototype (Phase C) | comparison logic is general in idea (governing report, newer uncited report) but works on prototype fact ids | Phase B/C |
| `review.py`, `make_findings.py` | removed | Oaks findings demo: hardcoded pages, sheets and quotes | deleted in step 0 |

## What carries forward

- Methods proven on samples and worth keeping: stacked-fraction rebuild, phrase grouping, ruled-table
  reading, reference bubbles, Gemini read + rule verification (quote must contain the value, unit
  must suit the type), seal images read once and shared, batched vision calls with labels.
- The validation tests (`validation/test1…17`) stay as the record of those method trials on Oaks.
  When a prototype module is replaced, its test is rewritten against answer keys or deleted.

## Guard

Prototype modules start with a `PROTOTYPE` banner. Platform code (`backend/`, new extraction
modules) must not import `reports`, `facts`, `footings` or `checks`.
