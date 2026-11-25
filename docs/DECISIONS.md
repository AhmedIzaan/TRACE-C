# Platform decisions

Started 2026-11-08 with the user. Background and competitor analysis: `docs/PLATFORM_PLAN.md`.
Engine design: `docs/SYSTEM_DESIGN_V2.md`. Tickets built from this file go in `docs/TICKETS.md`.

How to read this file:
- Each decision has: **what it is**, the **options** (short description), and **Recommended**.
- **✅ Decided** = the user chose; the choice is shown. **⬜ Open** = still to decide.
- When a decision is made, change ⬜ to ✅ and write the choice and the date.
- The founders decide together, one by one. ✅ items can be reopened; if one is, mark it ⬜ again and say why in the
  log (Part 4).
- Several decisions depend on others. "Depends on" lines say which to settle first.

Suggested order:
1. Scope (A).
2. Counties and users (B, C).
3. Workflows (F).
4. Input (D).
5. Review (I).
6. Code checks (H).
7. Everything else.

---

## Part 1. Why we are building this

### 1.1 Goal (✅ confirmed 2026-11-08)
- **What it is:** an FYP that becomes a startup. Built as the final-year project, designed to become a real
  product for US counties afterwards.
- **No fixed date.** Build it right; the FYP demo is a milestone, not the end.

### 1.2 Who it is for (✅)
- **Buyer and main user:** US county and city building departments, i.e. their plan-review staff.
- **Second user:** applicants (engineers, architects, contractors) who submit through our portal.

### 1.3 Problems we solve (✅)
1. **Slow plan review:** weeks per round; backlogs delay construction and housing.
2. **Staff shortage:** not enough qualified reviewers; each must handle more.

Missed errors and repeated resubmittals also matter, but they come second. Catching errors is how we make
reviewers faster.

### 1.4 Role of the AI (✅)
- **An assistant to reviewers, for good.** AI does the first pass and drafts findings and comments. Licensed staff always decide.
- Every finding needs evidence (exact text and box on the page) so a reviewer can check it in seconds.

### 1.5 What we want to be known for (✅ both)
1. **Deep engineering checks:**
   - structural drawings checked against geotech reports, references, seals and report citations;
   - building-code checks;
   - all with exact evidence. Competitors don't do this (GovWell AutoCheck stops at completeness, zoning and simple dimensions).
2. **Configurable assistant workflows:** each county maps the agents to its own team. One reviewer doing everything,
   or five reviewers by discipline.

### 1.6 Vision in one sentence
> A county's plan reviewer opens a submission and finds the review already prepared: every document read,
> every value cross-checked against the reports and the code, each issue with its evidence, drafted as a comment,
> routed to the right person in that county's own way of working, so the reviewer only decides.

---

## Part 2. The general design (✅ agreed 2026-11-08)

```
1. Input layer        Applicant portal: account, permit form, upload drawings + reports, answer comments, resubmit
        ▼
2. Extraction layer   Our engine: pages → documents → sheets → reports → facts, stored with evidence
                      (text + box + source pdf/ocr/image). Same for every county. Runs once per submission version.
        ▼
3. Assistant layer    Per-county workflow of configurable agents that work only on the stored data:
                      completeness, references, seals, citations, drawings vs reports, building-code checks,
                      custom county checks. Mapped to the county's staff structure.
        ▼
4. Review layer       Reviewers see suggested findings → confirm / edit / dismiss → comments →
                      corrections report or approval. Staff decide; agents only assist.
```

Rules that follow from this:
- **Extraction is shared and fixed.** Counties configure the assistant layer, never extraction.
- **Agents never re-read the raw PDF.** They use the stored data. This makes them cheaper and repeatable, and
  they can always cite evidence. If data is missing, that is an extraction fix, not an agent workaround.
- **County structure is configuration:** who reviews what, which agents run, in what order.
- **No hardcoding:** project names, pages or phrases are never written into code. Samples are test data only.

### 2.1 What we build and what we don't (✅ scope)
| We build | We don't build (now) |
|---|---|
| Applicant portal for building permits | Fees and payments |
| Extraction of drawings and reports | Inspections and scheduling |
| Configurable agent workflows per county | Licensing, code enforcement, complaints |
| Building-code checks | Zoning hearings, meetings |
| Review workspace, comments, corrections report | GIS editing, parcel management |
| Resubmittals and versions | Certificates of occupancy |
| Approval and stamped set | Replacing the county's permitting system |
| API for the county's existing permitting system | |

---

## Part 3. Decisions

### Index (all decisions)

| ID | Decision | Status | Chosen |
|---|---|---|---|
| **A** | **Product scope** | | |
| A1 | Product scope | ✅ | Plan-review platform |
| A2 | First permit type | ✅ | Building permit (new building, addition, alteration) |
| A3 | Residential, commercial, or both within building permits | ⬜ |  |
| A4 | Disciplines covered first | ⬜ |  |
| A5 | Applicant self-check before submitting | ⬜ |  |
| A6 | What the applicant receives after review | ⬜ |  |
| A7 | Languages | ✅ | English only for now; every screen text in the translation file (applicant side done). Staff screens converted only if a county asks; Spanish later (founders, 2026-11-18) |
| A8 | Devices | ⬜ |  |
| A9 | Applications not made through the portal | ⬜ |  |
| A10 | Deferred submittals and changes after approval | ⬜ |  |
| A11 | Outside reviewers | ⬜ |  |
| **B** | **Counties (tenancy)** | | |
| B1 | How counties are kept apart | ✅ | One app, shared database |
| B2 | County address | ⬜ |  |
| B3 | What a county can configure | ⬜ |  |
| B4 | Who sets up a new county | ⬜ |  |
| B5 | Cities inside counties, and several departments | ⬜ |  |
| B6 | Who owns the data, and can we use it to improve the AI | ✅ | Opt-in only; never for AI-provider training |
| B7 | Bringing in a county's old applications | ⬜ |  |
| **C** | **Users, login and access** | | |
| C1 | Login method | ✅ | Email + password |
| C2 | One account system or two | ⬜ |  |
| C3 | Staff roles | ⬜ |  |
| C4 | Permission model | ⬜ |  |
| C5 | Applicant companies | ⬜ |  |
| C6 | Second factor for staff | ⬜ |  |
| C7 | How sessions are kept | ⬜ |  |
| C8 | Invitations | ⬜ |  |
| C9 | People on an application | ✅ | Only the submitting user |
| C10 | Checking engineer licences | ⬜ |  |
| C11 | Our staff's access to county data | ⬜ |  |
| **D** | **Input layer (application and intake)** | | |
| D1 | Who submits | ✅ | Applicant portal |
| D2 | How permit forms are defined | ⬜ |  |
| D3 | Required documents | ⬜ |  |
| D4 | Document type detection | ⬜ |  |
| D5 | How drawings are uploaded | ⬜ |  |
| D6 | Property information | ⬜ |  |
| D7 | Drafts | ⬜ |  |
| D8 | Record number | ⬜ |  |
| D9 | Completeness check at intake | ⬜ |  |
| D10 | Certification and signature | ⬜ |  |
| D11 | Upload safety | ⬜ |  |
| D12 | Digitally signed PDFs (electronic seals) | ⬜ |  |
| D13 | Submission standards | ⬜ |  |
| **E** | **Extraction layer** | | |
| E1 | Extraction design | ✅ | design v2 |
| E2 | OCR engine | ⬜ |  |
| E3 | When extraction runs | ⬜ |  |
| E4 | What extraction stores | ⬜ |  |
| E5 | Extraction quality gate | ⬜ |  |
| E6 | Reviewers fixing extracted data | ⬜ |  |
| E7 | When extraction fails | ⬜ |  |
| E8 | How fast results must be ready | ⬜ |  |
| **F** | **Assistant layer (agents and workflows)** | | |
| F1 | How workflows are set up | ✅ | Visual workflow builder, per county |
| F2 | People in the loop | ✅ | Staff confirm every finding |
| F3 | Block kinds in the first version | ⬜ |  |
| F4 | How the workflow maps to the county's staff | ⬜ |  |
| F5 | Builder library | ⬜ |  |
| F6 | Workflow runner (engine) | ⬜ |  |
| F7 | What agents may do (agent design) | ⬜ |  |
| F8 | Workflow versions | ⬜ |  |
| F9 | What starts a workflow | ⬜ |  |
| F10 | Starter templates | ⬜ |  |
| F11 | Finding format | ⬜ |  |
| F12 | Testing a workflow before it goes live | ⬜ |  |
| F13 | Who writes agents | ⬜ |  |
| F14 | The same issue found by several agents | ⬜ |  |
| F15 | County checklists as agents | ⬜ |  |
| **G** | **AI models and cost** | | |
| G1 | LLM provider | ⬜ |  |
| G2 | Model per task | ⬜ |  |
| G3 | Cost control | ✅ | Estimate before run; monthly budget per county; cache; 5,000 calls per county per month to start (decided 2026-11-18), tune with real use |
| G4 | Data privacy with the AI provider | ✅ | Paid-tier providers now; move to private models later |
| G5 | How we measure accuracy | ⬜ |  |
| G6 | Prompts and agent versions | ⬜ |  |
| G7 | Model changes and outages | ⬜ |  |
| **H** | **Building-code checks** | | |
| H1 | Which codes first | ✅ | Structural + geotech: IBC ch. 16-19 and ASCE 7 ch. 11, 12, 20 (founders, 2026-11-24; `AGENT_PLAN.md`) |
| H2 | How we get code text | ✅ | Section numbers, titles, our own summaries and values only; no ICC licence for now (founders, 2026-11-24; P11) |
| H3 | How code checks work | ✅ | One table of check rows run by one rules agent (`design_checks`) for report, code and county limits; "applies when" from the application form; judgment rows on the reviewer checklist; Claude drafts rows, founders approve; the text-requirement AI agent is later (founders, 2026-11-24, revised 2026-11-25; `AGENT_PLAN.md` §3-6) |
| H4 | Adopted code edition per county | ⬜ |  |
| H5 | Site hazard values (seismic and wind) | ✅ | USGS lookup by coordinates, stored per project, fails soft ("not checked"); coordinates from a Census-geocoder pin the applicant confirms; built later, after the core check rows (founders, 2026-11-24, revised 2026-11-25; `AGENT_PLAN.md` §8) |
| H6 | Local amendments | ⬜ |  |
| H7 | Which code edition applies to an application | ⬜ |  |
| H8 | How sure a code check must be to be shown | ✅ | Only a rule says "issue"; AI-only and draft-row findings are "possible"; every finding cites a section and evidence; a person confirms each; an agent is switched on only when all rule tests pass, it makes zero wrong issues on the real projects and finds at least what the old agents found (founders, 2026-11-24, revised 2026-11-25; `AGENT_PLAN.md` §4, §9) |
| **I** | **Review layer** | | |
| I1 | Findings into comments | ⬜ |  |
| I2 | Comment templates | ⬜ |  |
| I3 | Markup on drawings | ⬜ |  |
| I4 | Who sees comments when | ⬜ |  |
| I5 | Corrections report | ⬜ |  |
| I6 | Applicant responses | ⬜ |  |
| I7 | Resubmittal | ⬜ |  |
| I8 | Approval | ⬜ |  |
| I9 | Due dates | ⬜ |  |
| I10 | Reviewer decision recording | ⬜ |  |
| I11 | Internal notes vs comments to the applicant | ⬜ |  |
| I12 | Assigning work | ⬜ |  |
| I13 | Two people on one application | ⬜ |  |
| I14 | Priority and expedited review | ⬜ |  |
| **J** | **Notifications, activity and reporting** | | |
| J1 | Email sending | ⬜ |  |
| J2 | Which events notify | ⬜ |  |
| J3 | Activity log | ⬜ |  |
| J4 | In-app notifications | ⬜ |  |
| J5 | Reports and dashboards for supervisors | ⬜ |  |
| J6 | Public dashboard | ⬜ |  |
| J7 | Data export for the county | ⬜ |  |
| **K** | **Architecture and technology** | | |
| K1 | Backend | ⬜ |  |
| K2 | Frontend apps | ⬜ |  |
| K3 | Design system | ⬜ |  |
| K4 | API style | ⬜ |  |
| K5 | Integrations with county permitting systems | ⬜ |  |
| K6 | File storage and limits | ⬜ |  |
| K7 | Search | ⬜ |  |
| K8 | Live progress in the browser | ⬜ |  |
| K9 | Drawing viewer | ⬜ |  |
| **L** | **Hosting and operations** | | |
| L1 | Cloud | ⬜ |  |
| L2 | Deployment | ⬜ |  |
| L3 | Environments | ⬜ |  |
| L4 | Monitoring and backups | ⬜ |  |
| L5 | Where data lives, and who can reach it | ⬜ |  |
| L6 | Uptime and support promise | ⬜ |  |
| L7 | Training and help | ⬜ |  |
| **M** | **Security, compliance and legal** | | |
| M1 | Security basics | ⬜ |  |
| M2 | Compliance targets | ⬜ |  |
| M3 | Accessibility | ✅ | WCAG 2.1 AA |
| M4 | Records retention and public records | ✅ | Never delete; county-set retention; ZIP export |
| M5 | AI liability | ⏸ | Deferred to the very end, with the lawyer (founders, 2026-11-18) |
| M6 | Security testing | ⬜ |  |
| M7 | When a county leaves | ✅ | Return all data in 30 days, then delete |
| M8 | Insurance | ⏸ | Deferred to the very end, with the lawyer (founders, 2026-11-18) |
| **N** | **Business (for the startup)** | | |
| N1 | Pricing model | ⬜ |  |
| N2 | First customers | ⬜ |  |
| N3 | Where to sell first | ⬜ |  |
| N4 | Company | ⬜ |  |
| N5 | How counties buy from us | ⬜ |  |
| N6 | Who decides what, among the founders | ⬜ |  |
| N7 | Learning from real reviewers | ⬜ |  |
| **O** | **How we build it** | | |
| O1 | FYP scope | ⬜ |  |
| O2 | Build order | ⬜ |  |
| O3 | Tickets | ⬜ |  |
| O4 | Testing | ⬜ |  |
| O5 | Test data | ⬜ |  |
| O6 | Code workflow | ⬜ |  |
| O7 | Documentation | ⬜ |  |

