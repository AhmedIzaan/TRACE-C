# Code library: scope (T2.6)

Written 2026-11-14 for T2.6 (decisions H1, H6, P11). The seed is `config/code_library/*.yaml`; the table is `code_sections`.

## Rule that binds this work (P11)

Section numbers, titles, our own short summaries and key values that are facts (numbers, thresholds, formulas, table references). No code text, in the repo or in the database. Nothing was scraped or downloaded from ICC, ASCE or the CBC publisher. Public pages were looked at only to confirm that a section number exists and what it is called (see "What was checked"). Each summary says what the section is for and what a reviewer looks for; none follows the code sentence by sentence.

## What the sample drawings cite

Looked at: the Oaks and SGRCG answer keys and the statements and facts the pipeline stored for those two projects (Tide's answer key and data were not opened; it stays held out).

| Cited by | What | Library entry |
|---|---|---|
| Oaks, SGRCG, geotech reports | Code edition as written: 2013, 2016 and 2019 CBC, "latest edition of the California Building Code", "2015 IBC" (inside a CBC sentence) | `editions.yaml` (CBC 2013 noted, not seeded; see below) |
| Oaks key | "Code minimums per Table 1809.7 of the 2013 CBC" (footing sizes) | IBC/CBC 1809.7 |
| Oaks drawings | ASCE 7-10 chapter 29, risk category (Table 1.5-1) II, wind exposure C, Vult 115 mph | ASCE 7 1.5.1, 26.5.1, 26.7, ch. 29 |
| Oaks, SGRCG | Site class, Ss, S1, Fa, Fv, SMS, SM1, SDS, SD1, PGAM, seismic design category, Cs, R, importance factor | IBC 1603.1.5, 1613.2.x; ASCE 7 11.4, 11.6, 12.8.1.1, Table 1.5-2 |
| Oaks, SGRCG | Allowable bearing, bearing increases, passive and active pressure, friction, expansion index, "design values taken from the geotechnical report" | IBC 1603.1.6, 1803.5.3, 1803.6, 1806.2, 1807.2, 1610.1 |
| SGRCG | Periodic and continuous special inspection of drilling and concrete placement, structural observations, jurisdiction special inspection form | IBC 1704.3, 1704.6, 1705.x |
| Oaks | CBC chapter 19A, 1904A, 22A, 2213A; SGRCG: CBC 11B-703 | Not seeded (concrete, steel and accessibility; see "Left out") |

## What each planned agent reads (AGENTS.md section 5)

| Agent | Sections | Why |
|---|---|---|
| `code_structural` | IBC 1603.1 to 1603.1.9 | The drawings must list the design load data; the agent checks the earthquake data, geotechnical value and wind data are present. |
| | IBC 1604.5, ASCE 7 1.5.1, Table 1.5-2 | Risk category and the importance factor Ie (1.0, 1.0, 1.25, 1.5). |
| | IBC 1613.2.1 to 1613.2.5, ASCE 7 11.4, 11.6 | SDS = 2/3 SMS, SD1 = 2/3 SM1; the seismic design category thresholds (SDS 0.167, 0.33, 0.50; SD1 0.067, 0.133, 0.20; S1 0.75): the agent can recompute the category from the stated values. |
| | ASCE 7 12.8.1.1 | Cs limits (SDS/(R/Ie); lower bounds): checks Cs, R and Ie stated on the drawings. |
| | ASCE 7 20.1, 20.3, IBC 1613.2.2 | Site class and its default. |
| | IBC 1609.1 to 1609.4, ASCE 7 26.5.1 to 26.8, ch. 27 to 30 | Wind speed, exposure and conversion Vasd = Vult x sqrt(0.6); edition of ASCE 7 tells which map is meant. |
| | IBC 1704.x, 1705.x (soils 1705.6, deep foundations 1705.7 to 1705.10, wind 1705.11, seismic 1705.12, tests 1705.13) | Special inspections listed on the drawings; statement of special inspections; structural observation. |
| | IBC 1605, 1607, 1608, 1604.3, ASCE 2.3, 2.4, 4.3, 7.2 | Load combinations, live and snow loads, deflection limits (entries for citation; values are in the tables). |
| `drawings_vs_reports` and `house_foundation` | IBC 1803.1 to 1803.6 (1803.5.3 expansive soil, 1803.5.11 and 1803.5.12 seismic hazards) | What a geotechnical report must contain, so a report that lacks bearing, expansion or liquefaction data can be flagged. ASCE 7 11.8.1 to 11.8.3 give the same for SDC C to F. |
| | IBC 1806.2 (Table 1806.2 presumptive values: 12,000, 4,000, 3,000, 2,000, 1,500 psf), 1808.2, 1808.6, 1809.x, 1810.x, 1807.2 | Foundation design values on drawings against the report; expansive soil; footing minimums (12 in. depth, Table 1809.7). |
| `code_residential` | IRC R301.1 to R301.5 | The county's design criteria table (Table R301.2) and live loads (Table R301.5). |
| | IRC R401.1 to R401.4.2, R402.2, R403.1 to R403.1.8, R404.4, R405.1, R506.1, R506.2 | Soil test and presumptive bearing, concrete strength, footing size, depth, anchorage, expansive soils (R403.1.8, usual for Texas clay), slab on ground. |

Each entry carries `key_values.fact_topics` where its values map to a fact topic in `fact_topics.yaml` (23 topics linked), so an agent can go from a section to the extracted facts it should compare.

## Editions and why

| Code | Editions held | Reason | Edition differences that matter |
|---|---|---|---|
| IBC | 2018, 2021 | Texas cities and the samples' CBC bases; 2015 is only referenced (CBC 2016 base) | Seismic design category: 1613.3.5 in the 2015 numbering, 1613.2.5 in 2018 and 2021. Special inspections: wind 1705.10, seismic 1705.11, tests 1705.12 in the 2015 numbering; 1705.11, 1705.12, 1705.13 in 2018 and 2021 (1705.10 is deep foundation integrity from 2018). Adopts ASCE 7-10 (2015) or 7-16 (2018, 2021). |
| CBC | 2016, 2019, 2022 | The sample drawings cite 2016 and 2019; 2022 is the current one | Numbered as the IBC it is based on (2015, 2018, 2021). California amendments are not summarised; each entry's first `related` ref is the IBC section. 2016 adopts ASCE 7-10, 2019 and 2022 ASCE 7-16. |
| ASCE 7 | 7-10, 7-16 | 7-10 is cited by the Oaks drawings and CBC 2016; 7-16 by IBC 2018 and 2021 and CBC 2019 and 2022 | 11.4.7 is site-specific procedures in 7-10, MCEG peak ground acceleration in 7-16 (site-specific is 11.4.8); 26.9 (ground elevation factor) is new in 7-16. |
| IRC | 2018, 2021 | Texas houses (T2.5) | Same numbering for the sections held. 2015 is not held. |

`editions.yaml` also lists IBC 2015, CBC 2013, IRC 2015 and ASCE 7-22 as editions we do not hold (`seeded: false`), so references to them (CBC 2016 to IBC 2015) are allowed and no entry is faked for them.

## Counts

IBC 2018: 97, IBC 2021: 97; CBC 2016: 96, 2019: 97, 2022: 97; ASCE 7-10: 35, 7-16: 37; IRC 2018: 26, 2021: 26. Total 608.

## Left out, on purpose

- CBC 2013 (cited by one Oaks footnote) and IBC 2012 numbering: nothing in the planned agents needs them; add a file if a county does.
- ASCE 7-22 and IBC 2024: no adopted code in scope uses them.
- CBC chapters 19A, 22A, 11B and the DSA and HCAI chapters (16A to 18A) that some California public-works drawings cite: they are California-only amendments of other chapters (concrete, steel, accessibility); a later ticket if California counties join.
- ACI 318, AISC, TMS, NDS and other referenced standards.
- Table values in full (Fa, Fv, Table R403.1, snow maps). Only facts agents compare are held as key values; the rest are "see the table".
- Local amendments (H6): a county's amendments need the county's own text and are part of T2.7.

## What was checked, and what was not

Public pages looked at, only for numbers and titles: the chapter 17 sidebar of a public California Building Code viewer (sections 1701 to 1710 and their titles), a Boise special-inspection form (2018 IBC: wind 1705.11, seismic 1705.12, seismic tests 1705.13), state and city pages that cite 2018-era 1803.5.11 and 1803.5.12, and the public 2021 IBC 1613.2.5 wording as quoted in a state interpretation (seismic design category from the more severe of two tables). ICC's own code viewer refused automated access (403), so the rest was not confirmed online.

Everything else is written from the model codes' numbering as the builder knows it, so every `source_note` says "check against the licensed text (P11)". Numbers most worth a check first: IBC 1704.x sub-section numbers, 1705.9 and 1705.10 (2018 and 2021), 1808.6.1, 1808.6.2, 1808.8.2, 1809.7 table rows (12/6, 15/7, 18/8), IRC R403.1.6 anchor values and R402.2 strengths. The 2021 IBC special-inspection numbers were assumed the same as 2018.

## Summaries: how they were written

A summary states the purpose and what a reviewer looks for, in plain words. The test (`validation/test38_code_library.py`) enforces at most 400 characters, a source note that says "not code text", no quotation of 8 words or more in quotes (7 is allowed for short quoted terms), and no summary written in the code's own "shall" voice. It cannot prove nothing was copied (there is no code text to compare with); a licensed copy would allow a real overlap check.
