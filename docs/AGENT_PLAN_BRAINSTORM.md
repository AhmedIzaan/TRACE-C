# Agent plan: brainstorm and decisions so far

Written 2026-11-23 for a later session. It records every agent design we considered, what we recommended, how we trimmed it, and what is being done now. Nothing here is built yet unless marked **done**.

Founder-facing versions with diagrams (Claude Docs):
- Options for AI agents and code checks: https://claude.ai/artifact/MogznFwo9dizRnps7Rwnh9
- How a plan review flows, end to end (Overview + Technical detail tabs): https://claude.ai/artifact/Kz8zPyS1LZrH9axxENdiS5

House rules still apply: no hardcoding from samples (Oaks, SGRCG are test data, Tide is held out), every Gemini call counted and approved first, every finding has a page and box, a person confirms every finding.

## 1. Where we are today (measured from the code)

- Six job steps: pages (PyMuPDF text + Tesseract OCR), documents (rules), sheets (Gemini sheet read + region read + grounding), reports (rules), facts (Gemini, text only, 33 topics in `pipeline/data/fact_topics.yaml`), agents (rules).
- Seven rule agents: references, seals, drawings_vs_reports, report_citations, completeness, sheet_index, code_structural. `ctx.llm` is empty; no agent calls a model.
- Code library: `config/code_library/` (IBC 2018/2021, ASCE 7-10/7-16, CBC, IRC), our own summaries, no code text.
- Scores: extraction only, on the tuning set (Oaks facts 76/76, refs 45/45). **No precision/recall for any agent. No answer keys for code findings. SGRCG has no facts key.**
- PageIndex trial ran 2026-11-06 (`cache/pageindex/oaks/`); rejected: tree follows note headings, not sheets.

## 2. Every design we considered

| Option | Idea | Verdict |
| --- | --- | --- |
| A. Rules only | Fixed Python checks over extracted facts (today) | Keep for checklist work: completeness, seals, sheet index |
| B. LLM judge + RAG | Model reads code text and decides pass/fail | Rejected alone: wrong clauses and citations, not repeatable |
| C. AI extracts, rules check | Gemini extracts facts with boxes; rules compare (2026-11-07 decision, design doc §9) | The base layer; keep |
| C2. AI extracts, AI agents check | Agents reason over extracted facts, not raw pages | Good for judgment checks only; errors compound; findings must cite facts used |
| D. One reasoning agent | One agent loops over tools (tree, search, crop) | Rejected as the whole review: costly, unpredictable, hard to score. Loops only inside a narrow, capped step |
| E. Agent finds, rule decides | AI gathers the two values with boxes; a rule compares | Recommended for geotech vs drawings and numeric code checks |
| F. Compiled code library | LLM drafts each clause as a check offline; an engineer approves; runtime picks applicable checks | Recommended long term; starts as our hand-written rule checks on the existing library |
| G. Multi-agent supervisor | Discipline specialists in parallel, then lead review | Use a light version as a fixed workflow (our `workflow.py`), not an LLM supervisor |
| H. Buy or partner | Outside engine (e.g. UpCodes) | Fallback only; no public accuracy data |
| PageIndex-style tree | Hierarchical index an agent navigates | Not adopted; our sheets/sections/links already give this |

Research basis (web, 2026-11-20): Wan et al. 2025 (agent + deterministic engine + RAG fallback), Madireddy et al. 2025 (LLM turns code clauses into checks), RAG hallucination noted as the main weakness; no public benchmark for US code checking.

## 3. First recommendation (2026-11-23)

Seven stages: intake and pages; sheets and reports; facts; site data (USGS); geotech vs drawings; code checks; routing, review and letter.