### A. Product scope

**A1. ✅ Product scope** — *Plan-review platform* (2026-11-08)
- What it is: build only the review loop, or the whole permitting system.
- Context: The US permitting market has two layers. **Systems of record** run every permit (Accela, Tyler EnerGov, OpenGov, GovWell). **Review tools** sit on top (Bluebeam, e-PlanSoft, CivCheck). Counties replace their system of record rarely: multi-year contracts, data migration, staff retraining.
- Implications:
  - Plan review: smaller build. We must connect to the county's system (K5). It sells as an add-on, which fits budgets. Risk: system-of-record vendors add AI review themselves (Accela bought ePermitHub).
  - Full permitting: head-on against funded companies (GovWell raised ~$34M). Years before it is sellable, and the extra modules do not use our edge.
  - Review add-on only: fastest, but no applicant data, no resubmittal loop, and we depend on staff uploading.
- Hard to change later: **Partly**. Growing into more modules later is possible. Shrinking later wastes what was built.
- Options:
  - **Plan-review platform:** submission → review → corrections → resubmit → approval. *(Recommended, chosen)*
  - **Full permitting system:** also fees, inspections, licensing and so on, like GovWell. Years of work, no edge.
  - **Review add-on only:** no applicant portal; staff upload sets.

**A2. ✅ First permit type** — *Building permit (new building, addition, alteration)* (2026-11-08)
- What it is: which permit the first version supports.
- Context: Building permits carry the engineering documents (structural drawings, geotech reports, calcs). Trade, sign and fence permits rarely do.
- Implications:
  - Building permit: the form, documents and workflows are designed around it. Other types later are new configs on the same engine, if forms are config (D2).
