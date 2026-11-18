# Data-use terms: DRAFT for the founders (T10.7)

Status: draft, 2026-11-18. **Not legal advice and not decided.** B6 and G4 in `DECISIONS.md` are still open; this text assumes the recommended option of each, and marks every place the founders must choose. A lawyer must read it before any county sees it.

## What we ask the founders to decide

1. **B6, using county data to improve the AI.** Recommended: **opt-in**, per county, off by default, switchable later, never retroactive. The written ticket said "opt-out chosen; opt-in recommended": pick one. Opt-in costs us test data; opt-out costs us trust in procurement.
2. **G4, the AI provider.** Recommended: paid API tier only, with the provider's no-training terms and zero retention where offered, and a US region if offered. Check the current terms of the provider before quoting them.
3. **M7, when a county leaves.** How long do we keep its data (suggest: export on request, delete within 30 days after the contract ends, backups age out within 90 days)?
4. **M4, records retention.** Public records laws may require the county to keep its review records; the county, not we, decides how long. Say so.

## Draft text for counties (plain words)

**Whose data it is.** The county owns the applications, drawings, reports, comments, decisions and records it puts in or makes in the platform. Applicants own what they submit; the county may use it for plan review. We act on the county's behalf.

**What we use it for.** To run the service: reading the documents, finding issues for staff to confirm, sending messages, keeping the activity log, and giving the county its exports. Nothing a county puts in is shown to another county.

**The AI provider.** Pages and text are sent to the AI provider only to produce findings for that county. We use a paid tier whose terms say customer data is not used to train its models [CHECK the current provider terms and cite them]. [IF AVAILABLE: zero data retention.] We record every call (when, which step, size, from the cache or not) so the county can see its usage (AI usage page).

**Improving the AI.** [OPT-IN VERSION] By default we do not use a county's data to improve the AI. A county may agree, in writing and per project type, that staff corrections and dismissals on its applications are copied, with names and addresses removed, into our test sets. It may withdraw at any time; copies already used in a published test result are removed from the next release. [OPT-OUT VERSION: the same, but on by default with a clear way to switch off in county settings.]

**Staff stay in charge.** The AI suggests; a person confirms. Every finding, edit and dismissal is recorded with who and when.

**Security.** Each county's data is separated in the database; changes and exports are logged; see `docs/SECURITY.md` for what is done and what is open. We tell a county about a breach affecting it without delay [DECIDE: hours or days].

**Export and leaving.** A county can export its applications, comments and timings (CSV, and a ZIP per application) at any time. When the contract ends we delete the county's data within [30] days on request and backups within [90] days, after the county confirms the export is complete.

**Records laws.** The county decides what must be kept as a public record. We do not delete a county's records while it is under contract unless it asks.

## Where the product already supports this

| Promise | In the product |
|---|---|
| County sees AI usage | T10.1, `GET /usage` |
| Export at any time | T10.3, Reports page "Your data" |
| Separation between counties | row-level security (test26) |
| Everything logged | activity log (test30) |
| Per-county switch for data use | **not built**: needs a `county_settings` flag once B6 is decided |
| Deleting a county's data | **not built**: needs M7 |