- Facts: add topics (frost depth, snow, live/dead/roof loads, settlement, groundwater, liquefaction), condition labels, boxes around the value, an "uncovered recommendations" pass.
- Site data: USGS/ASCE hazard lookup by coordinates as an independent check (decision H5).
- Geotech vs drawings: directional rules in config (drawing bearing <= report allowable, footing depth >= report minimum, f'c >= recommended), compare only same condition, missing values become "possible" findings, a capped look-again agent.
- Code checks: ~10 rule checks on the code library (edition, IBC 1603 design data, Fa/Fv, seismic chain, wind, snow, 1806.2, 1809 + frost, 1704/1705 special inspections, f'c vs exposure) plus a text-requirement agent that must cite library sections and only raises "possible".
- Routing: county admin table agent -> queue, fallback to lead review; every finding confirmed by a person.
- LangGraph inside the two AI agents only, behind `Agent.run`.

## 4. Trimmed plan (after the "cleaner over complicated" review)

| Part | First plan | Trimmed to |
| --- | --- | --- |
| LangGraph | Inside look-again and text agents | Not now. A plain Python function with a call cap; adopt LangGraph only if we need its saved state |
| Text-requirement agent | Build | Deferred until rule checks are proven |
| Condition labels | Free text | Fixed labels: footing type (continuous / isolated / mat / any), bearing material (native / fill / rock / any) |
| Uncovered recommendations | Extra Gemini pass | Rule: sentences in the report's recommendations section not used by any fact are listed for the reviewer |
| Comment letter | AI rephrasing, values locked | Template text first |
| Code checks | 10 at once | Start with 4-5 we have data for: edition, required design data, Fa/Fv, seismic chain, frost depth |
| Routing | With filters | Agent -> queue only |
| USGS | Lookup | Keep; store the answer; fail soft ("not checked"), never block |

Shape that stays: AI reads, rules decide, a person confirms.

## 5. Work in progress now (in this order)

1. **Delete drift (done 2026-11-23).** Removed the v1 title-block and seal-batch Gemini paths (`pipeline/title_block.py`, half of `seals.py`) and the old tests that alone kept them alive (test11, test15); removed the dead region-OCR mode in `ingest.py`; the OCR docstring now says what the code does (OCR every page, on 2026-11-05 evidence). `sheets.discipline/revision/date` are now stored from the sheet read; `jobs.gemini_calls` now counts real requests. Kept on purpose: the `tables` table and the `recommendation` statement kind (the trimmed plan uses both). Fixed `validation/a2_score.py` (it crashed: `Path` not imported).
2. **Reliability (done 2026-11-23).** Gemini cache writes are atomic (`.part` + rename). Rerunning a step now also reruns every step after it (`jobs.with_later`, used by `/extract` and `/retry`): pages and documents cascade-delete what later steps built, so a lone rerun left missing or stale data. **Not done on purpose:** temperature 0 (Google says keep the Gemini 3 default 1.0, lower can loop; 3.6+ Flash ignores it; repeat runs already come from the cache); budget per call (G3 limits deferred to end of dev; overshoot is at most one step's calls).
3. **Measure (2026-11-23, no Gemini calls).**
   - Region reads vs notes split by rule inside the sheet read's notes boxes (Oaks, 51 notes regions = 51 calls): region reads 62/62 key notes, rule split 46/62 (74%). **Keep region reads**; tuning the rule further would be tuning on Oaks.
   - SGRCG structure score (dev API): documents 2/2, parts 8/8, sections 35/36, sheets 89/89, references 7/7, citations 3/3 (11 extra), notes 56/59. **But the dev SGRCG data is from an older pipeline** (regions are seals only, notes have no grounding info), so this does not measure today's code. A fair SGRCG score needs a re-extraction (Gemini calls; needs approval).
   - OCR only on low-text pages: not re-tested; the 2026-11-05 check already found rules miss ~13,000 words.

Then founders review the trimmed plan before any agent work.

## 6. Open decisions for founders

- Who writes answer keys for geotech and code findings (founders, or Claude drafts and founders confirm)?
- Sending site coordinates to the public USGS service: OK?
- Code text stays our own summaries (no ICC licence) for now?
- Every finding confirmed by a person, or auto-confirm a few safe checks?
- Structural + geotech only first, or other disciplines too?
- Deferred decisions H1, H3, H5, H8 in `docs/DECISIONS.md` follow from the answers above.

## 7. Why the pipeline is built as it is (history check, 2026-11-23)

| Step | Choice | Recorded evidence |
| --- | --- | --- |
| Pages | OCR every page | Low-text-only rule missed ~13,000 words; OCR recovered missed text SGRCG 27% -> 100%, Oaks 64% -> 99% (`cdb674b`, 2026-11-05) |
| Pages | psm 3, confidence 60/30, DPI rule | psm 3 less junk than psm 11 (no numbers); thresholds and DPI: no recorded measurement |
| Sheets | Gemini sheet read replaced v1 rules (2026-11-07, design doc §9) | Refs 35/45 -> 45/45, title bubbles no longer read as refs, notes 144 -> 447 (62/62 key), index 50/50, views 43/43 (`f891c0f`) |
| Sheets | 4 quarter images | Kept over a 1-page PDF input (2-call trial: PDF missed small text, misread a seal date). 3000/2400 px and 8% overlap: **no measurement** |
| Sheets | Our text lines sent to Gemini (cap 1500) | Design rule "our text stays the source". **No measurement that it helps; no reason for 1500** |
| Sheets | Region read per notes/table block | 62/62 vs rule split 46/62 (2026-11-23); table cells 14/14, 15/15 |
| Facts | Text-only Gemini, 16k-char batches | Oaks 76/76, 0 wrong, 15 calls. **No reason recorded for text-only or 16k** |
| Cost | | ~$0.018 per sheet, ~$1-1.50 per project, Oaks 125 calls; Gemini prices double 2027-01-01 |

Never tried: Docling, layout models, Textract or Document AI, cheaper models (Qwen3-VL, GLM). Tide held-out run: never done. Stale: DECISIONS E2 still says OCR runs only on pages without text.

**Conclusion:** the big choices are measured and sound. The cost knobs (image sizes, quarters, text cap, batch size) were never measured. Next: (1) measure on fresh SGRCG and Tide runs; (2) ablate the cost knobs on Oaks (44 calls per variant); (3) answer keys for agents.

## 8. Agent design plan (draft for founders, 2026-11-24; nothing built)

**Rule of the design:** AI reads, rules decide, a person confirms. Every agent sits behind `Agent.run(ctx, config)` and writes findings with evidence (page + box) and a fingerprint. An AI step may find a value; only a rule may say pass or fail. Anything the AI alone says is "possible", never "issue".

### 8.1 Agents (structural + geotech first)

| Agent | Kind | Job | Uses AI? |
| --- | --- | --- | --- |
| references, seals, report_citations, completeness, sheet_index | Checklist (exist today) | Unchanged; get answer keys and scores | No |
| **geotech_vs_drawings** (replaces drawings_vs_reports) | Rules from a YAML table | Drawing values meet the report's limits, same condition only | No |
| **look_again** | Capped helper | When a value the report sets is missing on the drawings, search our text once more | Yes, text only, capped |
| **code_design_data** | Rules on the code library | 4-5 code checks (8.3) | No |
| **site_hazard** | Lookup + rule | USGS values for the site vs the drawing values | No (public web service) |

Deferred: text-requirement agent, other disciplines, AI wording in the letter, LangGraph.

### 8.2 geotech_vs_drawings

One YAML row per rule, so adding a rule is config, not code:

```
- topic: allowable_bearing
  drawing: design value        # what the drawings use
  report: limit                # what the report allows
  must: drawing <= report
  match_on: [footing_type, bearing_material]   # fixed labels: continuous|isolated|mat|any ; native|fill|rock|any
  tolerance: 0.5%
```

First rules: bearing (<=), footing depth (>=), footing width (>=), passive / active pressure (<= / >=), friction coefficient (<=), f'c (>=), site class and seismic values (=).

Outcomes:
- **issue**: same condition, rule broken ("Drawings use 3,000 psf; report allows 2,500 psf for continuous footings on native soil").
- **possible**: the report sets a value the drawings never state (after look_again); the condition is unclear; the report "defers to" another document.
- **info**: rule met (shown on request, not in the letter).

### 8.3 code_design_data (first checks)

| Check | Rule | Data |
| --- | --- | --- |
| Edition | Code edition on drawings = the county's adopted edition | Fact `code_edition` + county setting |
| Design data present | The IBC 1603 list is on the drawings (loads, snow, wind, seismic, soil) | Facts per topic + library list |
| Fa / Fv | Match the ASCE table for the site class and Ss / S1 | Library table |
| Seismic chain | SMS = Fa x Ss, SDS = 2/3 SMS, ...; SDC from SDS / SD1 + risk category | Exists today; keep |
| Frost depth | Footing depth >= the county's frost depth | County setting (new) |

Every code finding names its library section (our summary), never code text.

### 8.4 look_again (the only AI agent for now)

- Trigger: geotech_vs_drawings finds a report value with no drawing value.
- Ask: one text-only Gemini call with the general-notes and foundation text of that set: "Is there a value for <topic>? Quote it exactly."
- Accept only if the quote is in our text and the value is in the quote (the same checks as facts). Then the rule decides.
- Cap: 1 call per missing topic, at most 10 per project. Over the cap the finding stays "possible".
- The finding shows "found on a second look", so the reviewer knows.

### 8.5 site_hazard

Project address -> coordinates -> USGS design maps (Ss, S1, SDS, SD1) for the code edition and site class. Stored once per project as reference values. A drawing value off by more than the tolerance is "possible". If the service fails: "not checked", and the review never waits for it.

### 8.6 Routing and people

A county table maps each agent to a queue (geotech -> geotech reviewer, code -> plans examiner); the fallback is lead review. The workflow engine stays as is. Every finding is confirmed, edited or dismissed by a person; decisions survive reruns (today's `finding_decisions`).

### 8.7 How we know it works

- Answer keys of expected findings (kind + keys + page) per project. Oaks and SGRCG for tuning; Tide once, at the end.
- Score each agent's precision and recall. Suggested bar to switch an agent on: recall >= 90% on issues, precision >= 80%.
- The rule agents stay running until a replacement beats them on the keys.

### 8.8 Cost per project

Rule agents: 0 calls. look_again: <= 10 text-only calls (cents). USGS: free. New fact topics and condition labels: one facts rerun (about 15 calls on Oaks; count before running).

### 8.9 Build order (when building starts)

1. Answer keys for findings (Oaks, SGRCG).
2. New fact topics + condition labels + value boxes (facts rerun; count calls first).
3. geotech_vs_drawings rules table.
4. code_design_data checks + county settings (adopted edition, frost depth).
5. site_hazard.
6. look_again.
7. Tide final check.

### 8.10 Verdicts needed

1. Who writes the finding answer keys: founders, or Claude drafts and founders confirm?
2. Condition labels: is footing type + bearing material enough to start?
3. Severity: does "report value missing on drawings" count as an issue or a possible?
4. Switch-on bar (90% recall / 80% precision): OK?
5. USGS lookup with the site address: OK to send coordinates to a public service?
6. Frost depth and adopted edition: set by the county admin in settings?

## 9. Founders' decisions and additions (2026-11-24)

The founders accepted every recommendation. §8 is the agent design; this section adds code management, the graph verdict, the extraction changes and the decisions. Where §8 and earlier notes differ, §8 wins: look_again is **text only**, 1 call per missing topic, at most 10 per project (an earlier note said up to 3 image calls per value; §8's version is cheaper and reuses the fact checks).

### 9.1 Code management

A **prepared table of checks**; nothing searches the code at review time.
1. **Edition per county:** adopted editions + amendments + effective date (T2.7, `adopted_codes`); the application date picks the edition. County values (frost depth, ground snow, wind speed) are pre-filled by us from public sources and confirmed by the county admin at setup.
2. **Applies when:** each row has conditions on project facts (occupancy, construction type, risk category, SDC, height/area, foundation type, scope).
3. **Kinds:** numeric (rule compares facts), must-be-shown (rule checks a fact exists), judgment (not automated; on the reviewer checklist with the section named).
4. **Row:** section -> applies when -> facts needed -> rule -> finding sentence. Example: IBC 2021 1809.4; applies when foundation = shallow; needs footing_depth (drawings), frost_depth (county value or report); rule footing_depth >= frost_depth. Builds on the existing library entries (`key_values.fact_topics`).
5. **Run:** pick edition -> filter rows -> look up facts -> pass / issue / can't check (value missing) -> finding cites the section (`code_ref`). A **coverage list** shows checked, applied-but-not-checkable, and judgment rows.
6. **Building the table:** scope structural + geotech (IBC ch. 16-19, ASCE 7 ch. 11, 12, 20; roughly 100-200 sections, perhaps a third rule-checkable). Gemini drafts rows offline; **an engineer approves every row** before it goes live; rows are in git with a test case. New edition: copy rows, AI flags changed sections, the engineer re-approves those. County amendments override base rows. Rows hold our summary, values and section number, never code text (no ICC licence).

### 9.2 Knowledge graph / PageIndex

Not adopted. Our Postgres tables already form a graph (sheet -> view -> callout -> detail; report -> section -> fact; finding -> facts -> code row). GraphRAG would add many Gemini calls and a second datastore outside row-level security; PageIndex failed its 2026-11-06 trial. Three missing **links** go into the existing tables instead: element linking (E8), fact -> what it applies to (E2), code row -> related rows (8.2).

### 9.3 Extraction changes

| # | Change | Decision |
| --- | --- | --- |
| E1 | New fact topics: frost depth, snow, live/dead/roof loads, settlement, groundwater, liquefaction | Yes |
| E2 | Fixed condition labels on facts: footing type (continuous / isolated / mat / any), bearing material (native / fill / rock / any) | Yes |
| E3 | Box around the value, not the whole note (rule) | Yes |
| E4 | Read report tables and appendices for facts | Measure first |
| E5 | Site address + coordinates stored at intake | Yes |
| E6 | List report recommendations no fact used (rule) | Later |
| E7 | Cheaper sheet-read settings (fewer quarters, smaller images, fewer text lines); 44 calls per variant on Oaks | Optional, before the 2027-01-01 price rise |
| E8 | Element linking: plan tag F1 <-> footing schedule row <-> detail | After the first geotech checks show which elements they need |

These sit inside §8.9's build order: E1 + E2 + E3 at step 2, E5 before step 5 (site_hazard), E4 and E6 after step 6, E8 after the first geotech checks, E7 any time before the 2027-01-01 price rise (44 calls per variant, approve first).

### 9.4 Decisions

| # | Decision | Answer |
| --- | --- | --- |
| 1 | Who writes the finding answer keys | Claude drafts, founders confirm |
| 2 | Site coordinates to the public USGS service | Yes (coordinates only) |
| 3 | Code text | Our own summaries and values; no ICC licence for now |
| 4 | A person confirms every finding | Yes in v1; auto-confirm only after accuracy is proven |
| 5 | First scope | Structural + geotech |
| 6 | Who approves code rows | Claude drafts the rows for testing; founders (or an engineer they choose) edit and approve them later. Each row has `status: draft` or `approved`, plus who approved it and when. Draft rows run in tests and in dev; their findings are marked "draft rule" and never go into a letter to an applicant. Before a county goes live, every row it uses must be `approved` |
| 7 | County values (frost depth, snow, wind, adopted edition) | We pre-fill from public sources; the county admin confirms in settings |
| 8 | Extraction changes | As in 9.3 |
| 9 | Gemini spend for measuring | Count SGRCG's calls first (free), then approve (up to ~215); Tide once, at the end |

§8.10's verdicts 2-4 (condition labels enough to start, "report value missing on drawings" = possible, switch-on bar 90% recall / 80% precision) follow these recommendations but were not asked of the founders one by one; **confirm before building.**
