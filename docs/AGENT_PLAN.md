# Agent plan

Status: **agreed by the founders 2026-11-24; planning only, nothing below is built.** This is the one current plan for agents, code checks and the extraction changes they need. How we got here (every option, the first and trimmed plans, the pipeline history) is in `docs/AGENT_PLAN_BRAINSTORM.md`. The agent interface and its rules are in `docs/AGENTS.md`; they still hold.

House rules: no hardcoding from samples (Oaks and SGRCG are test data; Tide is held out); every Gemini call is counted and approved before a run; every finding points to a page and box; a person confirms every finding.

## 1. The idea

**AI reads, rules decide, a person confirms.**
- Gemini pulls values out of the documents (extraction). An AI step may also *find* a value later (look_again), but **only a rule says pass or fail**.
- Anything the AI alone says is "possible", never "issue".
- The order of work is the fixed workflow (`backend/app/workflow.py`), not an AI supervisor.
- Every agent sits behind `Agent.run(ctx, config)` and writes findings with evidence and a fingerprint (`docs/AGENTS.md` §2-4).

## 2. Agents (structural + geotech first)

| Agent | Kind | Job | AI? | Today |
| --- | --- | --- | --- | --- |
| completeness, sheet_index, references, seals, report_citations | Checklist rules | Unchanged; get answer keys and scores | No | Built |
| **geotech_vs_drawings** | Rules from a YAML table (§4) | Drawing values meet the report's limits, like with like | Uses look_again | Replaces `drawings_vs_reports` |
| **code_design_data** | Runs the code rows (§6) | Drawing values and contents meet the adopted code | No | Replaces `code_structural`; its seismic chain becomes one row |
| **site_hazard** | Lookup + rule (§7) | USGS design values for the site vs the drawing values | No (public web service) | New |

**look_again** (§5) is a capped helper inside geotech_vs_drawings, not an agent of its own.

Deferred: an AI agent for text requirements, other disciplines (`code_residential`, `house_foundation` in AGENTS.md §5), LangGraph, AI wording in the comment letter.

## 3. Findings: severity, ownership, coverage

**Severity**
- **issue**: a rule is broken on the same condition, with values from both sides.
- **possible**: the report sets a value the drawings never state (after look_again); the condition is unclear; the report "defers to" another document; any value found only by AI; a USGS value that differs; a finding from a **draft** code row (§6).
- No "info" findings for rules that pass: those go on the **coverage list** (§6.5).

**One owner per check**, so one wrong value is not reported three times:

| Question | Owner |
| --- | --- |
| Does the drawing value meet the report's value (bearing, depths, pressures, f'c, site class, Ss/S1, SDS/SD1 as stated in the report)? | geotech_vs_drawings |
| Does the drawing value match the USGS map value for the site? | site_hazard |
| Are the code calculations and contents right (edition, design data shown, Fa/Fv from the table, SMS/SDS chain, SDC, frost depth)? | code_design_data |

Findings about the same value from different owners share a `group_key` and are shown as one group.

## 4. geotech_vs_drawings

One YAML row per rule, so adding a rule is config, not code:

```
- topic: allowable_bearing
  drawing: design value        # what the drawings use
  report: limit                # what the report allows
  must: drawing <= report
  match_on: [footing_type, bearing_material]   # continuous|isolated|mat|any ; native|fill|rock|any
  tolerance: 0.5%
```

First rules: bearing (<=), footing depth (>=), footing width (>=), passive / active pressure (<= / >=), friction coefficient (<=), f'c (>=), site class and seismic values as stated in the report (=).

Matching:
- Compare only facts with the same condition labels (E2).
- A drawing value labelled `any` (the drawing does not say which footing or soil) is compared with the **strictest** report value for that topic.
- Compare with the latest report; an older report's value is context (today's `fact_read.compare` already tells latest from older).

Example issue: "Drawings use 3,000 psf; the report allows 2,500 psf for continuous footings on native soil."

## 5. look_again (the only AI step for now)

- **Trigger:** a report value with no drawing value for that topic.
- **Text sent:** the drawing notes whose heading or text contains the topic's words and aliases from `pipeline/data/fact_topics.yaml` (config, never phrases from a sample).
- **Ask:** one text-only Gemini call: "Is there a value for <topic>? Quote it exactly."
- **Accept** only if the quote is in our text and the value is in the quote (the same checks as facts). Then the rule decides.
- **Cap:** 1 call per missing topic, at most 10 per project. Over the cap the finding stays "possible".
- **Budget:** when look_again is on, the agents step goes through the county budget check like the sheets and facts steps (today only those two are checked).
- Cached like every Gemini call, so a rerun gives the same answer. The finding says "found on a second look".

