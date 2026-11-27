# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Two groups, both first-class.
- **County plan reviewers and county admins.** They receive construction applications (structural drawings plus geotechnical reports), check them against the code and against themselves, and send corrections. They work at a desk on wide monitors, for long sessions, with drawings open. A person always makes the final call.
- **Applicants.** Architects, engineers, contractors and owners who apply for a permit, upload drawings and reports, answer the county's form, and respond to corrections. Often on a laptop, sometimes on a phone, usually not a daily user.

## Product Purpose
TRACE-C is an AI plan-review platform for US county building departments. The system reads the submitted PDFs, finds what does not match (inside a document, between drawings and reports, against the adopted code), and points to the exact box on the page. Staff confirm, edit or dismiss every finding. The model reads and points; code does the maths and decides what is verified. Every value traces back to a place on a page.

## Positioning
A finding is never a claim without a place. Each one is tied to a box on a page and shows how sure the system is, so the reviewer checks what the system is unsure about instead of re-reading everything, and the applicant gets plain, specific corrections.

## Operating Context
- Multi-county: each county has its own branding, permit types, code editions, queues, numbering, retention and members, and sees only its own data.
- Applicant portal at `/[county]`; review workspace at `/`; platform staff configure counties.
- Frontend: Next.js 16 / React 19, thin-line icons (Lucide, through `frontend/components/icons.tsx`), text through `t()` (English only for now); API: FastAPI. Read `frontend/AGENTS.md` first.
- Desktop-first for staff (1280px+, usable on tablet); the portal must work at 390px.
- Sample projects are test data only; never hardcode names, page numbers or phrases.

## Brand Commitments
The Cohere-derived system in `DESIGN.md` is the rulebook (white canvas, soft-stone surfaces, hairline rules, 8px cards and 22px media cards, light weights in Inter and Space Grotesk, deep-green product bands, one near-black pill action, no shadows), with the TRACE-C identity on top: the mark and lockup, the county badge, the drawn illustration kit (no mascot, and never another brand's marks), the journey strip and the boxed finding in coral. Binding. The source file is kept in `docs/design/cohere-reference.md`.

## Product Principles
1. Point, don't claim: every finding links to its page and box.
2. Surface doubt: low confidence, flags and unresolved links come first.
3. Keep the checking list visible while inspecting the page.
4. Dense and calm at the desk, warm and clear on the portal; both carry the same identity.
5. The county decides; the UI never implies the system is final.
6. The county is the host: its name and logo lead; TRACE-C is the quiet product behind it.