- Hard to change later: **No**. Easy if forms and documents are configuration.
- Options: building permit *(chosen; Kennebunkport's most common)*, trade permits (electrical, plumbing),
  site/grading, zoning/land use, small permits (sign, fence, pool).

**A3. ⬜ Residential, commercial, or both within building permits**
- What it is: houses and commercial buildings need different documents and checks.
- Context: Houses are the most numerous permits but simpler. Many follow the IRC's prescriptive rules, with no engineer. Engineered foundations are common on expansive soils (e.g. Texas). Commercial permits are fewer and larger, take longer, and each review is worth more.
- Implications:
  - Commercial first: matches our 3 test sets and answer keys. Higher value per review. Large sets (100+ sheets) cost more per run.
  - Residential first: big volume and a strong 'time saved' story. Needs new fact topics (PVR, slab design), IRC checks and new test sets. Many houses have no geotech report at all.
  - Both: double the configs, test sets and code checks from day one.
- Hard to change later: **No**. Adding a type later is config plus new checks.
- Options:
  - **Commercial first:** matches our test sets (Oaks, SGRCG, Tide) and answer keys. *(Recommended)*
  - **Residential first:** most common permit by count; foundation and soils checks are simpler but new
    (PVR, slab design). Needs new test sets.
  - **Both from the start:** two permit-type configs; more test data needed.
- Why recommended: we can measure accuracy only where we have answer keys. Residential can follow as a config plus new fact topics.

**A4. ⬜ Disciplines covered first**
- What it is: which review disciplines get agents.
- Context: Commercial review is usually split into building/life safety, structural, fire, mechanical/electrical/plumbing, accessibility and sometimes geotech. Architectural sheets are the biggest share of a set.
- Implications:
  - Structural + geotech: deepest edge, but reviewers still do the other disciplines by hand, so the time saved covers only part of the review.
  - + Architectural: needs reading floor plans, egress paths, dimensions and areas. These are harder vision tasks.
  - + MEP and fire: many more sheets and schedules; a separate expertise to build test data for.
- Hard to change later: **No**. Disciplines plug in later as agents.
- Options:
  - **Structural + geotech:** our current engine. *(Recommended)*
  - **+ Architectural / life safety:** egress, occupancy, fire ratings; needs architectural sheets.
  - **+ MEP and fire:** mechanical, electrical, plumbing, sprinklers.
- Why: depth in one area beats a thin layer across all. The others plug in later as agents.

**A5. ⬜ Applicant self-check before submitting**
- What it is: let applicants run the checks before they submit, to cut resubmittal rounds.
- Context: Pre-check tools (Archistar, CivCheck) sell self-checks to applicants. Fewer incomplete submissions means fewer rounds.
- Implications:
  - Later: simpler; no unconfirmed AI judgements shown to the public.
  - Now, limited: cuts rounds cheaply by reusing the intake check (D9); each draft run costs AI calls, so cap it.
  - Now, full: counties may object to unconfirmed findings reaching applicants. It could become a separate paid product for applicants.
- Hard to change later: **No**. Can be switched on later.
- Options:
  - **Later phase:** first serve counties. *(Recommended)*
  - **Now, limited:** completeness only (missing documents, seals) before submit.
  - **Now, full:** all agents visible to applicants.
- Why: county findings need staff confirmation (1.4). Showing raw findings to applicants early risks
  disputes. Completeness at intake (E9) already covers the simple part.

**A6. ⬜ What the applicant receives after review**
- Context: Most US departments send a corrections letter (plan review comments) as a PDF. Applicants answer with a response letter.
- Implications:
  - Portal + PDF: PDF generator work (I5), but meets expectations and suits records requests.
  - Portal only: less work; engineers often need a letter to forward to clients.
  - PDF only: no structured answers per comment, so resubmittals are harder to track (I6).
- Hard to change later: **No**
- Options:
  - **Comments in the portal + PDF corrections report:** the norm in US plan review. *(Recommended)*
  - Portal comments only.
  - PDF only (emailed).

**A7. ✅ Languages** (decided 2026-11-18: everything English for now; Spanish later)
- What it is: many US applicants and owners speak Spanish; counties often must offer it.
- Context: Spanish is widely spoken in many US counties. Agencies that receive federal funds must give meaningful access to people with limited English, so public portals are often expected to offer Spanish.
- Implications:
  - Translation file now: small cost (every screen text goes through one function); adding Spanish later is cheap.
  - English + Spanish now: translation and checking of legal wording (certifications) before launch.
  - Text in code: retrofitting later means touching every screen.
- Hard to change later: **Yes**. Only if text is written straight into the code; the translation file avoids this.
- Options:
  - **English only, but every screen text in one translation file from day one** (adding Spanish later is cheap).
    *(Recommended)*
  - English + Spanish at launch.
  - English only, text in code. *(Costly to change later)*

**A8. ⬜ Devices**
- Context: Reviewers work on large, often dual, monitors. Applicants and contractors check status from phones and on site.
- Implications:
  - Recommended split: applicant pages responsive; staff layout tuned for 1280px+ screens.
  - Full mobile for both: a drawing viewer on a phone is weak and costly to build.
  - Desktop only: frustrates applicants checking status.
- Hard to change later: **Partly**. Layout work grows if mobile is added late.
- Options:
  - **Staff: desktop/laptop only (large screens for drawings). Applicants: works on phones for checking status and
    answering comments; uploading sets on desktop.** *(Recommended)*
  - Full mobile support for both.
  - Desktop only for both.

**A9. ⬜ Applications not made through the portal**
- What it is: walk-ins, emailed sets, or applicants who can't use the portal.
- Depends on: D1.
- Context: Some owners and small contractors email sets or walk in. GovWell lets staff fill forms on their behalf.
- Implications:
  - Staff-created applications need contacts without accounts (C9) and an invite to claim the record later.
  - Portal only: many counties will not accept it, because services must stay open to everyone.
- Hard to change later: **No**
- Options:
  - **Staff can create an application for an applicant and upload the files; it runs the same way.** *(Recommended;
    GovWell has staff-only forms)*
  - Portal only.

**A10. ⬜ Deferred submittals and changes after approval**
- What it is: in structural review, parts are often submitted later (trusses, curtain wall, steel stairs, by the
  supplier's engineer). Approved sets also get revised during construction.
- Context: The IBC allows **deferred submittals**: items listed on the drawings and sent later (trusses, sprinklers, steel stairs). Approved sets are also revised during construction.
- Implications:
  - Later as sub-applications: cheap if the data model allows parent/child records from the start.
  - Now: more states and screens in the first version.
  - Not supported: real projects will not fit, and staff will work around the system.
- Hard to change later: **Partly**. Add a parent link to applications now, even if unused.
- Options:
  - **Supported later as "sub-applications" linked to the main record, running their own workflow.** The first
    version records them as a list on the record. *(Recommended)*
  - Supported in the first version.
  - Not supported; a new application each time.

**A11. ⬜ Outside reviewers**
- What it is: many counties send part or all of the review to outside firms (third-party plan reviewers) or other
  agencies (fire marshal, health, utility).
- Context: Many counties outsource some or all plan review to private firms (third-party reviewers). Other agencies (fire marshal, health, utilities) also review.
- Implications:
  - Accounts limited to given applications: more complex permissions (grants per application and discipline). It also opens a second market: firms that serve many counties (N2).
  - County staff only: misses a common setup.
  - Own tenant: duplicate data and syncing between tenants.
- Hard to change later: **Partly**. Permissions are easier to design in from the start.
- Options:
  - **Outside reviewers are user accounts invited by the county, limited to the applications and disciplines given to
    them.** *(Recommended; common in practice and lets one firm serve many counties)*
  - County staff only.
  - Outside reviewers work in their own tenant and send results back.

---

### B. Counties (tenancy)

**B1. ✅ How counties are kept apart** — *One app, shared database* (2026-11-08)
- What it is: data separation between counties.
- Context: Shared-database SaaS is the norm for this market (GovWell). County IT may still ask how data is kept apart.
- Implications:
  - Every query must filter by county. Use Postgres row-level security as a safety net. One bug could show one county's data to another, so isolation tests are required (O4).
  - One upgrade serves every county; running cost is lowest.
- Hard to change later: **Yes**. Changing the tenancy model means migrating all data.
- Options:
  - **Shared DB with `jurisdiction_id` on every row:** *(Recommended, chosen)*
  - Separate deployment per county.
  - Schema per county.

**B2. ⬜ County address**
- Context: GovWell uses a path (`app.govwell.com/<town>`). Others use subdomains.
- Implications:
  - Path: one certificate, one login cookie, simplest.
  - Subdomain: looks more official; login cookies per subdomain; wildcard certificates.
  - Own domain: DNS and certificates per county.
- Hard to change later: **Partly**. Links in old emails would break if changed.
- Options:
  - **Path** `app.<domain>/<county>`: one certificate, simple. *(Recommended; GovWell does this)*
  - **Subdomain** `<county>.<domain>`: looks more official; needs wildcard DNS and certificates.
  - **County's own domain:** later, for large counties.

**B3. ⬜ What a county can configure**
- What it is: the settings each county owns.
- Context: Every county differs in forms, documents, adopted codes and staff. Configuration is how we avoid custom code per county (no hardcoding).
- Implications:
  - Core set: each item needs an admin screen and versioning. More options mean more combinations to test and support.
  - Extraction configurable too: results would not be comparable across counties, and accuracy could not be measured in one way.
- Hard to change later: **Partly**
- Options (pick a set):
  - **Core set:** permit types and forms, required documents, adopted codes and amendments, staff and roles, agent
    workflow, comment templates, branding (name, logo). *(Recommended)*
  - Core set + email templates, review due dates, numbering format.
  - Everything, including extraction settings. *(Not recommended: extraction stays shared, Part 2)*

**B4. ⬜ Who sets up a new county**
- Context: Government onboarding includes a contract, training and data setup anyway.
- Implications:
  - We set up: hours of our time per county, but setups are good.
  - Self-service: sign-up, templates and billing to build; risk of bad setups and support load.
- Hard to change later: **No**
- Options:
  - **We do, from a config file, at onboarding;** the county admin edits it later in the UI. *(Recommended)*
  - Self-service sign-up for counties.
- Why: government onboarding is a sales process anyway. Self-service is wasted work at first.

**B5. ⬜ Cities inside counties, and several departments**
- What it is: a county may have cities with their own building departments. One jurisdiction may have separate
  building, fire and public-works departments that all review.
- Context: In the US, cities issue building permits inside their limits, and counties for unincorporated areas. Some counties review for small cities under contract.
- Implications:
  - Flat tenant (one building authority): a county reviewing for cities uses an 'area' field or outside-reviewer access (A11).
  - Nested tenants: permissions and reporting get complex.
- Hard to change later: **Yes**. It shapes the data model.
- Options:
  - **The tenant is one building authority (a county or a city). Departments are discipline queues inside it
    (F4); other agencies come in as outside reviewers (A11).** *(Recommended)*
  - Nested tenants (county → cities → departments).
- Why: nesting adds a lot of permission work for a case we can cover with queues and invitations.

**B6. ✅ Who owns the data, and can we use it to improve the AI** (decided: county owns it; written opt-in only; never for provider training)
- What it is: submissions and reviewer decisions are county records. Using them to improve our checks needs permission.
- Context: Submissions and staff decisions are public records owned by the county. Counties are sensitive about vendors training AI on their data. This often appears in contracts.
- Implications:
  - Opt-in: easier procurement; less data to improve accuracy.
  - Opt-out: more data; procurement friction and risk.
  - Never: improvements rely on public test sets only (O5).
- Hard to change later: **Partly**. It is written into contracts.
- Options:
  - **The county owns its data. We use it to improve checks only with a written opt-in. The data never goes to AI
    providers for training (G4).** *(Recommended)*
  - Opt-out (we use it unless the county refuses).
  - Never used.

**B7. ⬜ Bringing in a county's old applications**
- Context: Counties have years of records in their current system.
- Implications:
  - No migration: faster onboarding; reviewers look up history in the old system.
  - Import: mapping work per county and per vendor.
- Hard to change later: **No**
- Options:
  - **No migration at first. Old records stay in the county's system. A CSV/ZIP import later if a county asks.**
    *(Recommended)*
  - Import old records at onboarding.

---

### C. Users, login and access

**C1. ✅ Login method** — *Email + password* (2026-11-08)
- Context: GovWell uses passwordless magic links. County staff often use their own single sign-on (Microsoft Entra ID).
- Implications:
  - Email + password: we handle hashing, resets, lockouts and leaked-password checks. County IT will probably ask for SSO for staff later.
- Hard to change later: **No**. Other login methods can be added beside it.
- Options: **email + password** *(chosen)*, email magic link, Google/Microsoft, county SSO (SAML/OIDC).
- Follow-ups below (C6, C7).

**C2. ⬜ One account system or two**
- What it is: whether applicants and county staff share one login system.
- Context: Engineers submit in many counties. A third-party reviewer may also submit their own projects.
- Implications:
  - One user table: a user can belong to many counties with different roles; the UI must show which county you are in.
  - Two systems: duplicate logins and code.
- Hard to change later: **Yes**. Merging account systems later is painful.
- Options:
  - **One user table; roles per county decide what a user sees:** a person can be an applicant in one county and staff
    in another. *(Recommended)*
  - Separate applicant and staff systems (two apps, two logins).

**C3. ⬜ Staff roles** (partly chosen: Reviewer)
- What it is: the fixed roles a county can give its staff. The workflow (D) decides *what* each person does; roles
  decide *what they are allowed to do*.
- Context: County teams range from one person doing everything to dozens of reviewers by discipline.
- Implications:
  - Fewer roles: simpler permissions and fewer screens.
  - Intake as a workflow step (not a role) keeps it flexible for small counties.
  - Each extra role needs its own screens and permission tests.
- Hard to change later: **Partly**
- Options (pick a set):
  - **Reviewer:** confirms or edits or dismisses findings, writes comments, pass/fail on their tasks. *(chosen)*
  - **Review lead / supervisor:** assigns work, sees everything, sends corrections, approves.
  - **Intake clerk:** accepts or returns submissions after the completeness check.
  - **County admin:** builds workflows, manages permit types, documents, users.
  - **Read-only:** managers and auditors.
  - **Outside reviewer:** a third-party firm or other agency, limited to what it is given (A11).
- **Recommended:** Reviewer, Review lead, County admin. Intake is a workflow step, not a role (any reviewer or
  lead can do it). A one-person county gives one person all three roles.

**C4. ⬜ Permission model**
- Context: Fixed roles are common. Large counties sometimes ask for custom roles.
- Implications:
  - Fixed: simple to test and audit.
  - Custom: a permission matrix UI and many more test cases; may be needed for big counties later.
- Hard to change later: **Partly**
- Options:
  - **Fixed roles (C3) with fixed permissions:** simple, easy to audit. *(Recommended)*
  - Custom roles built by each county from a permission list.
- Why: the per-county differences live in the workflow (D), so roles can stay fixed.

**C5. ⬜ Applicant companies**
- What it is: whether firms (engineering companies) share applications among their staff.
- Context: Engineering firms and contractor offices have several staff working on the same applications.
- Implications:
  - Companies: access survives when an employee leaves; needs company admins and ownership transfer.
  - Single user: work is stuck when that person leaves.
- Hard to change later: **Partly**
- Options:
  - **Company with members; applications belong to the company:** colleagues can continue each other's work.
    *(Recommended; GovWell has this)*
  - Applications belong to one user; others are added as contacts.

**C6. ⬜ Second factor for staff**
- Context: County security questionnaires ask about multi-factor login.
- Implications:
  - Authenticator-app codes plus recovery codes; some support load for lost phones.
- Hard to change later: **No**
- Options:
  - **Optional at first, required for staff before the first real county:** *(Recommended)*
  - Required from day one.
  - None.

**C7. ⬜ How sessions are kept**
- Context: The backend is FastAPI; the frontend is Next.js.
- Implications:
  - Server sessions: one lookup per request; instant logout of staff who leave (important).
  - JWT: refresh-token handling; hard to revoke.
  - Hosted auth: cost per user, and user data with another vendor (questionnaires).
- Hard to change later: **Partly**
- Options:
  - **Server sessions in an httpOnly cookie** (stored in Postgres or Redis): easy to log out and revoke. *(Recommended)*
  - JWT tokens: stateless, harder to revoke.
  - A hosted auth service (Auth0, Clerk, Supabase Auth): faster, but costs money and keeps user data elsewhere.

**C8. ⬜ Invitations**
- Context: Staff accounts must be controlled by the county.
- Implications:
  - Invitations need email sending (J1).
- Hard to change later: **No**
- Options:
  - **The county admin invites staff by email; applicants sign up themselves.** *(Recommended)*
  - Anyone signs up and the admin approves.

**C9. ✅ People on an application** (decided: only the submitting user; T3.5 dropped)
- What it is: an application involves an owner, an applicant, an engineer of record, an architect and a contractor,
  not always the same person.
- Context: Owners often must authorise applications. The engineer of record answers structural comments.
- Implications:
  - Contacts with roles and permissions per application; emails to people without accounts.
- Hard to change later: **Partly**
- Options:
  - **Contacts with a role on each application. The applicant and invited contacts can log in and act; others only
    get emails.** *(Recommended; GovWell's Contacts tab)*
  - Only the submitting user.

**C10. ⬜ Checking engineer licences**
- What it is: the seal check reads name, licence number and expiry. A state licensing board can confirm the licence
  is real and active.
- Context: State licensing boards (e.g. California BPELSG, Texas TBPELS) have online lookups. Few have APIs, and their terms of use differ.
- Implications:
  - Per-state work and a terms check. Catches expired or fake licences, which is high value for counties.
- Hard to change later: **No**. It is an agent block.
- Options:
  - **Later, as an agent block:** look up the state board where it has an online search or data file; until then, show
    what the seal says. *(Recommended)*
  - Now, for one state.
  - Never.

**C11. ⬜ Our staff's access to county data**
- What it is: support and debugging need access, but counties expect control.
- Context: SOC 2 audits and county contracts ask how vendor staff reach customer data.
- Implications:
  - Access grants and logs to build; debugging is slower.
- Hard to change later: **No**
- Options:
  - **No access by default. Time-limited support access that the county grants. Every access goes in the audit log.**
    *(Recommended)*
  - Full access for our team.

---

### D. Input layer (application and intake)

**D1. ✅ Who submits** — *Applicant portal* (2026-11-08)
- Context: GovWell, Accela and others all have applicant portals.
- Implications:
  - Applicant experience matters: support questions from the public; accessibility rules (M3).
- Hard to change later: **Partly**
- Options: **applicant portal** *(chosen)*, county staff only, both.

**D2. ⬜ How permit forms are defined**
- What it is: the fields of the application form for each permit type and county.
- Context: Every county's form differs. GovWell has a form builder.
- Implications:
  - Definition file: one form renderer; the same definition validates on the server; an admin editor later.
  - Builder now: a large UI project before the first county.
  - Fixed form: breaks no-hardcoding and needs code per county.
- Hard to change later: **Yes**. If forms start fixed in code.
- Options:
  - **Form definition as JSON/YAML (JSON Schema-like), rendered by one generic form component;** the county admin
    edits it in a simple editor later. *(Recommended)*
  - A drag-and-drop form builder now.
  - A fixed form in code. *(Breaks no-hardcoding)*

**D3. ⬜ Required documents**
- What it is: the upload slots and when each is required.
- Context: County checklists list documents and when each is needed.
- Implications:
  - Conditions need a small rule format on form answers (e.g. `new_foundation == yes`). The intake check reads the same rules.
- Hard to change later: **Partly**
- Options:
  - **Per permit type, per county: a list of document types with conditions** ("geotech report required if new
    foundation"; "letter of authority if the applicant is not the owner"). *(Recommended)*
  - Fixed slots for every county (today's `intake.SLOTS`).
  - One free upload box.

**D4. ⬜ Document type detection**
- What it is: knowing which file is the drawing set, the geotech report, the calcs and so on.
- Context: Applicants mislabel files. Our documents step already classifies documents.
- Implications:
  - Slot plus check: reuses the documents step; mismatches are shown at intake.
- Hard to change later: **No**
- Options:
  - **The applicant uploads into a slot, then extraction checks it** (flags "this slot has a geotech report, but it looks
    like calcs"). *(Recommended)*
  - Only what the applicant says.
  - Only AI classification of one big upload.

**D5. ⬜ How drawings are uploaded**
- Context: Most counties ask for one combined, bookmarked PDF per discipline.
- Implications:
  - Big files (100+ MB) need uploads straight to storage (K6). Our pages step already splits combined sets.
- Hard to change later: **No**
- Options:
  - **One combined PDF per set** (the US norm), with separate sheet PDFs also accepted. *(Recommended)*
  - One PDF per sheet only.
- Limits: PDF only for drawings and reports; images for photos. Size limit per file (decided in K).

**D6. ⬜ Property information**
- Context: An address leads to parcel, zoning and flood zone, and to coordinates for seismic and wind values (H5).
- Implications:
  - Geocoding: the US Census geocoder is free; Google and Mapbox cost per lookup. GIS per county later.
- Hard to change later: **No**
- Options:
  - **Address with autocomplete (a geocoding API), then parcel number entered by hand:** *(Recommended first)*
  - Parcel lookup from the county's GIS: later, per county.
  - Free text only.
- Why: the address also gives coordinates, which the code checks use (seismic and wind values for the site, H5).

**D7. ⬜ Drafts**
- Context: Long forms with large uploads get interrupted.
- Implications:
  - Drafts are stored on the server; old drafts need a clean-up rule.
- Hard to change later: **No**
- Options:
  - **Auto-save a draft as the applicant types; submit when complete.** *(Recommended)*
  - No drafts.

**D8. ⬜ Record number**
- Context: Counties have existing numbering formats, and staff may need numbers that match their system.
- Implications:
  - A per-county counter that never gives two applications the same number; a configurable format.
- Hard to change later: **Yes**. Once numbers are issued.
- Options:
  - **`<TYPE>-<YY>-<NNNN>` per county** (e.g. `BLD-26-0001`), format configurable. *(Recommended; GovWell style)*
  - A random ID only.

**D9. ⬜ Completeness check at intake**
- What it is: what happens when required items are missing.
- Context: Incomplete submissions are a major cause of delay. Some laws set completeness deadlines, e.g. California's Permit Streamlining Act for development applications.
- Implications:
  - Two stages: applicants get fast feedback, and a person still accepts (county control).
  - Block until complete: frustrating when a condition is set up wrong.
  - Accept all: reviewer time is wasted on incomplete sets.
- Hard to change later: **No**
- Options:
  - **Instant check while uploading (missing slots); full check after extraction (seals, sheet index vs sheets, cited
    reports present). A person accepts or returns the submission.** *(Recommended)*
  - Block submission until complete.
  - Accept everything; check only in review.

**D10. ⬜ Certification and signature**
- Context: Applicants certify that the information is true. US e-signature laws (ESIGN, UETA) accept electronic signatures.
- Implications:
  - Checkbox + typed name + time: usually enough; some counties want an owner signature as well.
- Hard to change later: **No**
- Options:
  - **A checkbox with typed name and timestamp, stored with the IP.** *(Recommended first)*
  - A drawn signature (as in GovWell).
  - An e-signature service (DocuSign): later if a county needs it.

**D11. ⬜ Upload safety**
- What it is: uploads come from the public.
- Context: Public uploads are an attack route; PDFs can carry scripts and malformed content.
- Implications:
  - A ClamAV scanner service; a few seconds per file; PDFs are only rendered on the server, never run.
- Hard to change later: **No**
- Options:
  - **Virus scan every file (ClamAV); reject password-protected or broken PDFs with a clear message; limits on pages and
    size per file.** *(Recommended)*
  - No scan.

**D12. ⬜ Digitally signed PDFs (electronic seals)**
- What it is: many states allow engineers to seal drawings with a digital signature in the PDF. A change after
  signing breaks the signature.
- Context: Many states allow digital seals. Changing a signed PDF breaks the signature, which shows tampering.
- Implications:
  - Read signatures (e.g. with pyHanko). Approval stamps go on a copy (I8) so the engineer's signature stays valid.
- Hard to change later: **Partly**
- Options:
  - **Read and show PDF digital signatures (signer, date, valid or broken) as part of the seal check. Never change the
    original file; stamps go on a copy.** *(Recommended)*
  - Ignore digital signatures; check only the stamp image.

**D13. ⬜ Submission standards**
- What it is: counties publish rules for electronic plans: minimum sheet size, readable scale, bookmarks per sheet,
  flattened layers, a blank area for the county stamp, file naming.
- Context: County electronic-plan guides set rules: sheet size, scale, bookmarks, no password, space for the county stamp.
- Implications:
  - Mostly cheap checks (page size, bookmarks, encryption) in the completeness agent.
- Hard to change later: **No**
- Options:
  - **Per-county list of standards, checked at intake by the completeness agent.** *(Recommended)*
  - None.

---

### E. Extraction layer

**E1. ✅ Extraction design** — *design v2* (already built)
- Gemini reads and rules check: grounding, set check, recall check. Steps: pages → documents → sheets → reports → facts.
  See `docs/SYSTEM_DESIGN_V2.md`.
- Context: Design v2: Gemini reads pages; rules check grounding and completeness.
- Implications:
  - Accuracy depends on the model (G1, G7); the cache keeps re-runs cheap.
- Hard to change later: **Partly**

**E2. ⬜ OCR engine**
- What it is: reading text from scanned pages. Today: **Tesseract on every page** (a second reader: text hides in
  pasted images and vector lettering; a low-text-only rule missed ~13,000 words, 2026-11-05) plus the Gemini image read.
- Context: Tesseract is free and local, but weak on handwriting, rotated and tiny text. Cloud OCR costs roughly a dollar or two per thousand pages.
- Implications:
  - Keep: no cost; data stays with us.
  - Cloud OCR: better scans; data goes to another vendor (B6, G4); cost per page.
  - Gemini only: no word boxes, so findings are harder to ground on the page.
- Hard to change later: **No**. OCR is isolated in the ingest step.
- Options:
  - **Keep Tesseract + Gemini; measure on scanned sheets; revisit if recall is low.** *(Recommended)*
  - Cloud OCR (Google Document AI, Azure Document Intelligence, AWS Textract): better on scans, costs per page.
  - Gemini only, without OCR: fewer parts, but harder to ground text to boxes.

**E3. ⬜ When extraction runs**
- Context: Reviewers often open a submission days after it arrives.
- Implications:
  - On submit: results are ready when the reviewer opens it; cost is spent even on withdrawn applications.
  - On open: the reviewer waits.
- Hard to change later: **No**
- Options:
  - **On submit, per submission version; on resubmit only changed files run (unchanged files hit the cache).**
    *(Recommended)*
  - Only when a reviewer opens the application.

**E4. ⬜ What extraction stores**
- Context: Part 2 says agents use only stored data.
- Implications:
  - Richer store: a bigger database. The data contract must be versioned when extraction changes, because agents depend on it.
- Hard to change later: **Yes**. Agents are built on it.
- Options:
  - **Everything the agents need, all with evidence:** sheets, views, references, notes, tables, seals, title blocks,
    report sections, facts, citations. Plus a "data contract" document for agents. *(Recommended)*
  - Minimal data; agents read PDFs as needed. *(Breaks Part 2)*

**E5. ⬜ Extraction quality gate**
- What it is: what to do when extraction is unsure (low confidence, unreadable scan).
- Context: Some pages are unreadable (bad scans, photos of sheets).
- Implications:
  - Flags and continue: more for the reviewer to look at.
  - Stop: delays the applicant; the threshold needs tuning.
- Hard to change later: **No**
- Options:
  - **Show "needs check" flags to the reviewer and continue.** *(Recommended; today's behaviour)*
  - Stop and ask the applicant for a better file.
  - Both: stop only below a hard threshold (unreadable page).

**E6. ⬜ Reviewers fixing extracted data**
- What it is: a reviewer sees a misread value (a wrong sheet number, a seal date read wrongly).
- Context: Reviewers will find misreads.
- Implications:
  - Corrections must survive re-runs (re-extraction must not wipe them); every correction is audited.
- Hard to change later: **Partly**
- Options:
  - **The reviewer corrects it in place. The correction is stored next to the original read, with who and when.
    Agents re-run on the corrected data. Corrections become test data (with permission, B6).** *(Recommended)*
  - Reviewers can only dismiss findings, not fix data.

**E7. ⬜ When extraction fails**
- Context: Model calls fail or time out; big sets take long.
- Implications:
  - Each step must be safe to repeat; a partial-results screen; alerts (L4).
- Hard to change later: **No**
- Options:
  - **Retry each step automatically. Keep partial results. Show which files or pages failed, with a re-run button.
    Alert our team.** *(Recommended)*
  - The whole run fails.

**E8. ⬜ How fast results must be ready**
- What it is: the time from submit to findings ready; reviewers usually start days later.
- Context: The time to ready sets how many workers run in parallel and how close we get to the AI provider's rate limits.
- Implications:
  - Faster means more parallel calls and cost; slower risks reviewers opening half-done results.
- Hard to change later: **No**
- Options:
  - **Within 1 hour for a 100-sheet set; the reviewer sees progress.** *(Recommended)*
  - Within minutes (needs more parallel workers and cost).
  - Overnight.

---

### F. Assistant layer (agents and workflows)

**F1. ✅ How workflows are set up** — *Visual workflow builder, per county* (2026-11-08)
- Context: Visual builders are familiar from Zapier and n8n. GovWell configures each town itself, without a builder.
- Implications:
  - A big UI project; needs checks (no dangling steps), versions (F8) and test runs (F12). Some counties will still ask us to build their workflow for them.
- Hard to change later: **Partly**
- Options: **visual builder in the browser** *(chosen)*, config file per county, fixed templates to pick from.

**F2. ✅ People in the loop** — *Staff confirm every finding* (2026-11-08)
- Context: GovWell AutoCheck works the same way: staff confirm every decision.
- Implications:
  - Every finding needs a fast review screen; throughput depends on reviewers; legally safer (M5).
- Hard to change later: **Partly**
- Options: **staff confirm every finding** *(chosen)*, configurable per step, agents send directly.

**F3. ⬜ Block kinds in the first version**
- What it is: what a county can place in its workflow.
  - **Check blocks:** our agents: completeness, sheets & index, references, seals, report citations, drawings vs
    reports, code checks.
  - **Human blocks:** "reviewer of discipline X confirms findings", "lead approves", "return to applicant".
  - **Condition blocks:** branches ("if geotech report missing → return"; "if residential → skip fire").
  - **Custom AI agent block:** the county writes an instruction in plain English; an LLM runs it on the stored data.
  - **Notify blocks:** email someone at a step.
- Context: Each block kind adds runner logic, UI and tests.
- Implications:
  - Check + human + condition: reliable first version.
  - Custom agents add cost and prompt-injection risk, and need test runs (F12).
  - Notify blocks duplicate standard emails (J2).
- Hard to change later: **No**. Block kinds can be added later.
- Options:
  - **Check + human + condition blocks first; custom agent and notify next.** *(Recommended)*
  - All five at once.
  - Check + human only.
- Why: custom agents need guardrails (F7). Ship the reliable blocks first.

**F4. ⬜ How the workflow maps to the county's staff**
- What it is: assigning human blocks to people.
- Context: Staff change, go on leave and cover for each other.
- Implications:
  - Queues: one person can sit in many; leave is handled by changing queue members.
  - Named people: breaks when staff change.
  - Role only: too coarse for discipline review.
- Hard to change later: **Partly**
- Options:
  - **Assign human blocks to a discipline queue** (structural, geotech…). The county admin says which staff are in each
    queue, so one person can be in all of them. *(Recommended)*
  - Assign to named people directly.
  - Assign by role only.

**F5. ⬜ Builder library**
- Context: React Flow (xyflow) is MIT-licensed. n8n uses a 'Sustainable Use' licence that limits commercial embedding. Node-RED is Apache 2.0, but it is a separate app.
- Implications:
  - React Flow: we build the block UI, but own the format and data.
  - Embedding n8n: licence problems for a SaaS; data and permissions outside our app.
  - Own canvas: months of work for little gain.
- Hard to change later: **Partly**
- Options:
  - **React Flow (xyflow):** an open-source node editor for React; we own the workflow format. *(Recommended)*
  - Embed n8n or Node-RED: a ready builder, but a separate app with its own licence and data model. Hard to make county-safe.
  - Our own canvas from scratch.

**F6. ⬜ Workflow runner (engine)**
- What it is: the code that runs a workflow, waits for people, and resumes.
- Context: Workflows wait days for people; steps fail and retry.
- Implications:
  - Own runner: fits our stack (RQ, Postgres); we must handle retries, waits, timeouts and resuming after crashes.
  - Temporal: robust, but a new service to run and learn.
  - Prefect/Airflow: built for data pipelines, not for waiting on people.
- Hard to change later: **Yes**. Unless the workflow format is kept independent of the runner.
- Options:
  - **Our own small runner:** the workflow is a stored graph; each step is a job on the existing RQ queue; state is in
    Postgres; human steps pause until done. *(Recommended for now)*
  - Temporal: durable workflows, strong retries; one more service to run and learn.
  - Prefect / Airflow: built for data pipelines, not human waits.
- Why: our workflows are small graphs (tens of steps). If retries and timers grow complex, move to Temporal.
- Added 2026-11-15: LangGraph (in the early plan, left out of these options by mistake) is used **inside each AI agent**
  for its reasoning loop (read, look, decide, flag, with tool calls). The runner above runs the county workflow and the human waits.

**F7. ⬜ What agents may do (agent design)**
- Context: Drawings and reports contain text that could be read as instructions to the AI (prompt injection).
- Implications:
  - Fixed tools: the tools are the data contract (E4); a limit on steps and tokens per agent; document text is always treated as data.
  - Raw PDF access: costly and hard to ground.
  - Rules only: no custom agents.
- Hard to change later: **Partly**
- Options:
  - **Agents read stored data through a fixed set of tools** (get sheets, facts, references, code sections, search).
    They return findings in one schema (sentence, evidence boxes, code section, confidence). Findings without
    evidence are dropped. *(Recommended)*
  - Free agents with raw PDF access.
  - Rule code only, no LLM agents.

**F8. ⬜ Workflow versions**
- What it is: a county edits its workflow while applications are in review.
- Context: Counties will edit workflows while applications are mid-review.
- Implications:
  - Stored versions that never change; applications point to a version; a tool to move them.
- Hard to change later: **Yes**. If versions are not kept from the start.
- Options:
  - **Workflows are versioned; an application keeps the version it started with; the admin can move it on.**
    *(Recommended)*
  - Always use the latest workflow.

**F9. ⬜ What starts a workflow**
- Context: Re-runs cost AI calls.
- Implications:
  - Findings must be stable across runs, so decisions on unchanged findings carry over.
- Hard to change later: **No**
- Options:
  - **Submit, resubmit, and a manual "re-run" button for staff.** *(Recommended)*
  - Submit only.

**F10. ⬜ Starter templates**
- Context: Counties do not want to start from a blank canvas.
- Implications:
  - We maintain the templates; onboarding is faster.
- Hard to change later: **No**
- Options:
  - **Ship 2–3 templates** ("one-person review", "discipline review", "residential quick review") that a county copies
    and edits. *(Recommended)*
  - Every county starts from an empty canvas.

**F11. ⬜ Finding format**
- Context: One review screen, one report and one set of metrics need one format.
- Implications:
  - Every agent must produce it; the schema is versioned.
- Hard to change later: **Yes**. Reports and metrics depend on it.
- Options:
  - **One finding schema for all agents:** kind, sentence, severity, evidence (document, page, box, quote), code section,
    agent and version, status (suggested / confirmed / edited / dismissed). *(Recommended)*
  - Per-agent formats.

**F12. ⬜ Testing a workflow before it goes live**
- What it is: a county admin changes the workflow and wants to know what it will do.
- Context: Admins need confidence before publishing a change.
- Implications:
  - Sample applications per county; each test run costs AI calls (show the estimate, G3).
- Hard to change later: **No**
- Options:
  - **"Test run" on a sample or past application. It shows the findings and the path taken, without notifying anyone.
    Publish when happy.** *(Recommended)*
  - Changes go live at once.

**F13. ⬜ Who writes agents**
- Context: County-written agents vary in quality.
- Implications:
  - Custom agents need test runs and accuracy labels. A shared library gives a network effect, but raises permission and ownership questions.
- Hard to change later: **Partly**
- Options:
  - **We write the check agents. Counties make custom agent blocks (plain-English instructions). A good custom agent
    can become a shared library agent for all counties, with permission.** *(Recommended)*
  - Only us.
  - Counties write code (plugins). *(Security risk)*

**F14. ⬜ The same issue found by several agents**
- Context: Several agents can flag the same issue (e.g. references and the code check).
- Implications:
  - Matching by evidence overlap; risk of merging two different issues.
- Hard to change later: **No**
- Options:
  - **Merge findings that point to the same evidence; show which agents agreed.** *(Recommended)*
  - Show all separately.

**F15. ⬜ County checklists as agents**
- What it is: most building departments publish plan-review checklists (e.g. a structural checklist). Each item is a
  check.
- Context: Many departments publish plan-review checklists (e.g. structural checklists).
- Implications:
  - Mapping work per county; a coverage report ('which items are automated') is a strong sales argument.
- Hard to change later: **No**
- Options:
  - **Import a county's checklist. Each item maps to an existing check or becomes a custom agent item, so the review
    covers the county's own list.** *(Recommended; fits "configured per county")*
  - Ignore checklists.

---

### G. AI models and cost

**G1. ⬜ LLM provider**
- What it is: today extraction uses Gemini (gemini-3.8-flash).
- Context: Gemini is cheap and strong on images. The best model changes every few months.
- Implications:
  - Adapter: small cost now; freedom later.
  - Switch now: re-tune prompts and re-score.
  - Several now: double tuning and scoring.
- Hard to change later: **Partly**. Prompts are tuned per model.
- Options:
  - **Keep Gemini for extraction; put every model call behind one small adapter, so another provider can be added per
    task.** *(Recommended)*
  - Switch to Claude or OpenAI.
  - Several providers from the start.

**G2. ⬜ Model per task**
- Context: Reasoning models cost several times more per call.
- Implications:
  - Lower cost; each task needs its own score run.
- Hard to change later: **No**
- Options:
  - **A fast, cheap model for extraction reads; a stronger model only for agents that reason** (code checks, custom
    agents), chosen per block. *(Recommended)*
  - One model for everything.

**G3. ✅ Cost control** (decided: estimate before a run, monthly budget per county, cache, re-run only changed pages)
- Context: One set can need from dozens to hundreds of calls.
- Implications:
  - Budget counters per county; the cache makes resubmittals cheap.
- Hard to change later: **No**
- Options:
  - **Estimate the calls before a run and show it; budget per county per month; cache on prompt + data; re-run only
    changed pages.** *(Recommended; today's rule)*
  - No limits.

**G4. ✅ Data privacy with the AI provider** (decided 2026-11-18: paid-tier providers (no training, zero retention where offered) now; move to private/self-hosted models later)
- Context: Paid API tiers (Gemini included) state they do not train on customer data. Counties ask about this in procurement.
- Implications:
  - Paid tier only; check retention and US-region options.
  - Self-hosted: GPUs to run; much weaker on drawings today.
- Hard to change later: **Partly**
- Options:
  - **Paid API tier with no training on our data, plus a zero-retention option where offered; written in our terms
    for counties.** *(Recommended)*
  - Self-hosted open models: full control, much weaker on drawings today.

**G5. ⬜ How we measure accuracy**
- Context: Claims like 'X% faster' and 'Y% found' need numbers.
- Implications:
  - Writing answer keys takes hours per set; scoring before each release slows releases slightly.
- Hard to change later: **No**
- Options:
  - **Answer keys per test set; precision (real findings) and recall (issues found) per finding type; Tide held out;
    a score run before every release.** *(Recommended; today's practice)*
  - Reviewer feedback only.
- Add: confirmed / dismissed decisions from reviewers become new test data (with county permission).

**G6. ⬜ Prompts and agent versions**
- Context: Prompt changes change results.
- Implications:
  - Prompt changes go through code review and the score run; every finding can be traced to a prompt version.
- Hard to change later: **No**
- Options:
  - **Prompts in files in the repo, versioned; each finding records the agent and prompt version.** *(Recommended)*
  - Prompts editable in the database.

**G7. ⬜ Model changes and outages**
- What it is: providers retire models, release new ones, and sometimes go down.
- Context: Providers retire model versions, often within a year.
- Implications:
  - Pin model versions; re-score on a schedule; plan migrations.
- Hard to change later: **No**
- Options:
  - **A new model is used only after it passes the score run (G5). On an outage, queue and retry; no silent switch to
    another model.** *(Recommended)*
  - Always use the provider's latest model.
  - Automatic fallback to a second provider (needs G1 multi-provider and a score run for it).

---

### H. Building-code checks

**H1. ✅ Which codes first** (decided 2026-11-24: structural + geotech, IBC ch. 16-19 and ASCE 7 ch. 11, 12, 20; see `docs/AGENT_PLAN.md`)
- What it is: US counties adopt model codes (IBC for buildings, IRC for houses, ASCE 7 for loads), sometimes as a
  state code (California CBC, Texas uses IBC/IRC by city), plus local amendments.
- Context: The IBC structural chapters are 16 (loads), 17 (special inspections) and 18 (soils and foundations); ASCE 7 gives seismic and wind loads. The CBC is California's IBC-based code. Most states use the IBC with amendments.
- Implications:
  - The structural chapters match the facts we already extract; other chapters later.
  - IRC first only if A3 picks residential.
- Hard to change later: **No**
- Options:
  - **IBC structural chapters (16 loads, 17 special inspections, 18 soils and foundations) + ASCE 7 seismic and wind,
    for the editions in our test sets (CBC 2016/2019/2022).** *(Recommended)*
  - IRC (houses) first.
  - Full IBC.

**H2. ✅ How we get code text** (legal question: ICC codes are copyrighted) (decided 2026-11-24: our own summaries and values, no licence for now)
- Context: The ICC holds copyright on the model codes. Court cases on codes adopted into law (ASTM v. Public.Resource.Org, ICC v. UpCodes) have not settled the question fully. The ICC sells licences (Digital Codes) and partners with Archistar.
- Implications:
  - Summaries only: legally safe, but agents reason with less text, which may lower accuracy.
  - Licence: cost, and the ICC is both a possible partner and a competitor's partner.
  - Scraping: legal risk.
- Hard to change later: **Partly**
- Options:
  - **Store only section numbers, titles and our own short summaries; link to the official text** (ICC Digital Codes,
    the free public view); the county or reviewer uses their own licence for the full text. *(Recommended first)*
  - License the code text from ICC or a vendor (UpCodes and others) to show and search full sections.
  - Scrape the full text. *(Not allowed; copyright)*

**H3. ✅ How code checks work** (decided 2026-11-24, revised 2026-11-25: one table of check rows run by the `design_checks` rules agent; the text-requirement LLM agent is later; see `docs/AGENT_PLAN.md` §3-6)
- Context: Numeric limits suit rules; wording-based requirements suit an LLM.
- Implications:
  - Rules: exact and testable, but each must be written.
  - LLM: flexible, but may invent; citations and evidence are required.
  - Both kinds: the best balance; two systems to maintain.
- Hard to change later: **No**
- Options:
  - **Two kinds:**
    - **numeric checks as small rules on extracted facts** (e.g. drawing SDS vs the value for the site and code
      edition; required special inspections listed);
    - **text checks as an LLM agent that gets the relevant code sections** and must cite section and evidence.
    *(Recommended)*
  - LLM only.
  - Rules only (a code-to-rule translation project; slow).

**H4. ⬜ Adopted code edition per county**
- Context: Adoption differs: California adopts statewide on a 3-year cycle; Texas cities adopt individually. In Oaks, the drawings cite the 2016 CBC and a later report the 2019 CBC.
- Implications:
  - A table per county with editions, dates and amendments to maintain.
- Hard to change later: **No**
- Options:
  - **County config: adopted codes and editions, effective dates, local amendments as text.** The check compares the
    edition on the drawings with the edition the county had adopted on the submission date. *(Recommended)*
  - One national edition for everyone.

**H5. ✅ Site hazard values (seismic and wind)** (decided 2026-11-24: USGS lookup by coordinates, stored, fails soft; built later; see `docs/AGENT_PLAN.md` §8)
- Context: The USGS seismic design web services return design values for a location, code edition and site class.
- Implications:
  - A dependency on an outside API (with caching). An independent check of both the drawings and the geotech report is a strong finding.
- Hard to change later: **No**
- Options:
  - **Look up from official services by coordinates** (USGS seismic design data; ASCE hazard tool), stored with the
    application. *(Recommended)*
  - Trust the values in the geotech report.
- Why: it lets us check both the drawings and the report against an independent source.

**H6. ⬜ Local amendments**
- Context: Counties amend model codes locally.
- Implications:
  - Counties must give us the text; retrieval quality matters.
- Hard to change later: **No**
- Options:
  - **Text per county, retrieved by the code agent like code sections.** *(Recommended)*
  - Ignored at first.

**H7. ⬜ Which code edition applies to an application**
- What it is: the code in force on the application date usually applies, even if the county adopts a new edition
  during review.
- Depends on: H4.
- Context: Rules on which code edition applies (when a project 'vests') vary by state.
- Implications:
  - The edition is stored on the record; overrides are audited.
- Hard to change later: **No**
- Options:
  - **The edition in force on the submission date, stored on the record. Staff can override it with a reason.**
    *(Recommended)*
  - Always the current edition.

**H8. ✅ How sure a code check must be to be shown** (decided 2026-11-24: only a rule says issue; AI-only and draft-row findings are possible; switch-on bar: all rule tests pass and zero wrong issues on real projects (revised 2026-11-25); see `docs/AGENT_PLAN.md` §4, §9)
- Context: Code findings are the most likely to be wrong.
- Implications:
  - A trade-off between precision and recall; reviewer trust is lost quickly to false findings.
- Hard to change later: **No**
- Options:
  - **Show code findings only with a cited section and evidence. Mark them "possible" when the agent is unsure, and
    rank them below sure ones.** *(Recommended)*
  - Show everything.
  - Show only sure findings (fewer issues found).

---

### I. Review layer

**I1. ⬜ Findings into comments**
- Context: This is GovWell AutoCheck's pattern.
- Implications:
  - AI-drafted text; edits are tracked (I10).
- Hard to change later: **No**
- Options:
  - **One click "make comment" from a finding; edit the text; code section and evidence carried over.**
    *(Recommended; GovWell's AutoCheck pattern, with evidence)*
  - Reviewers write comments separately.

**I2. ⬜ Comment templates**
- Context: Counties keep standard comment libraries.
- Implications:
  - Import work per county; agents write in the county's wording.
- Hard to change later: **No**
- Options:
  - **Per-county library of standard comments, linked to code sections; agents draft in that wording.** *(Recommended)*
  - No templates.

**I3. ⬜ Markup on drawings**
- Context: Bluebeam Revu is the de facto reviewer tool.
- Implications:
  - Boxes: cheap, on our viewer.
  - Full redline: a large build.
  - Bluebeam alongside: reviewers keep their habits, but comments live in two places.
- Hard to change later: **No**
- Options:
  - **Boxes and pins with a comment, on our viewer (we already draw boxes).** *(Recommended first)*
  - Full redlining (clouds, arrows, measuring to scale): later.
  - Use Bluebeam alongside.

**I4. ⬜ Who sees comments when**
- Context: Applicants dislike piecemeal comments; counties want one letter per round.
- Implications:
  - Needs a 'round' concept and a release step.
- Hard to change later: **Partly**
- Options:
  - **The applicant sees comments only when the round is released** (after all reviewers finish, as in GovWell).
    *(Recommended)*
  - Comments visible as soon as written.

**I5. ⬜ Corrections report**
- Context: The letter is the formal record of the round.
- Implications:
  - A PDF generator, evidence image crops, county letterhead.
- Hard to change later: **No**
- Options:
  - **A PDF generated from the open comments: grouped by discipline, with sheet, code section and a small image of
    the evidence.** *(Recommended)*
  - Plain list.

**I6. ⬜ Applicant responses**
- Context: Applicants answer each comment in a response letter.
- Implications:
  - Structured answers make re-review faster.
- Hard to change later: **Partly**
- Options:
  - **The applicant answers each comment (text + where fixed) and uploads changed files; the reviewer marks each
    resolved.** *(Recommended)*
  - A new upload only.

**I7. ⬜ Resubmittal**
- Context: Resubmittals are where review time goes: finding what changed.
- Implications:
  - Sheet matching by number, re-extracting only changed files, carrying decisions over, re-checking 'is the issue gone?'.
- Hard to change later: **Partly**
- Options:
  - **A new version of the set; we match sheets by number; show changed, added and removed sheets; re-run agents;
    check whether each open comment's issue is gone.** *(Recommended)*
  - Treat each resubmittal as a new application.

**I8. ⬜ Approval**
- Context: The approved, stamped set is what is built from.
- Implications:
  - Stamping copies (D12); legal wording per county; the record is locked.
- Hard to change later: **No**
- Options:
  - **Each discipline passes; the lead approves; we stamp the approved sheets (PDF stamp with name, date, record
    number); the record locks.** *(Recommended)*
  - An "approved" status with no stamped set.
- Note: legal sign-off stays with the county's licensed staff (1.4).

**I9. ⬜ Due dates**
- Context: Some states set review time limits (e.g. Florida statute 553.792).
- Implications:
  - Working-day calendars and holidays per county; feeds the reports (J5).
- Hard to change later: **No**
- Options:
  - **Target days per round per county (e.g. 10 working days); show what is due and overdue in queues.** *(Recommended)*
  - None.

**I10. ⬜ Reviewer decision recording**
- Context: Today, reviewer ticks live only in the browser.
- Implications:
  - Every decision stored with who and when. It is sensitive (staff performance); counties and unions may care.
- Hard to change later: **Yes**. History cannot be filled in later.
- Options:
  - **Store every confirm / edit / dismiss with the user, time and reason; it feeds accuracy (G5) and the audit trail.**
    *(Recommended; replaces today's ticks in localStorage)*
  - Keep it in the browser only. *(Not for production)*

**I11. ⬜ Internal notes vs comments to the applicant**
- Context: Staff need to talk without the applicant seeing.
- Implications:
  - Visibility rules; a test that internal notes never leak.
- Hard to change later: **No**
- Options:
  - **Two kinds: internal notes (staff only) and comments (sent when the round is released).** *(Recommended)*
  - Comments only.

**I12. ⬜ Assigning work**
- Depends on: F4.
- Context: Small counties self-assign; large ones have leads.
- Implications:
  - Queue screens; workload numbers.
- Hard to change later: **No**
- Options:
  - **The lead assigns, or a discipline queue where reviewers pick work. Auto-assign by workload later.**
    *(Recommended)*
  - Auto-assign now.

**I13. ⬜ Two people on one application**
- Context: Several reviewers work on the same application.
- Implications:
  - Version checks on save (optimistic locking).
- Hard to change later: **No**
- Options:
  - **Each reviewer works on their own tasks. Edits to the same comment are saved with a version check, so no one
    silently overwrites another.** *(Recommended)*
  - Lock the whole application while one person works.

**I14. ⬜ Priority and expedited review**
- Context: Some counties offer expedited review, often for a fee.
- Implications:
  - A sort order and a flag.
- Hard to change later: **No**
- Options:
  - **A priority flag on the record that sorts queues. Paid expedite is a county policy, recorded only.**
    *(Recommended)*
  - Not supported.

---

### J. Notifications, activity and reporting

**J1. ⬜ Email sending**
- Context: Email to government addresses is often filtered as spam.
- Implications:
  - SPF, DKIM and DMARC set up for our domain; a provider data agreement.
- Hard to change later: **No**
- Options:
  - **A transactional email service (AWS SES, Resend or Postmark) behind a small adapter; a log mailer in dev.**
    *(Recommended)*
  - Our own SMTP server.

**J2. ⬜ Which events notify**
- Context: Too many emails get ignored.
- Implications:
  - Templates per event, with per-county wording.
- Hard to change later: **No**
- Options:
  - **Submitted, returned at intake, assigned to me, round released (corrections), resubmitted, approved, password
    reset.** *(Recommended)*
  - Everything.

**J3. ⬜ Activity log**
- Context: Audits and public records requests need history.
- Implications:
  - Every action writes an entry that is never changed.
- Hard to change later: **Yes**. History cannot be filled in later.
- Options:
  - **One activity table: every action on an application (who, what, when), shown as a tab** (as in GovWell).
    It is also the audit trail. *(Recommended)*
  - Logs only in server files.

**J4. ⬜ In-app notifications**
- Context: Reviewers live in their queue.
- Implications:
  - The queue must show what is new.
- Hard to change later: **No**
- Options:
  - **The task queue ("my work") is the main signal; a bell icon later.** *(Recommended)*
  - A bell now.

**J5. ⬜ Reports and dashboards for supervisors**
- What it is: counties must show that review got faster (our main promise, 1.3).
- Context: Renewal depends on proving review got faster.
- Implications:
  - Timestamps on every state change from day one (J3). Per-reviewer time numbers are sensitive.
- Hard to change later: **Partly**. Only if the data is captured from the start.
- Options:
  - **From the first version:**
    - backlog;
    - days per round;
    - rounds per application;
    - findings confirmed vs dismissed;
    - time each reviewer spends per application.
    *(Recommended)*
  - Later.

**J6. ⬜ Public dashboard**
- Context: Many departments publish permit statistics.
- Implications:
  - Public data must be right; it puts the county's performance on show.
- Hard to change later: **No**
- Options:
  - **Later: public numbers (applications received, average review time), as many counties publish.**
    *(Recommended)*
  - Now.

**J7. ⬜ Data export for the county**
- Context: Counties must not be locked in.
- Implications:
  - Export formats to maintain.
- Hard to change later: **No**
- Options:
  - **CSV export of applications, comments and timings; full ZIP per application (M4).** *(Recommended)*
  - None.

---

### K. Architecture and technology

**K1. ⬜ Backend**
- Context: Python is strongest for PDF and AI work; the current stack already runs.
- Implications:
  - One app with clear modules (a modular monolith); split out only what needs scaling.
- Hard to change later: **Yes**
- Options:
  - **Keep FastAPI + Postgres + RQ worker + Redis + S3-compatible storage (SeaweedFS in dev).** Split the code into
    modules per layer: input, extraction, assistant, review, admin. *(Recommended; what we have)*
  - Rewrite in another stack.
  - Microservices per layer.
- Why: one deployable app with clear modules is enough at our size. Split later only where load needs it.

**K2. ⬜ Frontend apps**
- Context: Applicant and staff areas share components and login.
- Implications:
  - Separate route groups and access guards; one deploy.
- Hard to change later: **Partly**
- Options:
  - **One Next.js app with two areas: the applicant portal (`/<county>/…`) and the staff workspace
    (`/<county>/staff/…`).** *(Recommended)*
  - Two separate apps.

**K3. ⬜ Design system**
- Context: Carbon (IBM) is accessible and looks enterprise; pinned in DESIGN.md.
- Implications:
  - Consistent look; the applicant side may feel heavy and needs simple pages.
- Hard to change later: **Partly**
- Options:
  - **IBM Carbon for both** (already pinned in DESIGN.md); the applicant side uses simpler pages. *(Recommended)*
  - Carbon for staff, a lighter look for applicants.

**K4. ⬜ API style**
- Context: Integrations depend on a stable API.
- Implications:
  - Generated clients from OpenAPI; webhooks need signing and retries.
- Hard to change later: **Yes**. Once others integrate.
- Options:
  - **REST with OpenAPI (FastAPI gives it); webhooks out for events; an API key per county for integrations.**
    *(Recommended)*
  - GraphQL.

**K5. ⬜ Integrations with county permitting systems** (Accela, Tyler EnerGov, OpenGov, GovWell)
- Context: Accela has a public API (Construct API); Tyler and OpenGov APIs vary. Integrations are often paid projects.
- Implications:
  - Later, but a pilot may need it to avoid double entry. Store an 'external record id' from the start.
- Hard to change later: **No**
- Options:
  - **Later: our API and webhooks first; a specific connector when a pilot county needs it.** *(Recommended)*
  - Build connectors now.

**K6. ⬜ File storage and limits**
- Context: Sets reach 100+ MB.
- Implications:
  - Signed upload URLs; lifecycle rules; encryption keys.
- Hard to change later: **Partly**
- Options:
  - **S3-compatible storage; files encrypted at rest; upload straight to storage with signed URLs; up to about
    500 MB per file.** *(Recommended)*
  - Files on the server disk.

**K7. ⬜ Search**
- Context: Search needs are modest at first.
- Implications:
  - Postgres only; no new service.
- Hard to change later: **No**
- Options:
  - **Postgres full-text search (with pgvector later for meaning search).** *(Recommended)*
  - Elasticsearch or OpenSearch.

**K8. ⬜ Live progress in the browser**
- Context: Extraction takes minutes.
- Implications:
  - Server-sent events must pass through proxies; simpler than WebSockets.
- Hard to change later: **No**
- Options:
  - **Server-sent events for job and workflow progress (today the frontend polls).** *(Recommended)*
  - Keep polling.
  - WebSockets (only if we add live co-editing).

**K9. ⬜ Drawing viewer**
- What it is: today we show page images with boxes drawn on top.
- Context: Drawings are huge (e.g. 36×24 in) and vector-heavy, and pdf.js is slow on them.
- Implications:
  - Tiles: pre-rendering cost and storage.
  - pdf.js: sharp, but slow.
  - Commercial SDK: a yearly licence, but full markup.
- Hard to change later: **Partly**
- Options:
  - **Keep image tiles for speed on huge sheets, with deep zoom (tiles at several sizes); boxes and markups as an
    overlay.** *(Recommended)*
  - pdf.js (renders the real PDF in the browser; sharp text, slow on heavy drawings).
  - A commercial viewer SDK (PSPDFKit/Nutrient, Apryse): strong markup tools, licence cost.

---

### L. Hosting and operations

**L1. ⬜ Cloud**
- Context: Most county SaaS runs in commercial cloud regions; GovCloud is for federal-level rules. Start-up credit programmes exist (e.g. AWS Activate).
- Implications:
  - Gemini runs on Google Cloud, but cross-cloud traffic is small.
- Hard to change later: **Yes**. Once data lives there.
- Options:
  - **AWS (commercial region) at first; GovCloud only if a county requires it.** *(Recommended; most US government
    software runs on AWS or Azure)*
  - Azure (many counties use Microsoft 365).
  - Google Cloud (close to Gemini).
  - A cheap host (Render, Fly, Railway) for the FYP demo.
- Note for the FYP: run the demo on a cheap host or our machine; choose the production cloud before a pilot.

**L2. ⬜ Deployment**
- Context: We already have Docker images.
- Implications:
  - Managed containers: little operations work.
- Hard to change later: **Partly**
- Options:
  - **Docker images (we have them); Docker Compose for the demo; a managed container service (ECS, Cloud Run) for
    production.** *(Recommended)*
  - Kubernetes. *(Too heavy now)*

**L3. ⬜ Environments**
- Context: Changes must be tested before reaching counties.
- Implications:
  - Staging costs money; its test data must not be county data.
- Hard to change later: **No**
- Options:
  - **Dev (local), staging, production; production data never in dev.** *(Recommended)*
  - Dev and production only.

**L4. ⬜ Monitoring and backups**
- Context: Outages and data loss end contracts.
- Implications:
  - Small monthly tool costs; restore drills.
- Hard to change later: **No**
- Options:
  - **Error tracking (Sentry), structured logs, uptime check, nightly database backups with a tested restore.**
    *(Recommended)*
  - Logs only.

**L5. ⬜ Where data lives, and who can reach it**
- What it is: US counties often require data stored in the US, and may ask about staff access from abroad.
- Context: Our team works partly outside the US. Some county contracts restrict offshore access to data.
- Implications:
  - Contract wording, access logs, possibly a US-based support person; it affects sales.
- Hard to change later: **Partly**
- Options:
  - **All data and backups in a US region. Our team's access is controlled and logged (C11). We answer this openly in
    security questionnaires.** *(Recommended)*
  - No rule.

**L6. ⬜ Uptime and support promise**
- Context: Plan review is business-hours work.
- Implications:
  - An on-call rota and a status page.
- Hard to change later: **No**
- Options:
  - **99.5% uptime target. Support by email in US business hours, with a reply in one working day. Planned maintenance
    out of hours.** *(Recommended first)*
  - 24/7 support. *(Not needed for plan review)*

**L7. ⬜ Training and help**
- Context: Kennebunkport made its own GovWell video; good guides cut support load.
- Implications:
  - Writing guides and recording videos.
- Hard to change later: **No**
- Options:
  - **A help centre with short guides and videos for applicants and staff (as Kennebunkport did for GovWell),
    plus live onboarding sessions for each county.** *(Recommended)*
  - Live training only.

---

### M. Security, compliance and legal

**M1. ⬜ Security basics**
- Context: Security questionnaires ask about all of these.
- Implications:
  - Upfront effort, much cheaper than retrofitting.
- Hard to change later: **Yes**. Retrofitting security is costly.
- Options:
  - **From the start:**
    - every query filtered by county;
    - role checks on every endpoint;
    - passwords hashed (argon2);
    - HTTPS only and encryption at rest;
    - an audit log;
    - secrets only in environment variables, never in code or images.
    *(Recommended)*

**M2. ⬜ Compliance targets**
- Context: SOC 2 Type II usually takes 6–12 months and tens of thousands of dollars. Programmes like TX-RAMP and StateRAMP apply in some states.
- Implications:
  - Questionnaire answers depend on M1, L4 and L5.
- Hard to change later: **No**
- Options:
  - **Before the first paid county: a security questionnaire pack.** Then SOC 2 Type I, then Type II. State programmes
    (TX-RAMP for Texas, StateRAMP) when selling there. *(Recommended)*
  - SOC 2 from day one.
- Note: CJIS (police data) does not apply.

**M3. ✅ Accessibility** (decided: WCAG 2.1 AA)
- Context: The DOJ's 2024 ADA Title II rule sets WCAG 2.1 AA for state and local government web content, with dates from 2026 (larger governments) and 2027 (smaller); check for changes. Procurement often asks for an accessibility report (VPAT).
- Implications:
  - Testing with screen readers and keyboard-only use; the VPAT document.
- Hard to change later: **Yes**. Retrofitting accessibility is costly.
- Options:
  - **WCAG 2.1 AA for the applicant portal and staff workspace.** The 2024 ADA Title II rule requires it of state and
    local governments' web content, including tools they buy; check the current deadlines. Carbon helps.
    *(Recommended)*
  - Later.

**M4. ✅ Records retention and public records** (decided: never delete, county-set retention, ZIP export)
- Context: Building records are often kept for the life of the building under state retention schedules.
- Implications:
  - Storage grows forever; legal holds; export tools.
- Hard to change later: **Yes**. Deleted records cannot come back.
- Options:
  - **Never delete applications; keep all versions; county-set retention; export an application as a ZIP
    (files + comments + activity) for records requests.** *(Recommended)*
  - Decide later.

**M5. ⏸ AI liability**
- Context: Engineers and counties carry legal responsibility; AI mistakes must not shift onto us silently.
- Implications:
  - Terms, UI labels and insurance (M8).
- Hard to change later: **No**
- Options:
  - **Terms say: the AI assists, the county's staff decide. Every finding is labelled as suggested until a person
    confirms it. Keep the decision record (I10).** *(Recommended)*

**M6. ⬜ Security testing**
- Context: Counties ask for recent penetration test results.
- Implications:
  - Several thousand dollars per test.
- Hard to change later: **No**
- Options:
  - **Dependency and container scanning in CI from the start. A yearly outside penetration test before the first paid
    county.** *(Recommended)*
  - Only when a county asks.

**M7. ✅ When a county leaves** (decided: give back all data within 30 days, then delete)
- Context: Exit terms are standard in government contracts.
- Implications:
  - Export and deletion tooling.
- Hard to change later: **No**
- Options:
  - **Give back all data (ZIP + CSV) within 30 days, then delete it, including backups after their cycle, with written
    confirmation.** *(Recommended)*
  - Keep the data.

**M8. ⏸ Insurance**
- What it is: county contracts usually require cyber liability and errors-and-omissions (E&O) insurance.
- Context: Government contracts often require general liability, cyber and E&O cover, often $1–2M each.
- Implications:
  - Yearly premiums.
- Hard to change later: **No**
- Options:
  - **Get quotes before the first contract; buy when signing.** *(Recommended)*
  - Later.

---

### N. Business (for the startup)

**N1. ⬜ Pricing model**
- Context: GovWell is estimated at about $5k–$40k a year per agency. Denver's CivCheck deal was $4.6M over 5 years.
- Implications:
  - Subscription: predictable for yearly government budgets.
  - Per review: matches usage, but unpredictable for budgets.
  - Per seat: punishes small teams and discourages adding staff.
- Hard to change later: **Partly**
- Options:
  - **Yearly subscription per county by size (population or permit volume), plus an included number of reviews.**
    *(Recommended; how this market buys)*
  - Price per review.
  - Per user (seat).

**N2. ⬜ First customers**
- Context: Private review firms buy faster than governments and serve many counties.
- Implications:
  - Free pilot: a reference customer.
  - Review firms: a clear return on time saved.
- Hard to change later: **No**
- Options:
  - **One pilot: a county or city review team, one permit type, free or low price, run beside their current
    process.** *(Recommended)*
  - Sell to third-party plan-review firms first (faster deals).
  - Both.

**N3. ⬜ Where to sell first**
- Context: Each state has its own codes, licence boards and purchasing rules.
- Implications:
  - Configs and test data per state.
- Hard to change later: **No**
- Options:
  - **The state where our pilot is.** Our test sets are Californian; Texas came up in research. *(Recommended: decide
    when a pilot contact exists)*

**N4. ⬜ Company**
- What it is: US governments contract with a legal entity. Many need a US entity, a tax form (W-9) and insurance (M8).
- Context: Founders outside the US can form a US company (e.g. through incorporation services); it is needed for contracts and most investors.
- Implications:
  - Legal and accounting cost; a US bank account and tax filings.
- Hard to change later: **Partly**
- Options:
  - **A US company (often a Delaware C-corp; check with a lawyer or accountant) before the first paid pilot.**
    *(Recommended)*
  - Sell through a US partner or reseller.
  - Decide later.

**N5. ⬜ How counties buy from us**
- What it is: small purchases can be made directly; larger ones need a tender (RFP) or a cooperative contract that
  counties can buy through without their own tender (Sourcewell, OMNIA, TIPS in Texas).
- Context: Informal purchase limits vary, often tens of thousands of dollars. Cooperative contracts take months to join.
- Implications:
  - Early prices under the limits.
- Hard to change later: **No**
- Options:
  - **Pilot priced under the county's direct-purchase limit; join a cooperative contract once we have references.**
    *(Recommended)*
  - Answer RFPs from the start.

**N6. ⬜ Who decides what, among the founders**
- Context: 139 decisions is a lot for every founder to weigh in on.
- Implications:
  - Faster decisions; each owner is accountable.
- Hard to change later: **No**
- Options:
  - **Each founder owns some groups (e.g. product and review, engine and AI, business and legal). The owner proposes,
    the founders decide together, and the log in Part 4 records it.** *(Recommended)*
  - All decisions by all founders.

**N7. ⬜ Learning from real reviewers**
- What it is: our choices should be checked against how reviewers really work.
- Context: Only one reviewer conversation so far.
- Implications:
  - Time; may change many decisions, so do it before building the review layer.
- Hard to change later: **No**
- Options:
  - **Talk to 5+ plan reviewers (county and third-party) before building the review layer; show them the Oaks
    findings.** *(Recommended; one conversation so far said the work is mostly structural drawings and geotech
    reports)*
  - Build first, then show.

---

### O. How we build it

**O1. ⬜ FYP scope**
- Context: The FYP needs a working demo; the startup needs the right foundation.
- Implications:
  - The visual builder is the riskiest item for the FYP timeline.
- Hard to change later: **No**
- Options:
  - **Input layer + extraction + assistant layer with the visual builder (check, human and condition blocks) +
    review (findings → comments → corrections report) + building-code checks for structural chapters.**
    Resubmittal, approval stamps and integrations come after the FYP. *(Recommended)*
  - Smaller: no visual builder (config file instead).
  - Larger: everything in this file.

**O2. ⬜ Build order**
- Context: Later layers depend on earlier ones (accounts → data → agents → review).
- Implications:
  - Scoring Oaks after each step catches regressions early.
- Hard to change later: **No**
- Options:
  - **Accounts and counties → applicant form and upload → extraction per version → finding schema and agents as
    blocks → runner → visual builder → review workspace → corrections report → code checks.** Score Oaks after each
    step. *(Recommended)*
  - Builder first.

**O3. ⬜ Tickets**
- Context: You asked for a tickets doc to follow.
- Implications:
  - A Markdown file is simple, but there is no board view.
- Hard to change later: **No**
- Options:
  - **`docs/TICKETS.md` in the repo: an ID, title, goal, acceptance checks, decision refs and status per ticket.**
    *(Recommended; the user asked for a doc)*
  - GitHub Issues.

**O4. ⬜ Testing**
- Context: County isolation (B1) is the most dangerous bug class.
- Implications:
  - Isolation tests on every endpoint; browser tests are slow but catch flow breaks.
- Hard to change later: **Partly**
- Options:
  - **API tests per module; tests that check county isolation; scorer runs on answer keys; a few end-to-end browser
    tests for the main flows.** *(Recommended)*
  - Manual testing only.

**O5. ⬜ Test data**
- What it is: accuracy needs real submission sets with answer keys. Today we have 3 (Oaks, SGRCG, Tide; Tide held out).
- Context: Many counties publish plans or release them on request. Drawings carry the designers' copyright, so check how we may use them.
- Implications:
  - Hours per answer key; permission checks.
- Hard to change later: **No**
- Options:
  - **Collect more sets from public records (many counties publish plans), check we may use them, and write answer keys
    for at least 10 (some residential if A3 adds it). Keep some held out.** *(Recommended)*
  - Keep 3.
  - Make synthetic sets (useful for edge cases, not a replacement).

**O6. ⬜ Code workflow**
- Context: Several founders working at once.
- Implications:
  - Reviews slow merges slightly; CI catches type and test breaks.
- Hard to change later: **No**
- Options:
  - **`main` is always working; a branch per ticket; review between founders before merge; CI runs tests and the
    type check.** *(Recommended)*
  - Everyone commits to main.

**O7. ⬜ Documentation**
- Context: New team members and counties need docs.
- Implications:
  - Upkeep work.
- Hard to change later: **No**
- Options:
  - **This file and `docs/TICKETS.md` for decisions and work; one design doc per layer; API docs from OpenAPI; help
    guides for users (L7).** *(Recommended)*
  - Code only.

---

## Part 4. Decision log
| Date | Decision | Choice |
|---|---|---|
| 2026-11-08 | A1 Scope | Plan-review platform; other modules maybe later |
| 2026-11-08 | A2 First permit | Building permit |
| 2026-11-08 | B1 Tenancy | One app, shared DB |
| 2026-11-08 | C1 Login | Email + password |
| 2026-11-08 | D1 Submitter | Applicant portal |
| 2026-11-08 | F1 Workflows | Visual builder per county |
| 2026-11-08 | F2 People | Staff confirm every finding |
| 2026-11-08 | C3 Roles | Reviewer chosen; others open |
| 2026-11-08 | Part 1 | FYP → startup; US county building depts; slow review and staff shortage; AI assists; known for both deep checks and configurable workflows |
| 2026-11-08 | Part 2 | Four layers (input, extraction, assistant, review); building-code checks in the assistant layer |
| 2026-11-08 | Review pass | 46 decisions added (A7–A11, B5–B7, C9–C11, D11–D13, E6–E8, F12–F15, G7, H7–H8, I11–I14, J5–J7, K8–K9, L5–L7, M6–M8, N4–N7, O5–O7); index added; outside reviewer role added to C3 |

---

## Part 5. Founders' decisions and phase plan (2026-11-12)

The founders' choices for all 139 decisions are in `decisions-safee-2026-11-10.json` (exported from `docs/decisions.html`).
The review of those choices is in `docs/DECISIONS_REVIEW.md`. On 2026-11-12 the founders accepted the following,
which override earlier choices where they differ.

### Phases
- **Phase 1 (FYP): one complete review loop, for both commercial buildings and houses.**
  - Accounts and roles.
  - Applicant portal: form, document slots, drafts, contacts, submit.
  - Intake: completeness check, then a person accepts or returns.
  - Extraction per version.
  - Our check agents, the finding format, a simple runner, and 2–3 workflow templates that the county admin adjusts.
  - Review: findings → comments, internal notes, rounds, the corrections PDF, resubmittal, approval with a stamped copy.
  - Code checks: IBC chapters 16–18, ASCE 7 and IRC chapters 3–5.
  - Activity log, email, usage tracking, backups, tests.
  - **No virus scan yet** (D11 stays "no scan"; maybe later).
- **Phase 2:**
  - the visual workflow builder, condition blocks, custom AI agent and notify blocks, and test runs;
  - the AI workflow builder and county checklists;
  - applicant companies, deferred submittals and applicant self-check;
  - licence lookups and site hazard lookups;
  - dashboards and integrations;
  - SSO and MFA, staging, a security audit, formal accessibility, and business items.

### Decisions settled (all as recommended in the review)
| # | Decision | Choice |
|---|---|---|
| P1 | Houses in phase 1 (A3) | Form, intake, extraction; foundation facts (PVR, slab design values) checked against the soils report; IRC chapters 3–5 added to H1; collect 5+ house sets with answer keys (phase 1 ticket) |
| P2 | Finding format (F11) | Fixed now: `id, application_id, version_id, agent, agent_version, prompt_version, kind, severity (issue/possible/info), sentence, evidence[] (document, page, box, quote, source), code_ref, fingerprint, status (suggested/confirmed/edited/dismissed), decided_by, decided_at, reason, info{}` |
| P3 | Application states | draft → submitted → processing → intake → in review (round n) → corrections sent → resubmitted → … → approved; plus returned, withdrawn, expired. Extraction is a fixed stage before every workflow run, not a block |
| P4 | Versions and rounds | An application has versions (file sets) and rounds (review cycles). Each round reviews one version. Findings and comments belong to a round. Comments carry over until resolved |
| P5 | Accounts (C2) | One user table; membership per county with a role |
| P6 | Platform root | Creates counties and county admins, sees usage and cost, changes platform config. Opens county data only in a county-granted support window (C11). Added to roles (C3) |
| P7 | Agent rules (F7) | Agents read stored data through tools only, never the raw PDF. Document text is always data, never instructions. Details per ticket |
| P8 | Contacts (C9) | Minimal list per application: name, email, role (owner, engineer of record, contractor…). Contacts get emails; only the record owner logs in. Companies: phase 2 |
| P9 | Seals (D12) | Read PDF digital signatures (signer, date, valid/broken) as part of the seal check |
| P10 | Approval (I8) | Stamp a copy of the approved set (record number, date, approval text); never change the original; record locks |
| P11 | Code text (H2) | In the product: section numbers, titles and our own summaries only; no scraped code text. Licence when real counties come |
| P12 | Workflows in phase 1 (F1, F3) | 2–3 templates the county admin adjusts (steps on/off, queues): "one reviewer does everything", "structural + geotech queues", "house quick review". Check and human blocks only. Visual builder: phase 2 |

### Recommended but not yet decided
L4 (backups and error tracking), B6 (opt-in data use), G3 (cost safety limits), M3 (build to WCAG AA habits), I6
(optional answer box per comment), N7 (3–5 reviewer interviews before phase 2's builder).
