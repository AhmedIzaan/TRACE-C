# From MVP to a county platform: competitor analysis and plan

> Status: background research. Decisions that came out of it are in `DECISIONS.md`; the current design is in `ARCHITECTURE.md`.

Written 2026-11-08. Sources at the end. Vendor numbers are vendor claims, not verified.

## 1. GovWell, in detail

### 1.1 The company
- **What it sells:** "AI government operating system" for cities and counties. Modules: permitting, plan review,
  inspections, planning and zoning, licensing, code enforcement, payments.
- **Size:** says 130–150+ agencies in 34 states. $25M Series A (Insight Partners, May 2026), about $34.5M raised in all.
- **Price:** not published. Third-party estimates: from about $5k a year; average contract about $30–40k a year,
  priced by jurisdiction size and modules.
- **Selling point:** one modern system replacing old ones (Accela, Tyler, spreadsheets, email), set up per town.

### 1.2 Applicant side (from the Kennebunkport video)
| Part | How it works |
|---|---|
| Entry | Town website "Online Services" tiles (Building Permits, Planning & Zoning, Complaint, Public Dashboards) or `app.govwell.com/<town>` |
| Choose a form | Catalogue of permit types (16 in Kennebunkport: building & growth, demolition, flood hazard, septic, sign, tree removal…). Each opens a pop-up "items that may be required" before starting |
| Login | Asked only after "Start". No passwords: email magic link, or Google / Microsoft. Sign-up = email, first and last name, optional phone |
| Companies | A user can submit for a company; companies are shared records |
| Form | Step 1 "Complete form", one long page: submitting as, property (address search or map/block/lot, zone, historic district, year built), owner, "is the owner the applicant?" (if not, letter of authority), agent/contractor, permit details (type, cost, statement of work, use), sewage & water, certification with drawn signature, document upload |
| Documents | One drag-and-drop box per requirement, with "?" help; most are conditional ("required if ownership changed in 6 months", "if in shoreland zone"). PDF/JPG/PNG. Building permit: site plan (required), construction plans, deed, letter of authorization, photos, radon plan, septic/sewer, DEP permit, asbestos/lead plan, zoning board approval, curb cut, utility form, chimney disclosure |
| Submit | Step 2 "Review & submit"; "Save as draft" anywhere |
| Record | Number `BLDG-26-0105` (type-year-count), address as subtitle. Tabs: Details, Files, Inspections, Property, Activity (every action and email), Contacts, Fees |
| Whose turn | Right-hand panel: "Waiting for staff to review application", "My task: pay fee", "Waiting for staff to add application to meeting" |
| Fees | Invoices; card (% fee), bank ($1), or in person; PDF receipt with itemised fees |
| Menu | My Projects, Tasks, Places, Inspections, Payments, AI Assistant |

### 1.3 Staff side
- **Menu:** Insights; Building (Permits, Plan Reviews, Inspections, Documents); Code Enforcement (Cases,
  Inspections, Documents); Planning & Zoning (Applications, Plan Reviews, Documents); Locations (Addresses,
  Parcels); Tasks; Meetings; Payments; Inspection Calendar; Reporting.
- **Staff-only forms:** some record types are hidden from citizens.
- **Plan review workflow** (help centre):
  - a lead assigns reviewers, and can add more later;
  - review runs in parallel across building, planning and zoning;
  - each reviewer passes or fails; applicants see comments only when all reviewers are done;
  - one corrections report goes to the applicant;
  - offline reviews can be uploaded, and comments keep the reviewer's name.
- **Resubmittal:** the applicant uploads new files, then "Create version #". Versions are compared side by side.
  A "revision" can be requested by either side after a review is complete.
- **Markup:** redlines linked to code sections, to-scale measuring, approval/rejection/revision stamps,
  audit history.
- **GIS:** records tied to parcels (Esri partner).

### 1.4 AI: "AutoCheck"
- Runs at submission and during review. Checks:
  - completeness (missing fields, documents, unsigned certification);
  - zoning (setbacks, trees in setbacks);
  - simple building-code dimensions (height, stair tread, slab thickness);
  - consistency (stated area vs plans).
- Each flag is a **suggested comment** with code section, text and page. Staff add, edit or discard; "staff
  confirms every decision"; audit trail.
- Configured per town from its ordinances, codes, forms and past decisions.
- Claims "90% faster", review under 30 minutes. No accuracy figures.
- **Does not claim structural engineering review** or checks across documents (drawings vs geotech report).

