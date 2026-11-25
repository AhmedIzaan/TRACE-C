# Agent plan: brainstorm and decisions so far

> **History only.** The current, agreed plan is `docs/AGENT_PLAN.md` (founders, revised 2026-11-25). Where this file and the plan differ, the plan wins.

Written 2026-11-23 for a later session. It records every agent design we considered, what we recommended, how we trimmed it, and the cleanup done on 2026-11-23. Nothing here is built yet unless marked **done**.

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

## 3. First recommendation (2026-11-23; replaced by §4 and then by AGENT_PLAN.md)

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

## 5. Cleanup and measuring done 2026-11-23

1. **Delete drift (done 2026-11-23).** Removed the v1 title-block and seal-batch Gemini paths (`pipeline/title_block.py`, half of `seals.py`) and the old tests that alone kept them alive (test11, test15); removed the dead region-OCR mode in `ingest.py`; the OCR docstring now says what the code does (OCR every page, on 2026-11-05 evidence). `sheets.discipline/revision/date` are now stored from the sheet read; `jobs.gemini_calls` now counts real requests. Kept on purpose: the `tables` table and the `recommendation` statement kind (the trimmed plan uses both). Fixed `validation/a2_score.py` (it crashed: `Path` not imported).
2. **Reliability (done 2026-11-23).** Gemini cache writes are atomic (`.part` + rename). Rerunning a step now also reruns every step after it (`jobs.with_later`, used by `/extract` and `/retry`): pages and documents cascade-delete what later steps built, so a lone rerun left missing or stale data. **Not done on purpose:** temperature 0 (Google says keep the Gemini 3 default 1.0, lower can loop; 3.6+ Flash ignores it; repeat runs already come from the cache); budget per call (G3 limits deferred to end of dev; overshoot is at most one step's calls).
3. **Measure (2026-11-23, no Gemini calls).**
   - Region reads vs notes split by rule inside the sheet read's notes boxes (Oaks, 51 notes regions = 51 calls): region reads 62/62 key notes, rule split 46/62 (74%). **Keep region reads**; tuning the rule further would be tuning on Oaks.
   - SGRCG structure score (dev API): documents 2/2, parts 8/8, sections 35/36, sheets 89/89, references 7/7, citations 3/3 (11 extra), notes 56/59. **But the dev SGRCG data is from an older pipeline** (regions are seals only, notes have no grounding info), so this does not measure today's code. A fair SGRCG score needs a re-extraction (Gemini calls; needs approval).
   - OCR only on low-text pages: not re-tested; the 2026-11-05 check already found rules miss ~13,000 words.

The founders reviewed the plan on 2026-11-24: `docs/AGENT_PLAN.md`.

## 6. Open decisions for founders (all answered 2026-11-24: AGENT_PLAN.md §13)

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

Never tried: Docling, layout models, Textract or Document AI, cheaper models (Qwen3-VL, GLM). Tide held-out run: never done. DECISIONS E2 said OCR runs only on pages without text; fixed 2026-11-24.

**Conclusion:** the big choices are measured and sound. The cost knobs (image sizes, quarters, text cap, batch size) were never measured. Next: (1) measure on fresh SGRCG and Tide runs; (2) ablate the cost knobs on Oaks (44 calls per variant); (3) answer keys for agents.

## 8. Agent design and founders' decisions (moved)

The agent design (written 2026-11-24 as a draft in commit `74b350c`) and the founders' decisions of 2026-11-24 were merged into **`docs/AGENT_PLAN.md`**, together with the fixes from a consistency review the same day:
- code checks run as a table of code rows, with `code_design_data` replacing `code_structural`;
- no "info" findings for passed rules: a coverage list instead;
- one owner per check, so the same value is not reported by three agents;
- a drawing value with condition `any` is compared with the strictest report value;
- look_again picks notes by the topic words in `fact_topics.yaml` and goes through the budget check;
- seeded cases per rule, and new agents run in shadow until they pass the bar;
- coordinates from the Census geocoder plus an applicant pin (decided 2026-11-24).

The earlier text is in git history (`74b350c`, `545ff4d`).

## 9. Critique and revision (2026-11-25)

The 2026-11-24 plan (git `386de4f`) was checked against the code and the fact list. Findings:
1. Its comparison rules would flag correct drawings: an `any` drawing value against the strictest report value; bearing compared without the report's allowed increases (`bearing_max`, `bearing_increase_*` are extracted); seismic values compared with "=" though higher is conservative.
2. look_again fired on every report value missing from the drawings, including values that never belong there.
3. Code rows' "applies when" needed facts we don't extract (occupancy, construction type, size, scope).
4. "Gemini flags which sections changed in a new edition" contradicts holding no code text.
5. A 90/80 bar on two real projects mostly measures made-up cases.
6. Hidden UI and data work (map pin, coverage screen, county values); barely any AI; large scope.

Revision, agreed by the founders: one table-driven `design_checks` agent instead of three; directional rules with allowances; `must_show` per row; "applies when" from the application form (it already asks occupancy, construction type, stories, area, risk category, foundation type); no AI step at first; look_again and site_hazard later, each on a measured condition; a person updates rows for a new edition; switch-on = all rule tests pass + zero wrong issues on real projects. Now `docs/AGENT_PLAN.md`.
