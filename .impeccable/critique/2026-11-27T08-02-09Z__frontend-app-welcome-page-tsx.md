---
target: this page (landing page /welcome)
total_score: 23
max_score: 32
na_heuristics: 7,10
p0_count: 0
p1_count: 2
target_identity: "file:C:\\Users\\User\\Desktop\\Work\\sem 7\\FYP\\.claude\\worktrees\\landing-page\\frontend\\app\\welcome\\page.tsx"
target_fingerprint: "sha256:eba645cc4eb2402efc9dd94c9dcf88001baa2b00288beade495d019a6de75242"
target_path: "C:\\Users\\User\\Desktop\\Work\\sem 7\\FYP\\.claude\\worktrees\\landing-page\\frontend\\app\\welcome\\page.tsx"
timestamp: 2026-11-27T08-02-09Z
slug: frontend-app-welcome-page-tsx
---
Method: dual-agent (A: design-review sub-agent, B: detector and browser sub-agent)

# Critique of the TRACE-C landing page (/welcome)

Score: 23/32 (72%, Good). Heuristics 7 and 10 scored n/a (Persuade page).

| # | Heuristic | Score | Key issue |
|---|---|---|---|
| 1 | Visibility of system status | 3 | Pinned Monday steps legible only by scrolling |
| 2 | Match system / real world | 3 | "Plain code does the arithmetic" is developer phrasing |
| 3 | User control and freedom | 3 | Sticky bar and announcement strip can't be dismissed |
| 4 | Consistency and standards | 3 | Slider callout tints carry no meaning; Start small numerals looked garbled |
| 5 | Error prevention | 3 | Estimator shows no limits or error state |
| 6 | Recognition rather than recall | 3 | Six checks appear in three places |
| 7 | Flexibility and efficiency | n/a | Persuade page |
| 8 | Aesthetic and minimalist design | 2 | 13 sections, four how-it-works devices, same three findings ~5 times |
| 9 | Error recovery | 2 | No way to ask a question without the pilot address |
| 10 | Help and documentation | n/a | Persuade page; FAQ is the help layer |

## Design specificity verdict
Mostly specific (drawn sample sheet with boxed findings, viewfinder corner device, "a finding is never a claim without a place", honest labelling); generic skeleton (the standard B2B SaaS section order borrowed from the reference site, hard-hat stock photos, pastel bands).

Deterministic scan: source scan clean. Live-page scan: nested-cards on .hs__sheet (borderline false positive); content-hidden-at-rest 71% (false positive: page scrolls inside main.wl-main, 0 of 21 reveal elements stay hidden once main is scrolled). Tap targets: "Open it" 69x21 and footer "Staff log in" 71x23 under 24px; 20 targets under 44px at 390. Axe 0 violations (incomplete contrast checks are all inside the hero sample sheet). No console errors, no overflow, CLS ~0, 30 of 30 tab stops have visible focus.

## Priority issues
- [P1] Too long and repetitive (14 screens; same three findings ~5 times; four how-it-works devices). Fix: keep Monday, fold or cut slider, merge showcase and carousel, 9-10 sections. Command: distill.
- [P1] Identical CTAs repeat; pilot-mode form not seen in this run's render. Fix: vary wording by context, drop the "why" panel button, pilot summary higher, re-test with pilot address set. Command: layout, then audit.
- [P2] Example figures stacked under the counted strip, double tags, disclaimer marked up as an h2 after the h1. Fix: counted strip alone; examples as one secondary block or as questions; demote the disclaimer. Command: clarify.
- [P2] Photos poorly fitted (site workers vs desk reviewers) and heavy (~975KB, ~3x oversized, not next/image). Fix: office/counter scenes or drawn illustrations; resize and use next/image. Command: shape, then optimize.
- [P2] Phone: Monday wastes ~3 screens, wordmark missing, targets under 44px, "Open it" and footer "Staff log in" under 24px. Fix: stack Monday on phones, show wordmark, move Staff log in into Menu, raise targets to 44px. Command: adapt.

## Persona red flags
- Jordan: "Staff log in" same weight as nav; "Your first Monday" unclear without sub-line; statement dim before scroll; "AI" only in FAQ.
- Riley: Estimator has no limits or error message; reveals gated on the inner scroller; strip and sticky bar not dismissible; Start small numerals looked garbled (unconfirmed).
- Casey: 56px sticky bar covers content; showcase tabs clip with no scroll cue; wordmark missing; 20 targets under 44px; Monday ~3 empty screens.

## Minor observations
Demo county offered three times in the first 600px; reassurance line is 13px grey; slider and people-panel tints carry no meaning; footer has no contact, privacy or terms; h1 accessible name may run "mismatch." and "Skip" together; four non-button tab stops (correct for tabs and scroll region); load timings are dev-server only.

## Questions to consider
1. Would removing everything between the hero and the estimator except Monday lower or just speed up pilot requests?
2. What if the people shown were at a desk with a boxed finding on the monitor?
3. Would a blank "Your pilot would put a number here" slot persuade more than four labelled invented numbers?
