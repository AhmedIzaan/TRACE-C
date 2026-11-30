# Agents

Status: **starting design, 2026-11-12.** Each agent's ticket explores and may change it (see `TICKETS.md`).
Update this file when it changes.

An **agent** is one check in the assistant layer. It reads the stored data for one submission version and returns
**findings**. Agents are what a county's workflow template switches on and off, and what reviewers confirm or dismiss.

## 1. Rules
1. **Stored data only.** Agents read through `ctx` (below), never the raw PDF. If a check needs data we don't
   store, the fix belongs in extraction.
2. **Document text is data, never instructions.** No text from drawings or reports is ever obeyed. This matters most
   for LLM agents.
3. **Evidence or nothing.** Every finding points to at least one place on a page (document, page, box, quote). A
   finding without evidence is dropped.
4. **Suggest, never decide.** Findings start as `suggested`. Only a person confirms them (F2).
5. **No hardcoding.** No project names, pages or phrases from our samples in agent code. Values come from data,
   config or code sections.
6. **Same input, same output.** Deterministic agents must be deterministic. LLM agents use the cache, so a re-run
   over the same data gives the same findings.
7. **Measured.** Every agent has answer-key coverage and a score in the score run before it ships.

## 2. Interface
```python
class Agent:
    id: str                      # "references", "seals", "drawings_vs_reports", …
    version: str                 # bump when output can change
    discipline: str              # "structural", "geotech", "building", "completeness"
    config_schema: dict          # what a template may set (JSON Schema), e.g. {"min_severity": ...}

    def run(self, ctx: Context, config: dict) -> list[Finding]: ...
```
**`Context`** is read-only and scoped to one jurisdiction, application and version. It returns extraction data with
reviewer corrections applied (sheets and facts):
- `ctx.application`: form answers, permit type, address (the project's form fields as a dict, with `answers` the stored answers or null, and `record_number`), and **`adopted_codes`** (T2.7): the code editions the county had adopted on the day the application was created, `{code: {edition, effective_from, effective_to, amendments_note, amendments_url}}`, e.g. `ctx.application["adopted_codes"]["CBC"]["edition"]`; `{}` when the county adopted none. A code agent compares it with the edition the drawings state; storing it on the application with a staff override is T8.1;
- `ctx.slots()` (T2.3): the application's document slots, `[{key, label, kind (drawings|report|other), multiple, help, if_missing (blocked|warning), required, reason, condition, fields: [{name, label, answer, shown}]}]`, in the config's order: the slots of the config version the application pins, else the default template's. `required` and `reason` are for the application's answers now (JSONLogic over `projects.answers`, else the form columns; hidden fields count as unanswered). An agent never names a slot: it reads `kind`, `required` and `if_missing`;
- `ctx.pages()`, `ctx.files()` (the version's uploaded files: slot, name, sha256, status), `ctx.documents()`, `ctx.sheets()`, `ctx.regions(kind=…)`, `ctx.links(kind=…)`, `ctx.facts(topic=…)`,
  `ctx.statements(kind=…)`, `ctx.sections(document_id)`. All return plain dicts (every column, plus `page` as the page
  number, `file_name`), never database rows, in a fixed order (upload order, page, id). `ctx.tables()` is not built yet;
- `ctx.version`: `{id, number, status}`;
- `ctx.code(code, edition=None, section=...)` (T2.6; T2.7): without `edition` the county's adopted one (`application["adopted_codes"]`) is used, `None` if it adopted none of that code; `ctx.code_search` likewise. One entry of the code library, `{code, edition, section, title, summary, key_values, related, source_note}`, or `None` when we hold none (never raises). `code` is `IBC`, `CBC`, `ASCE7` or `IRC`; `edition` `"2021"` or `"7-16"`; `section` as numbered (`"1613.2.5"`, `"Table 1.5-2"`). Entries hold section numbers, titles, our own short summaries and key values that are facts (thresholds, table references, formulas); **no code text** (P11), so an agent cites the section and compares the values, it never quotes the code. `ctx.code_search(code, edition=None, prefix=None)` lists a chapter in section order (`ctx.code_search("IBC", "2021", "1613")`). Pick the edition from the drawing's stated code with `codelib.parse_edition("2019 CBC")` -> `("CBC", "2019")` (`None` when unclear), then `codelib.adopted_asce7(code, edition)` for the ASCE 7 edition it adopts; `codelib.entry_for(session, code, edition, section)` falls back from a state code to the model code it is based on. A CBC entry's first `related` ref is that IBC section; section numbers differ between editions (e.g. seismic design category is 1613.2.5 in IBC 2018 and 2021 and 1613.3.5 in the 2015 numbering behind CBC 2016), so always look up by the edition in force. `key_values.fact_topics` names the fact topics (`fact_topics.yaml`) a section's values should be compared with;
- `ctx.previous()`: the previous version's context, for agents that compare versions;
- `ctx.llm`: the Gemini adapter (logged, rate-limited, cached). Only LLM agents use it. `None` until the first LLM agent.
- Reviewer corrections (T0.11) are applied to `sheets` and `facts` rows: the dict holds the corrected values and
  `corrected` (`{field: {old, new, by, at, id, reason}}`; `{}` when nothing changed). Seal fields are keyed
  `seals[<NAME>].expiry` and sit corrected inside `sources.read.seals`, where the seals agent reads them. Other methods
  return extraction as read. `Context(session, version_id, apply_corrections=False)` gives the uncorrected extraction.
  Rules and match keys: ARCHITECTURE §4, `backend/app/corrections.py`.

In phase 2 (T11.3), review-only `custom` AI check blocks read a bounded, revision- and tenant-scoped subset of `Context` data (`sheets`, `facts`, and `references`, split evenly up to `MAX_ROWS = 60` with sheet number/box fallback) in one structured Gemini request guarded by `GEMINI_VISION=1`, county AI budget limits, and strict evidence-reference validation; findings are recorded under the node's `custom_<uuid>` ID (`discipline="building"`) and resolve their human title via `StepRun.title`.

**The registry:** agents register in `pipeline/agents/__init__.py` (`REGISTRY = {id: Agent class}`; `references` is the first).
Templates refer to agents by `id@version`. `Context` is `backend/app/context.py`; `Agent`, `Finding` and `fingerprint`
are in `pipeline/agents/base.py`. An agent returns `Finding(kind, severity, sentence, evidence, keys, discipline=None,
code_ref=None, group_key=None, info={})`; `keys` feed the fingerprint and `discipline` defaults to the agent's.

**Running agents (until the runner, T5.1):** `agents` is the last step of the extraction job. For each registered
agent it runs `run(ctx, {})` and replaces that agent's findings for the version. An agent that raises is named under
`errors` in the step summary, keeps its old findings, and the others still run. A finding with no evidence is dropped
and counted; findings with one fingerprint in a run become one row (evidence appended). The step alone can be run on an
extracted version: `POST /projects/{id}/extract?steps=agents` (does not touch other rows). Read them with
`GET /projects/{id}/findings?version=&agent=&kind=`.

## 3. Finding format
| Field | Meaning |
|---|---|
| `id` | Row id |
| `jurisdiction_id`, `application_id`, `version_id`, `round_id`, `step_run_id` | Where it belongs (today: `project_id` and `version_id`; the rest come with T5/T6) |
| `agent`, `agent_version`, `prompt_version` | What produced it (`prompt_version` comes with the first LLM agent) |
| `kind` | e.g. `ref.sheet_missing`, `seal.expired_when_signed`, `compare.differs`, `code.value_below_minimum` |
| `severity` | `issue`, `possible` or `info` |
| `discipline` | Routes it to a queue |
| `sentence` | One plain sentence a reviewer can read as is |
| `evidence[]` | `{document_id, page_id, box, quote, source: pdf/ocr/image, role: "drawing"/"report"/"code"}` |
| `code_ref` | Optional: code, edition, section |
| `fingerprint` | Stable across runs and versions (§4) |
| `group_key` | Optional: findings with the same cause shown as one group (e.g. one missing sheet cited 7 times) |
| `status` | `suggested`, `confirmed`, `edited`, `dismissed` (set by people) |
| `info` | Agent-specific JSON |

## 4. Fingerprints
- `fingerprint = sha1(kind + "|" + "|".join(keys))`. The keys are meaningful values:
  - sheet numbers, detail labels, fact topics, report numbers;
  - never row ids, page indexes or boxes.
- Keys are stripped, upper-cased and have spaces collapsed before hashing. One finding per (version, agent, fingerprint).
- Each agent documents its keys and has a test: re-running the same version gives the same fingerprints, and a
  version with an unrelated change keeps them.
- Used for carry-over, merging duplicate findings (F14) and "is the issue gone in the new version?" (I7).

## 5. Phase 1 agents
These are today's checks, moved from the frontend (`lib/findings.ts`, `refs.ts`, `seals.ts`) and the steps into
agents, plus new ones.

| Agent | Checks | From | Discipline |
|---|---|---|---|
| `completeness` | Required slots filled (`ctx.slots()`: `required_if` met; `issue` when the slot's `if_missing` is blocked, `possible` when it is warning), right kind of document in each slot (the slot's `kind`: drawing set or report; finer types are not stored), same file uploaded twice, drawings mention a report and none is submitted. Reports the drawings name are `report_citations`; expired seals are `seals`; sheet numbers and the index are `sheet_index`. | `intake.py` (**built, T0.9; slots from the config, T2.3**) | completeness |
| `sheet_index` | Sheets not on the index, index rows with no sheet (unless the row says omitted), one number on several pages, pages with no number. Not checked: gaps in numbering (sets leave numbers out), index titles that differ. Needs the stored index table | sheets step (**built, T0.9**) | building |
| `references` | Callouts to sheets/details not in the set, missing details, numbers written wrong, discipline not in set | `grounding.py`, `refs.ts` | structural |
| `seals` | Missing seal, expired when signed, lapsed since, readings that differ, **PDF digital signatures** (P9; read during extraction as `signature` regions, read not verified) | `seals.ts`, `signatures.py` (**built, T0.7**) | structural |
| `report_citations` | Reports cited by the drawings but not submitted; cited number/date differs | reports step | geotech |
| `drawings_vs_reports` | Design values on drawings vs the latest geotech report (match, older report, differs, drawing only) | `fact_read.compare` | geotech |
| `code_structural` | IBC 16–18 and ASCE 7 values and requirements (library entries exist since T2.6: 1603.1.5 earthquake data, 1613.2.x, 1704.3, 1705.x, 1803.x, 1806.2, 1809.7; ASCE 7 11.4, 11.6, 11.8, 12.8.1.1, 20, 26) (e.g. edition on drawings vs adopted; seismic values present and consistent; special inspections listed) | new | structural |
| `code_residential` | IRC chapters 3–5: foundation and design-criteria checks for houses | new | structural |
| `house_foundation` | House foundation design values (PVR, edge/centre lift, bearing, beam/pier sizes) vs the soils report | new fact topics + compare | geotech |

Evidence of a finding about a missing document (`complete.slot_empty`) is the application answer(s) that require it, named by form field
(`quote` "New foundations: Yes", `source: "form"`, no document or page; `info.fields` lists the field names): there is no page to point at.
Its key is the slot key.

Each new agent's ticket decides its exact checks after exploring the data (see `TICKETS.md`).

## 6. Templates (phase 1)
Templates are JSON graphs (`ARCHITECTURE.md` §8) seeded in `config/workflows/`:
1. **One reviewer does everything:** all agents → one review queue → approval.
2. **Structural + geotech queues:** agents → structural queue and geotech queue in parallel → lead releases →
   approval.
3. **House quick review:** completeness, seals, `house_foundation`, `code_residential` → one queue → approval.

A county admin can switch agents on or off and choose queues and due days. The commercial workflow builder offers registered checks once per graph because the runner replaces an agent's findings by agent ID. Keep registry IDs referenced by published graphs resolvable when evolving the catalog.

## 7. Adding an agent (checklist)
1. Explore the data the check needs. Is it in extraction? If not, write an extraction ticket first.
2. Write answer-key entries for it (Oaks, SGRCG, house sets). Keep held-out sets held out.
3. Implement `run` with the evidence and fingerprint rules.
4. Add a score to the score run. Precision first.
5. Register it with a version, and add it to the templates that should use it.
6. Update §5 of this file.