### 1.5 What GovWell does well
1. **Low friction:** no passwords; start without an account; drafts; requirements shown before starting.
2. **Configuration over code:** permit types, fields and document slots per town, with conditional rules.
3. **One record per application:** files, people, property, fees, activity, and status in one place.
4. **"Whose turn" is always visible.**
5. **The review loop:** assign → parallel review → one corrections report → versioned resubmittal.
6. **AI as suggested comments** that staff accept, never automatic decisions.

### 1.6 Where GovWell is thin
1. **Shallow engineering checks:** dimensions and zoning, not structural design values, seals, or report vs drawing.
2. **No evidence model:** a flag gives a page, not the exact text and box on the sheet and in the report.
3. **No cross-document reasoning:** e.g. drawings designed to the 2016 CBC while the latest geotech report
   moved to the 2019 CBC (Oaks) — this is the costly kind of miss.
4. **Generic small-town forms;** large counties with engineering review need discipline queues and deeper checks.

### 1.7 Other competitors (short)
| Product | What it is | Note |
|---|---|---|
| CivCheck (bought by Clariti, Oct 2025) | AI pre-check across zoning, building, fire, accessibility, plumbing, structural | Denver: 5 years, $4.6M; sold as an add-on to Accela/Tyler/OpenGov |
| Archistar AI PreCheck | AI plan pre-check, mostly zoning and planning | LA County (post-fire rebuild, zoning), Austin (residential); chosen by ICC |
| Accela, Tyler (EnerGov), OpenGov | Big permitting systems | AI plan review is a roadmap item (Accela bought ePermitHub, 2025) |
| e-PlanSoft, Bluebeam | E-plan review and markup | No automatic checking |

## 2. Where we stand

| Area | Us (design-v2) | GovWell |
|---|---|---|
| Structural drawings vs geotech reports | ✅ facts from both, compared (Oaks 76/76 facts) | ❌ |
| Evidence | ✅ exact text and box on the page, source pdf/ocr/image | page number |
| References and details across sheets | ✅ statuses, grouped findings | ❌ |
| Seals, citations of reports | ✅ | ◐ completeness only |
| Accounts, roles, jurisdictions | ❌ | ✅ |
| Permit types and document requirements | ◐ fixed slots + intake checks | ✅ configurable |
| Application form and drafts | ◐ project form | ✅ |
| Review workflow, comments, corrections report | ❌ (ticks in the browser) | ✅ |
| Versions and resubmittals | ❌ | ✅ |
| Notifications, activity log, reporting | ❌ | ✅ |
| Fees, inspections, licensing, code enforcement | ❌ | ✅ |

**Our edge** is deep, evidence-backed checking across documents for structural and geotech review. **Our gap** is
everything around it.

## 3. Strategy

Two ways to become "complete":
- **A. Full permitting system** (compete with GovWell head-on): fees, inspections, licensing, GIS, code
  enforcement. Years of work; counties already own such systems.
- **B. Plan-review platform for engineering review** (recommended): everything from submission to approved
  set for building permits that need structural and geotech review, and an API so counties that already use
  Accela, Tyler, OpenGov or GovWell can send us submissions and get findings back.

**Recommendation: B.** Own the review loop end to end, skip fees, inspections and licensing, integrate with the
county's system of record. This matches what reviewers do every day (the reviewer we spoke to works mostly
with structural drawings and geotech reports) and keeps our edge at the centre.

## 4. The target product

### 4.1 Users and roles
| Role | Does |
|---|---|
| Applicant (engineer, architect, contractor, owner) | submits, answers comments, resubmits |
| Intake clerk | checks completeness, accepts the submission into review |
| Reviewer (structural, geotech, building, fire…) | reviews own discipline, turns findings into comments, pass/fail |
| Review lead / supervisor | assigns, sees all disciplines, issues corrections report or approval |
| Jurisdiction admin | permit types, requirements, check settings, users, templates |
| Platform admin (us) | tenants, model and cost limits |