## 6. Code checks and how codes are managed

A **prepared table of code rows**; nothing searches the code at review time.

### 6.1 Which code applies
The county's adopted editions, local amendments and effective dates (T2.7, `ctx.application["adopted_codes"]`); the application date picks the edition. County values (frost depth, ground snow load, design wind speed) are pre-filled by us from public sources and confirmed by the county admin in settings.

### 6.2 Which rows apply
Each row has **applies when** conditions on project facts: occupancy, construction type, risk category, seismic design category, height and area, foundation type (shallow, deep, mat), scope (new, addition, retaining wall).

### 6.3 Three kinds of row
- **Numeric:** a rule compares facts (footing depth >= frost depth).
- **Must be shown:** a rule checks a fact exists (design loads listed on the drawings, IBC 1603).
- **Judgment:** not automated; it appears on the reviewer's checklist with the section named.

### 6.4 A row

```
- id: ibc2021-1809.4-frost
  code: IBC
  edition: "2021"
  section: "1809.4"
  title: Frost protection
  summary: our own words (no code text)
  kind: numeric
  applies_when: {foundation: shallow}
  needs: [footing_depth (drawings), frost_depth (county value; the report's if deeper)]
  rule: footing_depth >= frost_depth
  finding: "Footing depth {footing_depth} is less than the frost depth {frost_depth} (IBC 1809.4)"
  status: draft            # draft | approved
  approved_by: null
  approved_at: null
  tests: [a case that passes, a case that fails]
```

Rows build on the existing library entries (`config/code_library/`, `key_values.fact_topics`); a row may name related rows (IBC 1613 -> ASCE 7 ch. 11 -> ch. 12) so a check can follow the chain.

### 6.5 What happens in a review
Pick the edition -> keep the rows that apply -> look up the facts each needs -> pass, issue, or "can't check: value missing" -> findings cite the section (`code_ref`). The **coverage list** shows which rows passed, which applied but could not be checked, and which need the reviewer's judgment.

### 6.6 First rows

