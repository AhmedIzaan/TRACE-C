# Sharing the demo: one zip, two commands

The demo county (accounts, projects, extraction results, uploaded drawings, cache) lives in this machine's Docker volumes and `cache/`. None of it is in git (the sample PDFs are kept out on purpose). To give the same demo to a co-founder, the person who has it makes a **bundle** (one zip) and shares it by hand (a drive link); the other person **imports** it. Script: `scripts/demo_bundle.py` (Python 3, standard library only).

## What a bundle holds

- The database: demo county, its settings, the three demo accounts, every project with its extraction results, findings, comments, approvals.
- The object store: the uploaded PDFs and the page preview images.
- The `cache/` folder: Gemini answers, OCR, sheet reads. So nobody re-runs extraction or spends Gemini credit.
- A manifest (date, code version, database version, project list).

It holds no secrets and none of the dev mail. By default it **leaves out the held-out sample project** (Tide; used only for final checks). Add `--with-held-out` to keep it. A bundle without it is about 190 MB.

## Make a bundle (the machine that has the demo)

```
docker compose up -d
python scripts/demo_bundle.py export            # -> output/demo_bundle-<date>.zip   (output/ is git-ignored)
python scripts/demo_bundle.py export --with-held-out
python scripts/demo_bundle.py export --exclude-project "%some name%"     # your own list instead of the default
```

Your own database is only read. Upload the zip to a shared drive and send the link.

## Load a bundle (the other machine)

1. `git pull` (the bundle was made with a given version of the code; the script refuses a bundle made with a newer one and says so).
2. Install Docker Desktop and Node. In `frontend/`: `npm install`.
3. `docker compose up -d` (first time: wait until the services are up).
4. Download the zip, then: `python scripts/demo_bundle.py import path/to/demo_bundle-<date>.zip`
   It asks you to type `yes`: **it replaces the local database, stored files and cache of this machine's setup.** Use `--yes` to skip the question.
5. Start the frontend: `cd frontend; NEXT_PUBLIC_API_URL=http://localhost:8002 NEXT_DIST_DIR=.next-3002 npx next dev -p 3002` (see `docs/RUNNING.md`; the API container for port 8002 is described there too).
6. Log in.

## The logins

`import` sets one known password for the demo accounts (all `@demo.invalid`, local only): **`Trace-C-demo-2026`**, or the one you give with `--password`. It also writes `cache/demo_logins.txt` and ends every old session.

| Who | Email | Sign in at |
|---|---|---|
| Dana Applicant | `demo-applicant@demo.invalid` | `http://localhost:3002/demo/login` |
| Sam Reviewer | `demo-reviewer@demo.invalid` | `http://localhost:3002/login` |
| Lee Lead | `demo-lead@demo.invalid` | `http://localhost:3002/login` |
| Ada Admin (county admin) | `demo-admin@demo.invalid` | `http://localhost:3002/login` |

Never use this password, or this seeding, on a real deployment.

**One-click demo logins (T10.8).** With `DEMO_LOGIN=1` (off by default; `DEMO_LOGIN=1 docker compose up -d api`) the sign-in page is
four buttons: applicant, reviewer, lead reviewer, county admin. One press, no password, and the accounts are **writable and shared**: the
applicant can start and submit an application, staff review it. They upload only the sample files. Which accounts have a button is
`DEMO_ACCOUNTS`; the county admin is made by `validation/seed_demo.py accounts` (run it once on a bundle made before 2026-12-03, then export
again).

**Sample files.** `python scripts/make_demo_samples.py <folder>` puts the samples and their `manifest.json` in `cache/demo_samples/`
(the whole Oaks drawing set and its geotechnical report, checked byte for byte; every model answer for them is already in `cache/`).
Then process them once in full (upload both into a project in their slots, `Drawing set` and `Geotechnical report or addendum`, and
run the extraction) and keep the result as the sample shortcut: `docker compose exec -T -w /code/backend api python -m app.demo_replay
save <project id>` (the api needs `./cache` mounted). Later uploads of the same two files are then ready in seconds. Delete that project
afterwards if you like: the snapshot keeps its results. A bundle exported afterwards carries all of it, since it carries `cache/`.

## Notes

- Import replaces data; it never merges. To get a newer demo, import a newer bundle.
- Gemini is not needed to look around the demo. A new extraction run needs the Gemini key (`.env`, not in git) and costs credit.
- After an import, the dev mail folder (`cache/mail`) starts empty: invitations and resets written from now on appear there.
- To start the demo from scratch instead (a small generated cast, no real projects), use `validation/seed_demo.py` (see `docs/DEMO.md`).
