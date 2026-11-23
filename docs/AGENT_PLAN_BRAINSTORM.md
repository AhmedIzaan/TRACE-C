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

1. **Delete drift.** Dead code and never-filled fields; make OCR code and its comment agree.
2. **Reliability fixes.** Temperature 0 on Gemini calls; atomic Gemini cache writes; budget checked per batch, not per step; rerunning pages also reruns the steps after it.
3. **Measure before changing.** Score extraction on SGRCG with current settings; test whether region reads can be dropped (~66 calls on Oaks); test OCR only on low-text pages.

Then founders review the trimmed plan before any agent work.

## 6. Open decisions for founders

- Who writes answer keys for geotech and code findings (founders, or Claude drafts and founders confirm)?
- Sending site coordinates to the public USGS service: OK?
- Code text stays our own summaries (no ICC licence) for now?
- Every finding confirmed by a person, or auto-confirm a few safe checks?
- Structural + geotech only first, or other disciplines too?
- Deferred decisions H1, H3, H5, H8 in `docs/DECISIONS.md` follow from the answers above.
