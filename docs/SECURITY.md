# Security checklist (T10.6)

What is done, what is checked by a test, and what is still open. Written 2026-11-18. Decisions M1 and M6 in `DECISIONS.md`.

## Done and tested

| Area | What | Where | Test |
|---|---|---|---|
| Sessions | HttpOnly, SameSite=Lax cookie, Secure unless `COOKIE_SECURE=0`; sessions expire (idle and absolute); MFA for platform roots | `auth.py`, `mfa.py` | test28, test33, test65 |
| CSRF | A cross-origin write is refused; a write with a session cookie must say an allowed `Origin` | `main.py: csrf_origin_check` | test28, test65 |
| Tenant isolation | Postgres row-level security on every county table, forced; the app role is not the table owner | migrations, `db.py` | test26 (every county table) |
| Access | Every route needs an action the role has (a test fails on a route without one); an outsider gets 404 | `authz.py`, `main.need` | test29 |
| Audit | Append-only activity log (the database refuses UPDATE and DELETE), decisions, comment history | `activity.py` | test30, test51, test52 |
| Headers (API) | nosniff, no referrer, no framing, Permissions-Policy, `Content-Security-Policy: default-src 'none'`, HSTS when Secure, `no-store` on logged-in reads | `security.py` | test65 |
| Headers (screens) | nosniff, no framing, referrer policy, Permissions-Policy; a Content-Security-Policy and HSTS in a production build | `frontend/next.config.ts` | production build run 2026-11-18: login, county page, apply page and a staff sheet viewer with its page image load with 0 policy violations |
| Rate limits | Changes per minute per session or address (`WRITES_PER_MINUTE`, 300), 429 with Retry-After; logins and signups; public pages (`PUBLIC_RATE_PER_MINUTE`); 20 drafts a day per user; fail open if Redis is down | `security.py`, `auth.py`, `applications.py` | test65, test28, test41 |
| Input | Field lengths match the columns (a longer value is 422, not a 500); uploads checked by size and type, stored by content hash, signed upload URLs only | `schemas.py`, `intake.py`, `storage.py` | test65, test42 |
| Exports | CSV cells starting `= + - @` are neutralised; every export is logged | `data_export.py` | test63 |
| Applicant privacy | Internal notes cannot reach an applicant (a database constraint and no route); an application is visible only to its owner | `comments.py`, `applications.py` | test52, test53 |
| Secrets | `FYP/.env` (Gemini and PageIndex keys) is git-ignored and mounted only into the worker; a scan of tracked files finds no key, token or private key; logs and errors replace the key with `[key]` | `.gitignore`, `pipeline/gemini.py` | scan run 2026-11-18 |
| Dependencies | `npm audit --omit=dev`: 0 vulnerabilities; the 80 Python packages installed in the API image checked against the OSV database: 0 advisories (2026-11-18). `requirements.txt` is not pinned, so repeat before a pilot and pin versions | | |

## Open (not done)

- **`backend/dev.env` is tracked.** It holds development defaults (database passwords for local containers, the dev admin). Production must supply its own values through the environment; the file must never carry a real secret. A production profile and a secrets store are not set up.
- **Python dependencies are not pinned** (`requirements.txt` uses `>=`): the audit was done on what is installed today; pin and repeat before a pilot. (`pip-audit` itself would not install here; the OSV database was queried directly.)
- **The screens' policy still allows inline scripts and styles** (`'unsafe-inline'`): Next.js writes small inline ones. Nonces would remove this; not done.
- **Antivirus scanning of uploads (D11)** is not built. PDFs are parsed with PyMuPDF; a malicious PDF is a risk for the worker. Run the worker without network access to anything but Redis, Postgres, storage and the model API.
- **Backups and error tracking (L4)** exist for the database (nightly dump); alerting does not.
- **Penetration test and a review of the signed-URL lifetimes** before real counties.
- **Data retention and deletion (M7)** and the data-use terms (T10.7) are not decided.
- **Rate limits are per session or address, not per county.**
- **Session lists and "sign out everywhere"** are not built.
