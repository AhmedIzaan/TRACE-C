# Agent workflow: how tickets get built

Who does what when we work through `TICKETS.md` with Claude Code. The six ticket stages are in `TICKETS.md`
("How we work a ticket"); this file maps them to people and agents.

## Roles
| Who | Model | Does | Never |
|---|---|---|---|
| **Founders** | – | Decide (stage 3); approve any Gemini run; approve merges to `main` | – |
| **Lead** (main session) | Opus | Picks tickets, starts subagents, reviews their work, plans hard tickets, commits | Builds big tickets alone when a builder can |
| **`ticket-explorer`** (`.claude/agents/`) | Sonnet | Stages 1–2: explores, writes options + recommendation into the ticket | Changes code, calls APIs, commits |
| **`ticket-builder`** (`.claude/agents/`) | Sonnet | Stages 4–6 for a decided ticket: plans, builds, tests, writes the Outcome | Picks another option, calls Gemini, commits, pushes |

## Flow for one ticket
```
Lead picks ticket ──► explorer: Exploration + options in the ticket
                          │
                          ▼
             Lead checks it, sums up ──► Founders decide (or "take the recommendation")
                          │
                          ▼
             Lead writes "Decision:" under the ticket ──► builder: plan, build, test, Outcome
                          │
                          ▼
             Lead reviews (diff, "Done when", scores) ──► commit on phase-1
```
- **Small tickets** (a few lines of change, low risk): no separate explorer; one builder does all stages (see "Saving
  tokens"). Exploration, Decision and Outcome lines are still written in the ticket.
- **Hard tickets** stay with the Lead for the plan and a close review: T0.4 (versions), T0.5 (agent interface),
  T1.1 (row-level security), T1.3 (authorization), T5.1 (runner). The builder may still write the code.
- **Founders can pre-approve:** "take the recommendation unless it changes a Part 5 decision" lets the Lead decide
  small tickets without asking.

## Saving tokens
- Subagents always run on **Sonnet** (`model: sonnet`); only the Lead runs on Opus.
- **Small tickets skip the explorer:** the builder explores briefly, writes a short plan, then builds. Founders still
  decide if the plan changes a decision.
- **The Lead reviews the builder's diff** and the check results, not every file it read.

## Parallel work
- Run tickets in parallel only when no "Depends on" links them and they don't change the same files (models,
  migrations, `jobs.py`, `lib/api.ts` are the usual clashes).
- At most **2–3 builders at once.** Explorers are read-only on code, so more can run.
- Parallel builders each get their own git worktree (`isolation: "worktree"`). The Lead reviews each, commits it on
  the worktree's branch, and merges into `phase-1`.
- One builder at a time in the main folder.

## Branches and commits
- Work happens on **`phase-1`** (from `main`). One commit per ticket: `T0.1: <what>`, with the ticket's Outcome as
  the body.
- Only the Lead commits. Push only when the founders ask. Merge `phase-1` into `main` at the end of each step
  (0, 1, 2…), when the step's "Done when" holds.

## Rules every agent follows
- No hardcoding: sample projects are test data only. Tide is held out.
- No Gemini or PageIndex calls without founders' approval and a stated call count. Tests and score runs use the cache.
- Never open or print `.env`. No PDFs in the repo. Temp files in the job's `tmp` folder.
- Score runs must not drop (Oaks refs 45/45, facts 76/76) when the engine, extraction or agents change. Run only the
  tests a change can affect; skip unrelated ones and say which were skipped.
- Any frontend page, layout or UI/UX change uses the `impeccable` skill together with the repo's `DESIGN.md` (IBM
  Carbon) and `PRODUCT.md`, and is checked rendered at desktop and phone width.
- Decisions in `DECISIONS.md` are defaults; a ticket may change them, but says so in its Decision line.

## What gets written where
| Stage | Written in |
|---|---|
| Exploration, options | Under the ticket: `- Exploration (date):` |
| Decision | Under the ticket: `- Decision (date): option X, because …` |
| Outcome | Under the ticket: `- Outcome (date):` + status `done` |
| Changed design | `ARCHITECTURE.md` / `AGENTS.md`, same commit |
| Changed decision | `DECISIONS.md` Part 4 log, same commit |
