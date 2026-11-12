# System design v2: evidence, tree, facts

Status: **built** (branch `design-v2`); this is the extraction engine of record. Written 2026-11-07 as a proposal; it
replaced the drawing side of Phase A (`archive/PHASE_A_SPEC.md`, steps 1 and 3). Platform plans: `ARCHITECTURE.md`.

## 1. Why change

- Step 3 (rules + a Gemini patch) leaves flagged sheets and many unresolved references. The causes
  are discipline-only refs ("SEE CIVIL"), sheets not in the set, and false hits (A36, HU28-2, GA-216).
- Tesseract on drawings adds noise and misses drawn lettering, scans and embedded images.
- PageIndex cloud was tried and is poor for drawings. Its tree follows note headings, not sheets,
  it invents title-block text, and it gives no image descriptions and no page summaries.
- The Gemini sheet read was tried on all 44 Oaks sheets:
  - title blocks 44/44 number, 44/44 title, 43/44 seal;
  - 152 views with boxes and descriptions;
  - 10 images described;
  - 1,002 lines of text the PDF does not have.
  - Cost is about $0.018 per sheet, about $0.72 for a 40-sheet set.
- Later phases (B: agents, C: code checks) need **exact values with their source**, not prose.
  Summaries and descriptions are good for finding things but lossy, so they must never be what a
  check relies on.

## 2. Three layers

| Layer | What it holds | Used for | Truth? |
|---|---|---|---|
| 1. Evidence | text with boxes, regions with boxes, tables as cells, page images | showing the reviewer, re-reading | **yes** |
| 2. Tree | set → discipline → sheet → views / notes / tables; report → sections; each node with a summary | agents finding where to look | no (guide) |
| 3. Facts | typed values (topic, value, unit, condition) with a source box | drawing-vs-report checks, code checks | yes, as long as each fact traces back to evidence |

Rules:
- Every fact and every tree node points at evidence (page and box).
- A check never uses a summary or description. If a value is not in the facts, the agent finds it
  through the tree, then **re-reads the region crop** at high resolution.

## 3. Extraction pipeline

| Step | Name | Status | What it does |
|---|---|---|---|
| 0 | Intake | as now | — |
| 1 | Pages | as now | PDF text layer plus Tesseract OCR (OCR words kept only where the PDF has none). Page images are kept for previews and crops. |
| 2 | Documents and parts | as now | — |
| 3 | Sheet read | new, replaces the step 3 rules | see below |
| 4 | Report structure | as now | sections, citations, tables |
| 5 | Facts | new | see below |
| 6 | Tree and summaries | new | see below |
| 7 | Links | new | see below |

Each step has its own outputs and can be re-run alone. Every Gemini answer is cached.

### Step 3: Sheet read

Built 2026-11-07 (`pipeline/sheet_read.py`, wired into `step_sheets` when `GEMINI_VISION=1`). Learned on Oaks:
Gemini does not transcribe dense text on sheets with no text layer (p20: 30 of hundreds of lines), so
Tesseract stays. Gemini's lines win where both read the same spot (`merge_blocks`), and OCR fills the rest.
Image + 4 quarters was kept over a 1-page PDF: the PDF read missed more small text and got a seal date wrong.

One Gemini call per sheet (`pipeline/sheet_read.py`).
- **Input:** either a 1-page PDF at high resolution (the text layer is passed in free), or the image
  plus 4 quarters plus our text. Pick one after the comparison test (§7).
- **Output:** summary, title block, regions (view, notes, table, legend, title block, seal,
  key plan, image, revision block), each with label, title, scale, box and description; plus
  missing_text.
- **Rules verify the answer:**
  - snap boxes to our words;
  - check the sheet number against the sheet index and bookmarks;
  - check that each view's label sits inside its box;
  - flag disagreements instead of hiding them.
- **Stored as:** `sheets` (title block), `regions` (views and so on, with description in `info`),
  and `blocks` (missing_text, with source `image`).

### Step 5: Facts

Facts are pulled from general notes, design-criteria blocks, schedules (drawings) and report
sections and tables.
- **Fixed topic list,** kept in `pipeline/data/fact_topics.yaml` and not in code:
  - soil: allowable bearing, settlement (total and differential), lateral earth pressure (active,
    passive, at-rest), friction coefficient, footing minimum depth and width, groundwater,
    expansive soil, liquefaction;
  - seismic: site class, Ss, S1, SDS, SD1, seismic design category, risk category;
  - materials: concrete f'c by element, rebar grade, steel grades, masonry f'm, wood species and grade;
  - loads: live, dead, roof, wind speed and exposure, snow;
  - foundation: type, depths, sizes, reinforcement;
  - codes cited: IBC, CBC or ASCE 7 edition, ACI 318 edition.
