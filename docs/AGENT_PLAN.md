# Agent plan

Status: **revised 2026-11-25 after a critique of the 2026-11-24 plan; agreed by the founders; planning only, nothing below is built.** This is the one current plan for agents, design checks and the extraction changes they need. The 2026-11-24 version, the critique and every earlier option are in `docs/AGENT_PLAN_BRAINSTORM.md` (history) and git history. The agent interface and its rules are in `docs/AGENTS.md`; they still hold.

House rules: no hardcoding from samples (Oaks and SGRCG are test data; Tide is held out); every Gemini call is counted and approved before a run; every finding points to a page and box; a person confirms every finding.

## 1. The idea

**AI reads, rules decide, a person confirms.**
- Gemini pulls values out of the documents (extraction). **Only a rule says pass or fail.**
- No AI step inside the agents to start. One is added only when a measurement shows it pays (§8).
- The order of work is the fixed workflow (`backend/app/workflow.py`), not an AI supervisor.
- Every agent sits behind `Agent.run(ctx, config)` and writes findings with evidence and a fingerprint (`docs/AGENTS.md` §2-4).

## 2. Agents

| Agent | Job | Today |
| --- | --- | --- |
| completeness, sheet_index, references, seals, report_citations | Checklist rules; unchanged; get answer keys and scores | Built |
| **design_checks** | Runs one table of check rows (§3): drawing values against the geotech report, the code and the county's values | New; replaces `drawings_vs_reports` and `code_structural` |

One engine, one row format, one set of tests. Adding a check is adding a row. Each row names its discipline, so findings still route to the geotech or structural queue.

## 3. Check rows

```
- id: geo-bearing
  title: Allowable bearing
  discipline: geotech
  topic: allowable_bearing              # fact topic (pipeline/data/fact_topics.yaml)
  limit_from: report                    # report | code | county
  direction: drawing_max                # drawing_max (drawing <= limit) | drawing_min (drawing >= limit) | same
  match_on: [footing_type, bearing_material]
  allowance: [bearing_max, bearing_increase_depth, bearing_increase_width]   # report topics that can raise the limit
  must_show: true                       # the value must be on the drawings
  applies_when: {foundation_type: [spread_footings, mat_slab]}   # application form answers
  tolerance: 0.5%
  code_ref: null                        # code rows: {code, edition, section}
  finding: "Drawings use {drawing}; the report allows {limit} for {condition}"
  status: draft                         # draft | approved
  approved_by: null
  tests: [a case that passes, a case that fails]
```

