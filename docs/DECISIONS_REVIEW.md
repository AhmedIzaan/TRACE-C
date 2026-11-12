# Review of the founders' decisions (export 2026-11-10)

> Status: done. Its outcomes were accepted on 2026-11-12 and are recorded in `DECISIONS.md` Part 5.

Source: `decisions-safee-2026-11-10.json`. Totals:

| Status | Count |
|---|---|
| Decided | 113 |
| Open | 11 |
| Later | 13 |
| Discuss | 2 |

32 decided choices differ from the recommendation. Most of those are fine. This review covers only what conflicts, what is
risky, and what must be settled before tickets.

Severity:
- 🔴 **must fix before building**: it breaks other decisions, or the risk is legal or data loss;
- 🟠 **decide now**: tickets depend on it;
- 🟡 **worth revisiting**: not blocking.

---

## 1. Contradictions between decisions

### 1.1 🔴 F3 "all five block kinds now" vs O1 "builder with check, human and condition blocks"
- **The conflict:** O1, the FYP scope, lists three block kinds. F3 chose all five (plus custom AI agent and notify).
- **Why it matters:** the custom agent block is the riskiest one. It is open-ended LLM work on county data, with
  prompt-injection exposure (text inside drawings) and unbounded cost (G3 = no limits). F7 (what agents may do) and
  F11 (finding format) are both still open, so the custom block has no contract to follow yet.
- **Recommend:** keep O1's three for phase 1. Build custom agent and notify in phase 2, once F7, F11 and cost caps
  exist. If you keep five, then F7 and F11 must be decided now (see 2.1).

### 1.2 🔴 A3 "residential and commercial from the start" vs H1, O5 and our test data
- **The conflict:**
  - H1 chose only IBC structural chapters plus ASCE 7. Houses are reviewed under the **IRC** (chapters 3–5: design
    criteria, foundations, floors), not the IBC.
  - We have 0 residential sets and 0 residential answer keys (O5 is still open).
  - The fact topics for houses (PVR, slab design values, edge/center lift, pier sizes) don't exist yet.
- **The result:** residential would ship with no code checks and no way to measure accuracy, which goes against G5
  (answer keys before release).
- **Recommend one of:**
  - (a) commercial first for checks, residential only as a form and intake path in phase 1;
  - (b) keep "both", but add IRC chapters 3–5 to H1, and make "10+ residential sets with answer keys" a phase 1 ticket.

### 1.3 🔴 L4 "logs only" (no backups) vs M4 "never delete applications" and M7 "delete including backups"
- **The conflict:** with no backups, one disk failure or bad migration loses county records permanently. That breaks M4
  (retention) and the activity log (J3). M7 also refers to backups that wouldn't exist.
- **Recommend:**
  - nightly Postgres dumps plus a storage snapshot, with one tested restore, from the day real data exists;
  - error tracking (Sentry has a free tier);
  - both cost close to nothing.

### 1.4 🔴 D11 "no virus scan" vs D1 (public uploads) and M1 "security from the start"
- **The conflict:** anyone on the internet can upload a file, and reviewers then open it. M1 commits to security from
  the start.
- **Malformed PDFs** are also a real threat to our own parser (PyMuPDF), not only to reviewers' PCs.
- **Recommend:**
  - ClamAV as one container;
  - reject encrypted or broken PDFs;
  - page and size limits.
  - This is about a day of work. M6 "only when a county asks" is acceptable later. D11 is not.

### 1.5 🔴 C5 + C9 "applications belong to one user; only the submitting user" vs A9, D10, I4/J2 and real practice
- **The conflict:**
  - **A9:** staff create applications *for* an applicant. Who owns that record if that person has no account?
  - **D10:** the certification is made by the applicant, but owners often must authorise (letter of authority).
  - **I4/J2:** corrections go to "the applicant". In structural review, the **engineer of record** must answer
    structural comments, and that is often not the person who submitted.
  - **Staff turnover:** when the submitter leaves their firm, the application is stranded.
