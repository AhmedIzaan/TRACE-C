# Demo script (T10.5)

A 15-minute walk through TRACE-C / Airproof v2 for the FYP committee. It uses the **demo county** with a small cast and applications stopped at each stage of the journey.

> Co-founders who want the **same demo data as this machine** (the real Oaks and SGRCG extraction, not just the generated cast): see `docs/DEMO_BUNDLE.md` (one zip, two commands).

## Set up (once, before the demo)

1. Start the stack (`docker compose up -d`) and the frontend dev server (port 3002 in our setup; `npm run dev` in `frontend/`).
2. Seed the demo: `docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" -v "$PWD/cache:/code/cache" api python /code/validation/seed_demo.py`
   (about two minutes; `... seed_demo.py reset` removes it again). It makes **no Gemini call**.
3. The logins and their password are in `cache/demo_logins.txt` (git-ignored): **Dana Applicant**, **Sam Reviewer**, **Lee Lead**, **Ada Admin** (county admin; all `@demo.invalid`). With `DEMO_LOGIN=1` the sign-in page is one button per account instead, no password (T10.8): the applicant can start an application and upload the sample files listed on the documents step.
4. Use two browser windows (or one private window): one signed in as Dana at `http://localhost:3002/demo`, one as staff at `http://localhost:3002/`.

The applications (all Dana's, house permits): a **draft**, one **at intake**, one **in review** (Sam's task waiting), one with **corrections sent** (two comments), one **approved** (stamped copy).
The demo county also has the real **Oaks** and **SGRCG** projects (staff-made, with real extraction) for the drawings-against-reports story.

## The story

**1. The problem (1 min).** County plan reviewers read the same drawings and the soils report twice, by hand, to catch things like a footing sized for a different bearing pressure than the report allows. The AI reads and cross-checks; **a person confirms every finding**.

**2. The applicant (3 min), as Dana.**
- The county's page lists its permits and what each needs, without a login. Open **Your applications**: five applications, each with its status and *whose turn it is*.
- Open the **draft**: the step-by-step form saves as she types; the Documents step takes large PDFs directly with checks per file.
- Open **corrections sent**: the **Your response** tab. The county's comments are listed; she answers one, and the files are copied into a new version she can change. (Don't send it yet.)
- Open the **approved** application: the **Approved set** tab with the stamped drawing set. The original upload is untouched.

**3. The reviewer (5 min), as Sam, then Lee.**
- **My work** (top bar): the tasks waiting, by queue, due date and who has them. Take the one for *9 Elm Street*.
- Open it: the **task bar**, **Findings**, **Sheets**, **References**, **Design values**, **Compare**. Open a finding: the evidence is boxed on the sheet. **Confirm**, **Edit wording** or **Dismiss** (a dismissal needs a reason; it is stored with who and when and never overwritten).
- **Comments**: make a comment from a finding (its code section and evidence come along), start from a **standard comment**, **mark up** a spot on a sheet. Internal notes stay with the county.
- As **Lee** (review lead): **Release round**. The applicant is emailed; the comments freeze; a **corrections report PDF** with a picture for each comment is built.
- **Intake**: the application at intake shows the completeness checks; accept it or return it with a message.

**4. The county's view (2 min), as the demo admin or Lee.**
- **Reports**: backlog, days per round, rounds per application, and how often reviewers dismiss each check's findings (the false-alarm rate). Counts only, never per person.
- **Queues**, **Standard comments**, **Permit types** (**Review workflow** tab: which checks run, which queue each person's step goes to), **County settings** (adopted code editions, numbering, due days, email wording).
- **AI usage**: calls, tokens, how much the cache answered, and the monthly budget bar. **Your data**: CSV and a ZIP per application.

**5. Trust (2 min).** Every change is in an append-only activity log; each county's data is separated in the database itself (row-level security); an approved record is locked; internal notes cannot reach an applicant (a database constraint). `docs/SECURITY.md` lists what is done and what is open.

## If something goes wrong

- A page says "Could not load": the API container is down: `docker compose up -d`, wait 15 seconds.
- A task is missing from **My work**: the worker is still running that application's checks; refresh after a few seconds.
- To start over: `seed_demo.py reset`, then seed again.

## What is not built (say so before you are asked)

Code-compliance checks against IBC, ASCE 7 and IRC (agents for them are the next phase), the house-foundation check (waiting for the founders' house sets), Spanish, a visual workflow builder, a platform page to edit AI budgets (they are in a config file), and an upload virus scan.