- **How:**
  1. Rules first: number + unit patterns near topic words, inside notes, statements and table cells.
  2. Then one Gemini call per notes block or report section that is not yet covered. It returns
     facts as JSON, each tied to an exact quote.
  3. Rules check that each quote is really in our text and that the unit matches the topic.
- **Table `facts`:** id, project, document, page, box, topic, value (number or text), unit,
  condition (e.g. "for footings on engineered fill"), quote, source (`rule` or `gemini`), and
  confidence.

### Step 6: Tree and summaries

- **Table `nodes`:** id, project, parent, kind (set, discipline, sheet, view, notes, table, report,
  section), ref (the sheet, region or section id), title, summary, page range.
- Sheet and view summaries come from step 3. Section summaries come from one cheap call per report
  section; a section that is short enough uses its own text as the summary.
- This is our own PageIndex-style tree, kept in Postgres. Agents read it through the API.

### Step 7: Links

- Sheet references are resolved to a **sheet and a view** (using the view labels from step 3), for
  example "5/S-201" points to view 5 on S-201.
- Every unresolved reference gets a reason:
  - `sheet not in set`
  - `discipline only` (SEE CIVIL)
  - `view not found on sheet`
  - `not a reference` (A36, HU28-2: dropped, kept only for audit)
- Report citations stay as built.
- Fact links: same topic in a drawing and a report, ready for checks.

## 4. Checks (Phase B / C)

- **Cross-document (B):** for each topic, compare drawing facts with report facts. Possible results:
  `match`, `mismatch`, `missing on drawings`, `missing in report`, `unclear`. Each comes with both
  boxes. Example: report bearing 2,000 psf, general notes 2,500 psf → mismatch.
- **Reference checks (B):** unresolved references with reasons; views cited but missing.
- **Code checks (C):**
  - code rules are stored as data (topic, condition, limit, code section);
  - a rule is applied to facts, e.g. minimum footing depth or f'c for the exposure class;
  - if a fact is missing or `unclear`, an agent finds it through the tree and re-reads the crop.
- **Every finding:** what the rule is, the values found, links to the evidence, and a status the
  reviewer can accept or reject. The reviewer always has the final say.

## 5. Agents (Phase B)

Tools an agent gets (API):

| Tool | What it does |
|---|---|
| `tree(project)` | the tree and its summaries |
| `node(id)` | one node in full |
| `facts(topic)` | facts on a topic |
| `search(q)` | text search |
| `crop(page, box)` | region image, for re-reading at high resolution |
| `links(...)` | references and citations |

- A cached whole-set PDF (explicit cache) is an option for many questions on one set. Test it before
  relying on it.
- The agent writes findings, never facts. Facts come only from extraction, so they can be audited.

## 6. Cost (Gemini 3.8 Flash, prices until 2026-12-31; they double on 2027-01-01)

| Part | Estimate |
|---|---|
| Sheet read | $0.018 per sheet (image + quarters), or about $0.012 with 1-page PDFs |
| Facts | about 1 call per notes block or report section not covered by rules: about $0.20–0.40 per project |
| Section summaries | about $0.05–0.10 per report |
| **A project of 40 sheets plus 1 report** | **about $1–1.50 once** |

- Re-runs are free (cache).
- Cheaper models (Qwen3-VL-Plus, GLM) could be swapped in behind `pipeline/gemini.py`. That needs a
  quality test first and a check on where the data is allowed to go.

## 7. Order of work

1. **Decide the sheet-read input** (2 calls): a 1-page PDF vs image + quarters on p24 and p34.
2. **Answer keys for views:** about 5 Oaks sheets and 5 SGRCG sheets, with labels and boxes. Score
   step 3 against them.
3. **Move the sheet read into the job.**
   - Store regions and missing_text.
   - Drop Tesseract for drawings.
   - Run on Oaks (cached) and SGRCG (about 89 calls, needs approval).
4. **Links step:** references to sheet and view, with reasons. Score them on the answer keys.
5. **Facts:** topic list, then rules, then Gemini for leftovers. Add facts to the answer keys (about
   20 per project) and score.