- **Recommend a minimal contacts list:** name, email and role (owner, engineer of record, contractor) on each
  application.
  - Contacts get emails.
  - Only the owner of the record logs in.
  - Companies can stay "later".
  - It's a small table now, and painful to add after records exist.

### 1.6 🟠 C11 "no access by default" vs B4 + G3 "platform root creates accounts and sees usage"
- **The conflict:** a new role, the **platform root (super-admin)**, appears in B4 and G3 but isn't defined in C3/C4.
  It must be able to do some things, but C11 says our team can't see county data.
- **Recommend:** define the platform root formally.
  - **It can:** create counties and county admins, view usage and cost, and change platform config.
  - **It cannot:** open applications, files or comments without a county-granted support window (C11).
  - Add it to C3. This also fixes 1.7.

### 1.7 🟠 C2 "later" vs A11, B1, B5 and D1
- **Why it can't wait:** C2 is one of the 18 hard-to-change decisions, and other choices already depend on it:
  - outside reviewers who serve several counties (A11);
  - applicants submitting in several counties;
  - a platform root.
- All of that only works with **one user table plus a membership per county with a role**.
- **Recommend:** mark C2 decided as "one user table" now. Otherwise the first ticket (accounts) can't be written.

### 1.8 🟠 D12 "ignore digital signatures" vs the seal check
- **The problem:**
  - Many California and Texas engineers now seal **digitally**: a certificate signature in the PDF, often with only a
    typed or image seal, sometimes none.
  - Our seal agent reads stamp images, so it will report "No seal found" or flag wrongly on valid digital seals.
  - Those false findings cost reviewer trust (H8, precision first).
- **Recommend:** read signature info only (signer, date, valid or broken). That's a few lines with pyHanko or PyMuPDF.
  It also needs no stamping, which matches I8.

### 1.9 🟠 I8 "approved status, no stamped set" vs building practice
- **The problem:** under the IBC (§107.3.1), the building official stamps the approved construction documents. One set
  is kept on site for inspectors. Counties will ask for an approved, stamped PDF set.
- **Recommend:** stamp a copy (record number, date, "Approved" or "Reviewed for code compliance"), never the original
  (keeps D12 signatures valid), and lock the record. The work is small: one PDF overlay job.

### 1.10 🟡 I6 "new upload only" vs I7 "check whether each open comment's issue is gone" and A6
- **The problem:** without a per-comment answer, I7 can only re-run agents. Comments made by hand (no agent behind
  them) can't be matched to a fix. US practice is a response letter, one answer per comment.
- **Recommend:** keep the upload, and add an optional answer box per comment. Once comments exist, that's cheap. I6 is
  still marked "discuss", so settle it at the same time as I7.

### 1.11 🟡 B6 "opt-out data use" vs E6, G4 and procurement
- **The problem:**
  - E6 says corrections become test data "with permission (B6)".
  - G4 (privacy with the AI provider) is postponed.
  - Government buyers often reject "we use your data unless you say no" in security reviews.
  - Combined with H2 scraping (below), it makes the legal story weak.
- **Recommend:** opt-in in the contract template, which is free to choose now. If you keep opt-out, at least decide G4
  (paid API tier, no training) before any real county data.

### 1.12 🟡 G3 "no limits, usage shown only" vs F3 custom agents, F12 test runs, and E8
- **The problem:**
  - A county admin can write a custom agent that runs on every 100-sheet submission, and press "test run" repeatedly.
  - Nothing stops a runaway cost: one admin mistake or a loop could cost hundreds of dollars overnight.
- **Recommend:** keep the usage tabs, and add two safety limits:
  - a maximum number of calls per run, so a stuck agent stops;
  - a monthly cap per county that pauses AI steps and alerts the platform root.

### 1.13 🟡 N7 "build first, then show" vs F1, F4 and B3
- **The problem:** the whole visual builder rests on one belief: counties differ enough in structure that they need to
  draw their own workflows. That belief comes from one conversation. The builder is also the biggest single item in
  phase 1 and the riskiest for the FYP timeline (noted in O1).
