---
target: "landing page (Cohere build): not converting, cluttered, unclear CTA, text heavy, bland colour"
total_score: 21
max_score: 32
na_heuristics: 7,10
p0_count: 0
p1_count: 3
target_identity: "file:C:\\Users\\User\\Desktop\\Work\\sem 7\\FYP\\.claude\\worktrees\\landing-page\\frontend\\app\\welcome\\page.tsx"
target_fingerprint: "sha256:179398c111c9a59316a17b9187c025c9cbd6147fb67162f429112ff867604fa4"
target_path: "C:\\Users\\User\\Desktop\\Work\\sem 7\\FYP\\.claude\\worktrees\\landing-page\\frontend\\app\\welcome\\page.tsx"
timestamp: 2026-11-27T09-15-01Z
slug: frontend-app-welcome-page-tsx
---
Method: dual-agent (A: design-review sub-agent, B: detector and browser sub-agent)

# Critique of the TRACE-C landing page (/welcome), Cohere build

User's verdict tested: not converting (structurally likely; demo-only CTAs, product below fold), too cluttered (partly; 11 sections, 4 chrome layers, 8 interactive items on screen one), unclear CTA (half; 3 labels for one action, loud Staff log in pill), text heavy (true mid-page; ~1,143 words, same message ~7 times), less visual diversity (true for imagery, one drawing ~11 times; layout ~10 types), bland colour (true; 57-66% white, blue 0.3% of pixels).

Score: 21/32 (66%). Heuristics 7 and 10 n/a (Persuade). Scores: 1:3, 2:3, 3:3, 4:2, 5:3, 6:2, 8:2, 9:3.

Specificity: half specific (viewfinder mark, boxed finding, callouts); generic skeleton; Cohere system relies on rich media that this build removed.

Scan: source clean; URL scan oversized-h1, overused-font, nested-cards (borderline), content-hidden-at-rest (false positive, scroll is in main.wl-main). Axe 1 violation at 1440 (.mon__letter-foot 3.12:1), 0 at 390. 19 targets under 44px. 0 console errors. Keyboard focus visible on 25/25. Reduced motion passes.

## Priority issues
- [P1] First screen shows type and no product (sheet at y=793). Fix: split hero, cut announcement strip, h1 ~64px. layout.
- [P1] Four sections explain one idea; weak proof. Fix: cut Example figures, why panel, move estimator; one two-pane 3,000 vs 2,500 comparison; ~7 sections. distill.
- [P1] Visual monotony: one drawing x11, 30% white on white. Fix: pale-blue band for figures and statement, blue box on key phrase, six different crops, one real product view. colorize, bolder.
- [P2] CTA naming, weight, stacking. Fix: one label, Staff log in as text link, delete Open it and Monday button, hide in-section CTA under sticky. clarify.
- [P2] Monday too long and empty; contrast fail. Fix: ~1,200px, four ~15-word steps, drawing ~560px, no dimmed state. adapt, polish.

## Persona red flags
Jordan: demo of what; "0 findings" cryptic; Example figures read as claims; no plain pilot description. Riley: no real workspace view; six identical thumbnails; Example figures on a live page; applicants have no door. Casey: h1 six lines; ~175px chrome stack; 345-506 word screens; mailto dead end.

## Questions
1. Keep only the 3,000 vs 2,500 comparison between hero and close? 2. Pilot request or demo visit as the goal? 3. Different system, or a richer drawn media kit?