### 4.2 Main objects
- **Jurisdiction** (tenant): name, codes adopted (e.g. 2022 CBC), settings, branding.
- **User**, **Company**, **Membership** (user × jurisdiction × role).
- **Permit type**: fields, document requirements, which checks run, which disciplines review.
- **Document requirement**: name, help, required / conditional (rule on form answers), file types.
- **Application (record)**: number `BLD-26-0001`, property, people, answers, status, assigned reviewers.
- **Submission version**: files for one round (v1, v2…); our current pipeline runs per version.
- **Finding** (ours, from checks) → **Comment** (reviewer's, sent to applicant): text, code section, discipline,
  evidence boxes, status (open / resolved / withdrawn).
- **Review**: discipline × version × reviewer, outcome pass / fail.
- **Corrections report**: PDF of open comments; **Response**: applicant's answer per comment.
- **Activity** (audit log) and **Notification** (email).

### 4.3 Status flow
`draft → submitted → intake check → in review → corrections required → (resubmitted → in review)… → approved → issued`,
plus `withdrawn` and `expired`. "Whose turn" comes from the status.

### 4.4 Screens
**Applicant**
1. Jurisdiction landing page: permit types, what each needs.
2. Start → magic-link login → wizard: property, people, project details, documents (per requirement),
   certification and signature, review and submit; drafts.
3. My applications: status and whose turn.
4. Application page: Details, Files (by version), Comments (answer each), Activity, Contacts.
5. Resubmit: upload changed sheets/reports, answer each comment, create version.

**County staff**
1. Queue: by status, discipline, due date, assigned to me.
2. Intake: completeness result (required documents, seals present, sheet index vs sheets, cited reports present)
   → accept or return.
3. Review workspace (what we have now, extended):
   - findings → "Add as comment" / edit / dismiss, the AutoCheck pattern but with evidence;
   - viewer with boxes and markup;
   - code library to cite;
   - pass / fail per discipline.
4. Version compare: which sheets changed (we know sheet numbers), which comments were answered, findings re-run
   on changed sheets only.
5. Corrections report and approval: generate PDF; stamp approved sheets; issue.
6. Reports: review times, cycles per application, most common findings.
7. Admin: permit types, requirements, checks, users, templates.

## 5. Plan, in phases

Sizes: S ≈ 1 week, M ≈ 2–3 weeks, L ≈ 4–6 weeks for one developer.

| Phase | What | Size | Done when |
|---|---|---|---|
| 0. Harden the engine | finish checks on SGRCG (needs ~89 Gemini calls, OK first); score Tide once as the held-out test; fallback for unknown statuses; tests on scorers | M | Oaks and SGRCG scored; Tide scored once and the numbers recorded |
| 1. Accounts and tenants | jurisdiction table; users, memberships, roles; email magic-link login (later Google/Microsoft); every API call checks role and tenant | M | applicant and reviewer see only their own data |
| 2. Permit types and the applicant wizard | permit types and requirements in YAML per jurisdiction (no hardcoding), conditional requirements; wizard with drafts; record numbers; property lookup by address | L | a new jurisdiction is added by config only |
| 3. Intake check | completeness per permit type, using what we already extract: required slots filled, sheets sealed, index vs sheets, cited reports present, report addenda present | S | intake result shown before review starts |
| 4. Review loop | queue and assignment by discipline; findings → comments with evidence and code citation; pass/fail per discipline; corrections report PDF; email notifications; activity log | L | full round on Oaks: findings → comments → PDF |
| 5. Resubmittal | versions; applicant answers each comment; sheet-level change detection; rerun only changed sheets and reports (cost); comments carried over | L | two-round test on a real or simulated resubmittal |
| 6. Approval | approve per discipline; stamp approved sheets (PDF); issue; record locked | M | stamped PDF matches the approved version |
| 7. County-ready | accessibility (WCAG 2.1 AA); security (SSO, audit, backups, encryption, retention); hosting plan; reporting; admin UI for config; API and webhooks for Accela / Tyler / OpenGov / GovWell | L | security checklist and an API a county can call |

**For the FYP**, phases 0–4 are the realistic scope; 5–7 are the roadmap.

**Not planned:** fees and payments, inspections, licensing, code enforcement, meetings, GIS editing.

## 6. Checks roadmap (our edge)
1. **Now:** drawings vs reports values, references, seals, report citations, sheet index.
2. **Intake completeness** per permit type (phase 3).
3. **Code checks with citations:**
   - seismic values against the site's mapped values for the adopted code edition;
   - code edition on the drawings vs the jurisdiction's adopted code;
   - required special inspections listed.
4. **Residential foundations (Texas and similar):** PVR, edge/center lift (ym), edge moisture distance (em),
   plasticity index, bearing, beam and pier sizes — topics in `fact_topics.yaml`, compare as now.
5. **Comment drafting:** each finding becomes a draft comment in the county's tone, with code section and
   evidence; staff confirm.
6. **Resubmittal checks:** did the new version fix each comment (same check, new version).
7. **Cost control:** Gemini calls estimated and shown before each run; reuse cache; rerun changed pages only.

## 7. Changes to today's code
| Today | Becomes |
|---|---|
| `Project` | `Application` with jurisdiction, permit type, status, number |
| file slots in `intake.SLOTS` | requirements from the permit type config |
| one extraction per project | extraction per submission version |
| ticks in localStorage | `Comment` and `Review` tables |
| Findings page | reviewer queue + review workspace |
| no auth | session with user, tenant, role on every request |
| `docs/SYSTEM_DESIGN_V2.md` | stays the engine design; this file is the product plan |

## 8. How we measure it
- **Engine:** per finding type, precision (findings that are real) and recall (real issues found) on answer keys;
  precision first, because false findings waste reviewer time.
- **Product:** time from submission to first comments; review cycles per application; share of findings turned
  into comments; share of comments the applicant had to ask about.
- **Pilot:** one review team, one permit type, real submissions side by side with their current process.

## 9. Risks
| Risk | Mitigation |
|---|---|
| Wrong findings erode trust | precision first; evidence on every finding; staff confirm every comment |
| Counties already own a permitting system | API / webhook integration; sell as the engineering-review layer |
| Long government sales and security reviews | start with one pilot; accessibility and security checklist early (phase 7 items) |
| Model cost per submission | cache, rerun changed pages only, show call count before runs |
| Codes and local amendments differ | codes and checks as configuration per jurisdiction |
| Big competitors adding AI | depth on structural/geotech and evidence, which they do not show |

## 10. Next steps (proposed)
1. Approve the direction (strategy B, phases 0–4 for the FYP).
2. Phase 1 design: tables (`jurisdictions`, `users`, `memberships`, `applications`, `submission_versions`,
   `comments`, `reviews`, `activity`) and the auth approach (magic link).
3. Permit type config format, with one example jurisdiction and one example type (commercial building with
   structural and geotech review).
4. Then build phase 1 → 2 → 3 → 4, scoring Oaks after each.

## Sources
- [GovWell Building Permit Tutorial (Kennebunkport Television, YouTube)](https://www.youtube.com/watch?v=aqmSE65_iE0)
- [GovWell AutoCheck](https://www.govwell.com/autocheck)
- [GovWell plan review](https://govwell.com/plan-review)
- [GovWell permitting](https://govwell.com/solution/permitting)
- [GovWell planning and zoning](https://govwell.com/solution/planning-and-zoning)
- [GovWell help: how to plan review](https://help.govwell.com/en/articles/10860692-how-to-plan-review)
- [GovWell help: respond to comments and update your plan set](https://help.govwell.com/en/articles/11004020-how-to-respond-to-comments-and-update-your-plan-set)
- [GovWell help: plan set revisions](https://help.govwell.com/en/articles/12385664-plan-set-revisions)
- [GovWell help: requesting a plan revision](https://help.govwell.com/en/articles/12430030-requesting-a-plan-revision)
- [GovWell $25M Series A (Pulse 2.0)](https://pulse2.com/govwell-25-million-series-a-raised-for-ai-government-operating-system/amp/)
- [Willkie: Insight Partners Series A in GovWell](https://www.willkie.com/news/2026/05/willkie-advises-insight-partners-on-series-a-investment-in-govwell)
- [GovWell seed round announcement](https://govwell.com/resources/announcing-govwells-4-5m-seed-round-to-modernize-government-services)
- [TechCrunch on GovWell (2024)](https://techcrunch.com/2024/07/29/govwell-is-bringing-automation-and-efficiency-to-local-governments)
- [Civic IQ: GovWell customer and contract value analysis](https://civiciq.com/govwell-series-a-customer-acv-analysis)
- [Dealroom: GovWell](https://dealroom.co/companies/govwell-technologies/)
- [GovWell on Esri partners](https://www.esri.com/partners/govwell-a2TUU000000ktO52AI/building-permits-ins-a2dUU000006xysnYAA)
- [Clariti acquires CivCheck (Business Wire)](https://secure.businesswire.com/news/home/20251008364671/en/Clariti-Acquires-CivCheck-to-Accelerate-Permit-Approvals-with-AI)
- [Denver selects CivCheck](https://milehighcre.com/?p=59915)
- [Archistar](https://archistar.ai/)
- [Florida League of Cities: buyers guide, AI tools for building permitting](https://www.flcities.com/wp-content/uploads/2026/08/Buyers-Guide-AI-Tools-for-Building-Permitting.pdf)
- [Accela acquires ePermitHub](https://www.privsource.com/acquisitions/deal/D8SRp0)