- **Recommend:** at least 3–5 short reviewer interviews before building the **builder**. Everything before the builder
  in O2's order can go ahead now. If interviews show most counties fit 2–3 templates, ship templates (F10) first and
  the builder later.

### 1.14 🟡 D6 "free text address" vs H4, H7 and future H5
- **Fine for now,** since H5 trusts the geotech report.
- **But** free text makes it impossible to:
  - check that the site is inside this authority's area (B5);
  - add a hazard lookup later without asking applicants again.
- **Recommend:** keep free text, and also store latitude and longitude from the free US Census geocoder when it
  matches. It's invisible to the user and keeps H5 possible.

---

## 2. Things deferred that tickets need now

### 2.1 🔴 F11 Finding format, marked "later, decide in the agent tickets"
F11 is marked hard to change. Nearly every layer reads findings:
- F14 merges findings by evidence;
- I1 turns findings into comments;
- I5 builds the PDF report;
- I10 records decisions on findings;
- J5 builds metrics;
- G5 scores accuracy;
- H8 adds a "possible" level.

If each agent ticket defines its own format, those parts get rebuilt per agent. O2's own order puts "finding schema"
before agents.

**Recommend a minimal schema now:**

| Field | Meaning |
|---|---|
| `id` | unique id |
| `application_id`, `version_id` | which application and submission version |
| `agent`, `agent_version`, `prompt_version` | what produced it |
| `kind` | the finding type |
| `severity` | issue, possible or info |
| `sentence` | the plain-language finding |
| `evidence[]` | each item: document, page, box, quote, source |
| `code_ref` | optional code section |
| `fingerprint` | stable id across re-runs, used for carry-over and merging |
| `status` | suggested, confirmed, edited or dismissed |
| `decided_by`, `decided_at`, `reason` | who decided, when and why |

Extra fields per agent go in an `info` JSON. Today's compare, reference and seal findings already fit this.

### 2.2 🟠 F7 What agents may do
F7 is open, but F3 (custom agents now) and F13 (counties write agents) depend on it. Decide two rules now; leave the
details for the tickets:
1. Agents read stored data through tools only, never the raw PDF.
2. Text from documents is always data, never instructions.

### 2.3 🟠 The application lifecycle (not in the decision list; missing)
Tickets need one agreed set of states, and nobody has decided it. **Proposed:**

```
draft → submitted → processing (extraction) → intake review → in review (round n)
      → corrections sent → resubmitted (→ processing …) → approved → (issued/closed)
plus: returned at intake, withdrawn, expired
```

It also needs a rule for how the workflow runner (F6) and extraction (E3) connect:
- **Recommend:** extraction is a fixed stage before every workflow run, not a block. A workflow starts only when
  extraction for that version is finished. This matches Part 2: extraction is shared, workflows are per county.

### 2.4 🟠 Submission versions and rounds (data model)
E3, F8, F9, I4 and I7 all assume "versions" and "rounds" but nothing defines them. **Proposed:**
- an application has **versions** (file sets) and **rounds** (a review cycle);
- each round reviews one version;
- findings and comments belong to a round;
- comments carry over to the next round until resolved.

### 2.5 🟠 The "AI workflow builder" (new idea in F15)
F15 mentions an "AI workflow builder on top of our workflow builder" for the next phase. It isn't defined anywhere.
Add it as its own decision so phase 2 tickets aren't guesses. Presumably the AI drafts a workflow from a county's
checklist or description.

### 2.6 🟠 H2 "Scrape the full code text now, licence later": legal risk
- **Why it's risky:**
  - ICC model codes are copyrighted, and ICC actively enforces it. It sued UpCodes and took action against others.
  - ICC's sites' terms of use forbid scraping.
  - A startup selling to governments with scraped ICC text in its product is a reputational and legal risk that buyers
    and investors will ask about.
  - It also contradicts M5's careful legal posture.
- **Recommend:**
  - For the FYP and research only: use section numbers and titles, plus the code text you can read under your own
    access, kept out of the product database.
  - In the product: our own summaries plus section references (the original recommendation) until a licence exists.
  - The code agent still works: it gets section numbers, our summaries and the relevant facts. Reviewers have the full
    code.

