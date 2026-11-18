# Data-use terms: DRAFT for the founders (T10.7)

Status: draft, 2026-11-18. **Not legal advice and not decided.** B6 and G4 in `DECISIONS.md` are still open; this text assumes the recommended option of each, and marks every place the founders must choose. A lawyer must read it before any county sees it.

## Decided by the founders (2026-11-18, recorded in `DECISIONS.md`)

1. **B6, using county data to improve the AI: opt-in only.** The county owns its data. Reuse needs the county's written opt-in; it never goes to an AI provider for training. Built as the county's **Data use** switch (see below).
2. **G4, the AI provider: paid-tier providers now, private models later.** Paid API tier only, with the provider's no-training terms and zero retention where offered. The plan is to move to private or self-hosted models later; the terms below say "AI provider" so they keep working when that changes. Check the current provider terms before quoting them.
3. **M7, when a county leaves:** all data (ZIP and CSV) returned within 30 days, then deleted, backups included after their cycle, with written confirmation.
4. **M4, records:** applications and all versions are never deleted by us; the county sets its own retention; export as a ZIP per application is built.
5. **G3, cost control:** the number of model calls is estimated before a run, a monthly budget is set per county, results are cached, and only changed pages are re-run.

Still open: the breach-notice time (founders, 2026-11-18: left open until a breach or a county asks), and a lawyer's reading of this text (founders, 2026-11-18: the lawyer, AI liability M5 and insurance M8 are left for the very end). The monthly budget is set (5,000 calls per county to start).

## Draft text for counties (plain words)

**Whose data it is.** The county owns the applications, drawings, reports, comments, decisions and records it puts in or makes in the platform. Applicants own what they submit; the county may use it for plan review. We act on the county's behalf.

**What we use it for.** To run the service: reading the documents, finding issues for staff to confirm, sending messages, keeping the activity log, and giving the county its exports. Nothing a county puts in is shown to another county.

**The AI provider.** Pages and text are sent to the AI provider only to produce findings for that county. We use a paid tier whose terms say customer data is not used to train its models [CHECK the current provider terms and cite them]. [IF AVAILABLE: zero data retention.] We record every call (when, which step, size, from the cache or not) so the county can see its usage (AI usage page).

**Improving the AI.** By default we do not use a county's data to improve the AI. A county may agree, in writing and per project type, that staff corrections and dismissals on its applications are copied, with names and addresses removed, into our test sets. It may withdraw at any time; copies already used in a published test result are removed from the next release.

**Staff stay in charge.** The AI suggests; a person confirms. Every finding, edit and dismissal is recorded with who and when.

**Security.** Each county's data is separated in the database; changes and exports are logged; see `docs/SECURITY.md` for what is done and what is open. We tell a county about a breach affecting it [NOTICE TIME LEFT OPEN: decide when it matters].

**Export and leaving.** A county can export its applications, comments and timings (CSV, and a ZIP per application) at any time. When the contract ends we delete the county's data within [30] days on request and backups within [90] days, after the county confirms the export is complete.

**Records laws.** The county decides what must be kept as a public record. We do not delete a county's records while it is under contract unless it asks.

## Where the product already supports this

| Promise | In the product |
|---|---|
| County sees AI usage | T10.1, `GET /usage` |
| Export at any time | T10.3, Reports page "Your data" |
| Separation between counties | row-level security (test26) |
| Everything logged | activity log (test30) |
| Collecting the examples, once the switch is on | `python -m app.improvement_export` (never before the agreement date, one example per finding, county's lines removable; logged; T10.7, test72) |
| Per-county switch for data use | County settings, **Data use** tab: off by default; on needs who agreed in writing and the date; every change is a settings version and an activity event; a preview shows exactly what would be copied, with identifying text removed (T10.7, test66) |
| Giving back and deleting a county's data | `python -m app.county_exit` (export, plan, delete with a certificate); an operator tool, no web route (T10.7, test67) |