| Row | Rule | Data |
| --- | --- | --- |
| Edition | Code edition on the drawings = the county's adopted edition | Fact `code_edition` + `adopted_codes` |
| Design data shown | The IBC 1603 list is on the drawings (loads, snow, wind, seismic, soil) | Facts per topic + the library list |
| Fa / Fv | Match the ASCE 7 table for the site class and Ss / S1 | Library table (values only) |
| Seismic chain | SMS = Fa x Ss, SDS = 2/3 SMS, ...; SDC from SDS / SD1 + risk category | From today's `code_structural` |
| Frost depth | Footing depth >= frost depth | County value (E1 adds the report's) |

### 6.7 Who writes and approves rows
- **Claude drafts the rows** for testing (`status: draft`). Founders, or an engineer they choose, edit and approve them later.
- Draft rows run in tests and in dev. Their findings are "possible", marked "draft rule", and **never go into a letter to an applicant**.
- Before a county goes live, every row it uses must be `approved`.
- Scope: structural + geotech (IBC ch. 16-19, ASCE 7 ch. 11, 12, 20; roughly 100-200 sections, perhaps a third rule-checkable). Grow by priority from the first rows.
- New edition: copy the rows; Gemini flags which sections changed; those rows go back to `draft` until approved again. County amendments override base rows.
- Rows hold our summary, values and the section number, never code text (no ICC licence; P11).

## 7. site_hazard

- **Coordinates:** the applicant drops a pin on a map, pre-placed from the address by the free US Census geocoder, so only the address goes out and the applicant confirms the spot. Stored at intake (E5).
- **Lookup:** USGS design values (Ss, S1, SDS, SD1) for the coordinates, the ASCE 7 edition the county's code adopts (`codelib.adopted_asce7`) and the site class from the report. Stored once per project as reference values.
- A drawing value off by more than the tolerance is "possible".
- If there is no site class, no coordinates, or the service fails: "not checked". The review never waits for it.

## 8. Routing and people

- A county table maps each agent to a queue (geotech -> geotech reviewer, code -> plans examiner); the fallback is lead review. The workflow engine stays as it is.
- Every finding is confirmed, edited or dismissed by a person; decisions survive reruns (today's `finding_decisions`). No auto-confirm in v1.
- The comment letter uses template text from confirmed findings; draft-rule findings are never in it.

## 9. Extraction changes

| # | Change | Decision | Build step |
| --- | --- | --- | --- |
| E1 | New fact topics: frost depth, snow, live / dead / roof loads, settlement, groundwater, liquefaction | Yes | 2 |
| E2 | Fixed condition labels on facts: footing type (continuous / isolated / mat / any), bearing material (native / fill / rock / any) | Yes | 2 |
| E3 | Box around the value, not the whole note (rule) | Yes | 2 |
| E4 | Read report tables and appendices for facts | Measure first | 7 |
| E5 | Site address + coordinates at intake | Yes | 5 |
| E6 | List report recommendations no fact used (rule) | Later | 7 |
| E7 | Cheaper sheet-read settings (fewer quarters, smaller images, fewer text lines); 44 calls per variant on Oaks | Optional, before the 2027-01-01 price rise | Any time, approve first |
| E8 | Element linking: plan tag F1 <-> footing schedule row <-> detail | After the first geotech checks show which elements they need | After 3 |

E1 and E2 change the facts prompt, so the facts step is paid again once per project (about 15 calls on Oaks); count before running.

**No knowledge graph database and no PageIndex tree.** Our Postgres tables already link sheets, views, callouts, details, reports, sections, facts, findings and code rows. GraphRAG would add many Gemini calls and a second datastore outside row-level security; PageIndex failed its 2026-11-06 trial. The missing links (E2, E8, related code rows) go into the existing tables.

## 10. How we know it works

1. **Finding kinds and keys first.** Each new agent's kinds and fingerprint keys are written down before any answer key or rule.
2. **Answer keys before rules.** Claude drafts the expected findings (kind + keys + page) for Oaks and SGRCG before writing the rules, so the rules are not graded against their own output; founders confirm.
3. **Seeded cases.** Each rule and code row also gets made-up cases (a value changed so the rule must fire, and one where it must not). Real projects have few true mismatches, so the real keys alone are too small to score on.
4. **Switch-on bar:** recall >= 90% on issues and precision >= 80%, on real keys and seeded cases together.
5. **Shadow first.** A new agent runs in dev and in the score run only, hidden from reviewers, while the agent it replaces keeps running. It replaces the old one once it beats it on the keys and passes the bar.
6. **Fresh SGRCG.** The dev SGRCG data is from an older pipeline: count its calls first (free), then founders approve the run (up to about 215 calls).
7. **Tide once, at the end**, as the held-out check.

## 11. Cost per project

Rule agents: 0 calls. look_again: at most 10 text-only calls (cents). USGS and the Census geocoder: free. Extraction today: about $1-1.50 per project (Oaks: 125 calls); Gemini prices double on 2027-01-01. E7 is how we would cut the sheet-read cost.

## 12. Build order (when building starts)

1. Finding kinds and keys, answer keys (Oaks, SGRCG) and seeded cases.
2. E1 + E2 + E3 (facts rerun; count calls first).
3. geotech_vs_drawings rules table, in shadow.
4. Draft code rows + code_design_data + county settings (adopted edition, frost depth), in shadow.
5. E5 + site_hazard.
6. look_again (with the budget check).
7. E4, E6.
8. Switch on the agents that pass the bar; update AGENTS.md §5 and DECISIONS.md.
9. Tide final check.

E7 any time (approve each variant); E8 after step 3.

## 13. Decisions

| # | Decision | Answer (2026-11-24) |
| --- | --- | --- |
| 1 | Who writes the finding answer keys | Claude drafts, founders confirm |
| 2 | Site coordinates to the public USGS service | Yes (coordinates only) |
| 3 | Code text | Our own summaries and values; no ICC licence for now |
| 4 | A person confirms every finding | Yes in v1; auto-confirm only after accuracy is proven |
| 5 | First scope | Structural + geotech |
| 6 | Who writes and approves code rows | Claude drafts for testing; founders (or an engineer they choose) approve later (§6.7) |
| 7 | County values (frost depth, snow, wind, adopted edition) | We pre-fill from public sources; the county admin confirms in settings |
| 8 | Extraction changes | As in §9 |
| 9 | Gemini spend for measuring | Count first, then approve; Tide once, at the end |
| 10 | Condition labels | Two to start: footing type and bearing material (E2); add one only when a real case needs it |
| 11 | Report value missing on the drawings | "Possible", not "issue" (§3) |
| 12 | Switch-on bar | Recall >= 90% on issues, precision >= 80%, on real keys and seeded cases together (§10) |
| 13 | Site coordinates | US Census geocoder places a pin from the address; the applicant confirms it on a map; the address goes to the Census service (§7) |

All decisions are made. Gemini runs still need a call count and approval each time (decision 9).