6. **Tree, summaries and API tools** for agents. Frontend: views and facts in the viewer.
7. **Tide held-out test:** the full pipeline once, with approval for its calls (about 160 sheets).
   Report the scores and do no tuning.
8. **Phase B:** cross-document checks, then agents. Phase C: code rules as data.

## 8. Risks

| Risk | Handling |
|---|---|
| Gemini misses small numbers (dimensions, elevations) | text-layer words stay the source; crops are re-read for checks |
| Facts with the wrong condition or unit | exact quote required, unit check, reviewer accept/reject |
| Model or price change | one wrapper, cached answers, model name in config |
| Data residency for real county use | keep Gemini or another US-hosted model; no free tiers for real projects |

## 9. Revision 2026-11-07: Gemini extracts, rules only check

Review outcome. Step 3 had two extractors competing (pattern rules in `sheet_structure.py` and Gemini)
with merge logic between them; every new item type added another extractor and another merge, and the
pattern rules were the source of most noise (A36, T-02 and title bubbles read as references). New rule:
**Gemini extracts; rules never guess, they only compare Gemini's answer with things that are certain.**

What agents get, for every item (sheet, view, note, reference, table, value): page + box, exact text
(ours where the PDF has it), source (`pdf`, `ocr`, `image`), a grounded yes/no, and working links.

### Calls per sheet
1. **Sheet read** (whole + 4 quarters + our text): summary, title block (sheet title only, never the
   project name), regions with boxes, seals (name, licence, expiry), and **references**: every callout
   to a detail, section, elevation, sheet or discipline, as printed. Not a view's own title bubble, not
   grades/tags/keynotes.
2. **Region read**, one per notes or table region: a high-resolution crop of that region only.
   - notes: heading and each note's label with its first words (structure only; the text is ours);
   - table: title, header and rows as printed (a sheet index is a table).

### Three checks, the same for every item type
| Check | Against | Effect |
|---|---|---|
| Grounding | PDF/OCR text near the item's box | match: our exact text and box; none: marked `image` |
| Set check | sheets in the set and in its index; views on each sheet | reference resolves to sheet and view, or a real flag: sheet not in set / detail not on sheet; discipline refs point to that discipline's sheets |
| Recall check | simple patterns over our text (reference-like, numbered-note-like lines) | lines Gemini did not cover are flagged "possible miss"; never added as items |

### Kept / removed
- Removed from step 3 once the new way scores at least as well on Oaks: reference patterns as an
  extractor, note numbering rules, the separate note-label call, title-block heuristics with
  `agree`/`merge_sheet`/`clean_titles`.
- Kept: seal ring-letter finder (grounds the seal box), Tesseract on pages without a text layer, the whole
  report side (steps 2 and 4).

### Order
1. Answer keys on Oaks (no calls): references complete on a few sheets plus must-not cases (title
   bubbles, grades, tags), the sheet index, 3 tables; notes key exists (62).
2. Prompts: sheet read v2 and region read.
3. `pipeline/grounding.py` (grounding, set check, recall check) and step 3 rewired.
4. Re-run Oaks (about 44 + 60 calls, about $2), score each part against the old rules, then remove old code.
5. Tuning on Oaks only; SGRCG and Tide stay untouched as tests.

### Built (2026-11-07)
- Answer keys (`fixtures/answer_keys/oaks.yaml`): `refs` (45, complete on p34/p35), `discipline_refs`,
  `not_refs`, `index` (p1, 50 rows), `tables` (p7, p31). Scorers: `validation/score_refs.py`,
  `validation/score_tables.py`.
- Baseline (pattern rules): refs found 35/45, 12 title bubbles read as refs on the complete pages, the
  A36/A653 grade read as a ref, discipline counts wrong on both complete pages.
- `pipeline/sheet_read.py` v2 prompt (references, seals, sheet title only); `pipeline/region_read.py`
  (notes and table crops); `pipeline/grounding.py` (grounding, set check, recall check, notes, tables,
  sheet index). `step_sheets` uses them when the sheet reads carry references; otherwise the old rules.
- Trial on p1, p31, p32, p34, p35: p34 refs and discipline refs match the key exactly; p35 all 16 refs
  found, discipline 6 vs 5 (a wrapped "SEE LANDSCAPE / OR CIVIL DWGS" split in two); p31 notes 51/51
  under the right headings; sheet index 50 rows; tables cells grounded 14/14 and 15/15.