- **limit_from**: `report` = the latest geotech report (an older report's value is context); `code` = a value or table in our code library (`config/code_library/`); `county` = a county setting (frost depth, snow load, wind speed, adopted edition).
- **applies_when** reads the **application form** (`ctx.application`): project type, occupancy, construction type, stories, building area, risk category, foundation type. These are already collected; no extraction is needed.
- Code rows hold our summary, values and the section number, never code text (P11).

## 4. How a row decides

| Case | Result |
| --- | --- |
| Drawing breaks the limit for the same condition, no allowance applies | **issue** |
| Drawing has no condition (`any`) and breaks some report values but not all | possible |
| Drawing breaks the basic limit but the report allows increases (`allowance`) | possible ("check the increases"); **issue** only above `bearing_max` or when no increase is allowed |
| Seismic values (Ss, S1, SDS, SD1) | `drawing_min`: the drawing must be at least the report or computed value; higher is a conservative choice, not an error |
| Site class differs from the report | possible |
| Code edition on the drawings | `same` as the county's adopted edition |
| `must_show` and no drawing value | possible: "not found on the drawings" |
| No `must_show` and no drawing value | nothing (report values that never belong on drawings make no noise) |
| A value from a **draft** row | possible, marked "draft rule", never in a letter to an applicant |
| A needed fact or form answer missing | "not checked" on the coverage list |

The **coverage list** for each run stores which rows passed, which applied but could not be checked, and which were judgment rows for the reviewer. The engine stores it now; the screen comes later.

Judgment rows (code requirements a rule cannot check) are listed on the reviewer's checklist with the section named. They are not automated.

## 5. First rows

| Row | Rule | Limit from |
| --- | --- | --- |
| Bearing | drawing_max, with allowance | report |
| Footing depth, footing width | drawing_min | report |
| Passive pressure, friction | drawing_max | report |
| Active pressure | drawing_min | report |
| f'c | drawing_min | report |
| Ss, S1, SDS, SD1 | drawing_min | report |
| Site class | same (possible) | report |
| Seismic chain (SMS = Fa x Ss, SDS = 2/3 SMS, SDC) | computed | code (from today's `code_structural`) |
| Fa / Fv | same as the ASCE 7 table for site class and Ss / S1 | code |
| Design data shown (IBC 1603) | must_show per topic | code |
| Edition | same | county |
| Frost depth | drawing_min | county (the report's if deeper) |

Scope: structural + geotech (IBC ch. 16-19, ASCE 7 ch. 11, 12, 20). Grow by priority from these rows.

## 6. Who writes and approves rows

- **Claude drafts the rows** (`status: draft`); founders, or an engineer they choose, edit and approve them.
- Before a county goes live, every row it uses must be `approved`.
- **New code edition:** a person copies the rows, updates the changed sections, and approves them again. (No AI step: we hold no code text to compare.)
- County amendments override base rows.

## 7. Extraction changes

| # | Change | When |
| --- | --- | --- |
| E2 | Fixed condition labels on facts: footing type (continuous / isolated / mat / any), bearing material (native / fill / rock / any) | Build step 4 |
| E3 | Box around the value, not the whole note (rule) | Build step 4 |
| E1 | Only the new topics a row uses: frost depth, snow, live / dead / roof loads | Build step 4 |
| E1 rest | Settlement, groundwater, liquefaction | When a row needs them |
| E4 | Report tables and appendices | Measure first, later |
| E5 | Site coordinates at intake | With site_hazard, later |
| E6 | Report recommendations no fact used (rule) | Later |
| E7 | Cheaper sheet-read settings; 44 calls per variant on Oaks | Optional, before the 2027-01-01 price rise; approve each |
| E8 | Element linking: plan tag <-> footing schedule row <-> detail | When rows need per-element values |

The facts rerun for E1-E3 is about 15 calls on Oaks; count first and approve.

**No knowledge graph database and no PageIndex tree.** Our Postgres tables already link sheets, notes, reports, sections, facts and findings. The missing links go into the existing tables.

## 8. Later, each only when its condition is met

| Item | Condition | Notes |
| --- | --- | --- |
| **look_again** (one text-only Gemini call to find a value the facts missed) | Measured: many "not found on the drawings" results are extraction misses | Only for `must_show` rows; quote must be in our text; max 10 calls per project; goes through the county budget check; result is possible |
| **site_hazard** (USGS Ss/S1/SDS/SD1 for the site) | Core rows switched on | Coordinates: Census geocoder places a pin from the address, the applicant confirms it on the map (E5 + applicant UI); stored once; fails soft ("not checked"); differences are possible |
| **Text-requirement AI agent** | Rules proven on real projects | Must cite a library section and evidence; possible only |
| Coverage list screen, per-element checks (E8), E4, E6 | When the rows need them | |

## 9. How we know it works

1. **Finding kinds and keys first**, written down before any answer key or row.
2. **Answer keys before rows.** Claude drafts the expected findings for Oaks and SGRCG; founders confirm (the only check on Claude grading its own rules).
3. **Rule tests:** every row has a made-up passing and failing case. **All must pass**, like unit tests.
4. **Real projects:** **zero wrong "issue" findings** on Oaks and SGRCG, and `design_checks` finds at least what the old agents found. Real issues found are reported as a count; no percentage target, because two projects give too few cases.
5. **Shadow first:** `design_checks` runs in dev and the score run only, next to the old agents, until it meets point 4. Then it replaces them.
6. **Fresh SGRCG:** the dev SGRCG data is from an older pipeline; count calls first (up to about 215), then approve.
7. **Tide once, at the end**, as the held-out check.

## 10. Cost

`design_checks`: 0 Gemini calls. Extraction today: about $1-1.50 per project (Oaks 125 calls); Gemini prices double on 2027-01-01. Later items: look_again at most 10 small calls; USGS and the Census geocoder are free.

## 11. Build order

1. Row format, engine and rule tests (no Gemini).
2. Finding kinds; answer keys for Oaks and SGRCG (Claude drafts, founders confirm).
3. Move today's `drawings_vs_reports` and `code_structural` checks into rows; run in shadow next to them.
4. E2 + E3 + needed E1 topics (facts rerun; count calls, approve).
5. New rows: frost depth, design data shown, Fa / Fv, edition; county settings for frost depth and edition.
6. Switch on when §9 point 4 is met; update AGENTS.md §5 and DECISIONS.md.
7. Later items (§8), each when its condition is met.
8. Tide final check.

## 12. Decisions

| # | Decision | Answer |
| --- | --- | --- |
| 1 | Who writes the finding answer keys | Claude drafts, founders confirm (2026-11-24) |
| 2 | Site coordinates to the public USGS service | Yes, coordinates only (2026-11-24); used when site_hazard is built |
| 3 | Code text | Our own summaries and values; no ICC licence for now (2026-11-24) |
| 4 | A person confirms every finding | Yes in v1 (2026-11-24) |
| 5 | First scope | Structural + geotech (2026-11-24) |
| 6 | Who writes and approves rows | Claude drafts, founders or their engineer approve; a person updates rows for a new edition (2026-11-24, revised 2026-11-25) |
| 7 | County values | We pre-fill from public sources; the county admin confirms in settings (2026-11-24) |
| 8 | Gemini spend | Count first, then approve; Tide once, at the end (2026-11-24) |
| 9 | Condition labels | Two to start: footing type, bearing material (2026-11-24) |
| 10 | Value the drawings must show but don't | Possible, only for `must_show` rows (2026-11-24, narrowed 2026-11-25) |
| 11 | Site coordinates | Census geocoder pin, applicant confirms (2026-11-24); built with site_hazard, later |
| 12 | Switch-on bar | All rule tests pass + zero wrong issues on real projects + at least what the old agents found (2026-11-25; replaces the 90/80 bar) |
| 13 | Agents | One table-driven `design_checks` agent replaces geotech_vs_drawings, code_design_data and the old two (2026-11-25) |
| 14 | "Applies when" facts | From the application form, not extraction (2026-11-25) |
| 15 | look_again, site_hazard | Later, each when its condition in §8 is met (2026-11-25) |