---

## 3. Decisions that will hurt later (hard to change)

| ID | Choice | Concern | Suggestion |
|---|---|---|---|
| M3 | Accessibility "later" (open) | Hard to retrofit. Required for public portals (ADA Title II rule). Procurement asks for an accessibility report. | Build to WCAG 2.1 AA habits now (labels, focus, contrast, keyboard); Carbon covers most. Formal audit later. |
| L5 | Data location "no rule" | A county questionnaire will ask. Moving data later is a migration. | Change to "later" rather than "decided: no rule". Choose a US region when deploying. |
| L3 | Dev + prod only | Migrations and model changes (G7) get tested on real county data. | Staging can be a second compose stack on the same server. |
| D8 | Numbering decided, but B3 lets counties set the format | Format changes after numbers are issued would confuse records. | The format is locked once the first record is issued. |
| J3/I10 | Decided ✅ | Good: both must exist from the first ticket, not added later. | Put them in the first data model ticket. |

---

## 4. Other risks in the design

1. **Multi-tenancy safety (B1).** Every table needs `jurisdiction_id`, Postgres row-level security as a second guard,
   and isolation tests (O4). Outside reviewers (A11) and the platform root add access paths, so test those first.
2. **Workflow runner on RQ (F6).** Human steps wait days. Keep workflow state in Postgres, not in RQ jobs; RQ only runs
   short steps. Store the workflow graph in our own JSON format (React Flow is only the editor), so F6 can later move to
   Temporal without migrating stored workflows.
3. **The extraction contract (E4).** Agents depend on the stored data. Version the contract and record which version
   produced each finding (fits 2.1).
4. **E8 "1 hour per 100 sheets".** Today's extraction is sequential per project. Check Gemini rate limits and set
   worker counts before promising it. Measure Oaks (44 sheets) first.
5. **Costs (G3).** Usage tabs need per-call accounting from the first agent ticket: model, tokens, county, run.
   Retrofitting it later loses history.
6. **The FYP scope is large.** Phase 1 holds:
   - accounts;
   - applicant form;
   - both permit kinds;
   - extraction;
   - five block kinds;
   - the visual builder and runner;
   - the review workspace;
   - the PDF report;
   - code checks;
   - J5 dashboards.

   **Recommend** marking a **must-have demo path:** submit → extract → template workflow → review → corrections PDF.
   Everything else is stretch.

---

## 5. Decided items that are fine as chosen (no action)
- **Differing from the recommendation, but fine:**
  - A3: fine if 1.2 is fixed;
  - B3: more config;
  - B4: platform root creates counties;
  - E2/E3: keep;
  - I12–I14: fine;
  - G1/G2/G5–G7: good;
  - K1–K8: good;
  - O3/O4: fine.
- **Later and fine to defer:** C10 (licence check), A5 (self-check), A10 (deferred submittals), K5 (integrations),
  L6 (support; 24/7 is unrealistic for a small team, so revisit), M2, M8, N1–N6 (business, before the first pilot).
- **Business, but cheap:** N4 (US company) is needed before any paid contract; start early, because it takes weeks.

---

## 6. Recommended actions, in order
1. **Decide now:**
   - C2 (one user table);
   - F11 (minimal schema, 2.1);
   - F7 (two rules);
   - the application lifecycle (2.3);
   - versions and rounds (2.4);
   - the platform root role (1.6).
2. **Change:**
   - L4: add backups and error tracking;
   - D11: add a virus scan;
   - C9: add a minimal contacts list;
   - D12: read digital signatures;
   - I8: stamp a copy;
   - H2: no scraped text in the product.
3. **Reconcile:** F3 with O1, and A3 with H1 and O5. Pick one in each pair.
4. **Revisit:** B6 (opt-in), G3 (two safety limits), M3 (build to AA now), I6 (answer box per comment), N7 (3–5
   interviews before the builder).
5. **Then write `docs/ARCHITECTURE.md`, `docs/AGENTS.md` and `docs/TICKETS.md`** (as O7 says), with the build order
   from O2.