- Full Oaks run (2026-11-07): 44 sheet reads + 66 region reads, run 16 at a time (`Gemini.map`,
  `GEMINI_WORKERS`): 2 min 11 s instead of about 50 min. Scores: refs 45/45 right (rules: 35/45), no
  title bubbles or grades as refs, discipline counts 1/2 pages (p35 6 vs 5); sheet index 50/50; tables
  3/3 + 1/1 rows, cells grounded 8/8 and 14/14; views 43/43; notes key 62/62, and 447 notes in all
  (rules: 144) with 326 grounded on PDF/OCR text. Sheets 43/44 and the report side unchanged.
- Real findings it raises: "SEE DETAIL F, C5" (C5 has A-E, 1A, 2A), "DETAIL B, C-3.02" (C-3.02 has
  sections E, F, G and detail E), SG2 on S-202 (it is on S-102), DETAIL I on L-3.50 (A-H), sheets
  T-02/T-03/T-04 and A-1.00 not in the set.
- Old reference and note rules removed (2026-11-07): `sheet_structure.references/notes`, the note-label
  call in `sheet_vision`. The reference patterns in `sheets.yaml` remain only for the recall check.
  Without Gemini, or with sheet reads in the old format (SGRCG until re-read), step 3 now gives no
  references and no notes. Title-block rules also removed: sheet number and title come from the
  sheet read's title block (`grounding.sheets`), grounded on our text and checked against the sheet
  index (read as a table) and the bookmarks; `sheet_vision.py` deleted. Same score (sheets 43/44).

### Facts, step 5 (built 2026-11-07)
- `pipeline/fact_read.py`, `pipeline/data/fact_topics.yaml` (33 topics, units, number words, aliases,
  report parts read = front + body). Text only: drawing notes + drawing tables + report pages, packed
  ~16k characters per call. Gemini copies value, unit, "per", condition and quote as printed.
- Rules check: topic on the list, quote in our text (page facts get the box of the lines holding the
  quote), value in the quote, unit suits the topic; numbers converted in code. Failing facts are kept
  with `ok = false` and the reason. Table `facts` (migration d7a41e9c2b30), step `facts`,
  `GET /projects/{id}/facts`, `GET /projects/{id}/facts/compare` (rules only).
- Oaks: 15 calls (~$0.15), 115 facts (113 ok). Key 76 facts: found 76/76, wrong 0
  (`validation/score_facts.py`).
- Drawings vs reports (Oaks): S-101 bearing values match the 2019 report and differ from 2016
  (4,000/300/200); S-101 seismic values match 2016/2019 (site class B, SDC E) but the latest report
  (2020) gives site class C, SDC D under the 2019 CBC and on p1 recommends redesign to the 2019 CBC,
  while S-101 is designed to the 2016 CBC. S-101 also lists the 2016 report as project 2209-CR (it is
  1536-CR).

### Findings review (2026-11-08)
Every Oaks finding was checked against the sheet images; rules fixed where a finding was wrong. No Gemini calls.
- Reference statuses now: view, sheet, not_in_set, detail_missing, `number_typo` (a number written short:
  L-2.5 or 2.50 for L-2.50, only when exactly one sheet fits; `detail_found` says if the detail is there),
  `unclear` (no sheet printed and no such view on this sheet, e.g. "SEE MI"; not a finding), discipline
  (not a finding) and `discipline_missing` (the set has no sheets of that discipline).
- A view with no letter label matches by its title ("TRAIL ACCESS PROFILE #1" = "...NO.1").
- Grounding of a reference first looks for a line holding the whole callout (touching the box), then the
  sheet number; this fixed callouts grounded on the line below. `_details` now splits "A AND B" (the
  regex held backspace characters instead of `\b`).
- Compare skips topics marked `compare: false` (defers_to). A report's own title in its reference list
  is not a citation (same date as the report).
- Frontend: compare rows that disagree with the same reports are one finding; seals are judged against
  the sheet date ("Expired when signed" vs "Seal has lapsed"), grouped per person and expiry; "No seal
  found" when other sheets are sealed; "Seal read differs" when one person's seal reads differently
  across sheets; checks on our own reading (number from image, view boxes overlap) are hidden;
  "possible missed references" is worded as a gap in the tool's reading.
- Oaks after: refs key 45/45, facts 76/76. Findings: 2 compare, 11 sheet missing, 24 detail not found,
  5 number written wrong, 2 discipline not in set, 3 lapsed seals, 1 no seal, 1 seal read differs,
  3 citations; all confirmed real on the images.
