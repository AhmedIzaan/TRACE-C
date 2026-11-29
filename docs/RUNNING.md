# Running the platform

## Services (Docker)

```
docker compose up -d          # db (Postgres 17), redis, storage (SeaweedFS S3 on :8333), api (:8000), worker
docker compose logs -f api worker
```

- The API runs `alembic upgrade head` on start. New tables: add a model in `backend/app/models.py`, then
  `docker compose run --rm api alembic revision --autogenerate -m "<what>"`.
- Object storage: SeaweedFS, because MinIO no longer publishes Docker images. The code uses plain S3 (boto3), so any S3 store works (set `S3_*` in `backend/dev.env`).
- Storage refuses unsigned requests; its dev keys are in `config/storage/s3.dev.json` (same as `backend/dev.env`). Browsers upload straight to it with signed URLs, so `S3_PUBLIC_ENDPOINT` must be the address a browser reaches (`http://localhost:8333` in dev).
- Set `NEXT_PUBLIC_S3_UPLOAD_URL` to the same public endpoint when building the frontend for a different storage address. The production browser policy allows uploads to that origin. The frontend defaults to `http://localhost:8333`.
- The worker (RQ) runs the queues `outbox`, `intake` and `extraction`. Restart it after editing `pipeline/` or `backend/app/jobs.py`: `docker compose restart worker`.

## Database roles and jurisdictions (T1.1)

Postgres row-level security keeps each county's rows apart (`docs/ARCHITECTURE.md` §7). Two logins:

| Role | Used by | Setting |
|---|---|---|
| `fyp` (owner, superuser in dev) | alembic migrations, backups, tests that set up data | `MIGRATION_DATABASE_URL` (alembic), `PGUSER`/`PGPASSWORD` in the `backup` service |
| `fyp_app` (not owner, no BYPASSRLS) | API and worker | `DATABASE_URL` |

- `backend/dev.env`: `DATABASE_URL=postgresql+psycopg://fyp_app:fyp_app@db:5432/fyp`, `MIGRATION_DATABASE_URL=...fyp:fyp@...`,
  `APP_DB_PASSWORD=fyp_app` (the password the migration gives `fyp_app`; in production set a real one and use it in
  `DATABASE_URL`).
- Every request needs a login and a county: the cookie `session` and the header `X-Jurisdiction: <slug>` (no dev default any
  more, T1.3; see "Dev login" below). Existing data is in the jurisdiction `demo` ("Demo County"). Unknown slug or no role in
  it: 404. No header: 400.
- Scripts and tests that open a database session directly call `app.db.use_dev_default()` first (the county `SCRIPT_JURISDICTION`,
  default `demo`) or `use_jurisdiction(id)`.
- A new jurisdiction is made by the platform root at `/platform` (T1.4, below); by hand as the owner it is still `INSERT INTO jurisdictions ...` (tests do that).
- **Changing `dev.env` does not reach a running container**, because `docker restart` keeps the old environment. The
  API container is created with `docker compose run -d --no-deps --name fyp-api-8002 -p 8002:8000 api`; after an
  environment change remove it (`docker rm -f fyp-api-8002`) and run that again. Workers: `docker compose restart worker`
  re-reads the env file only when the containers are recreated (`docker compose up -d --force-recreate worker`).
- Isolation check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test26_isolation.py`
  (creates and removes two throwaway jurisdictions; no Gemini).

## Outbox, email and scheduler (T1.5)

- `outbox` holds emails (later events) written in the caller's transaction: `from app import outbox; outbox.add(session, "email", {"to": ..., "template": "name", "context": {...}})`, then the caller commits. A worker sends it (queue `outbox`); no commit, no mail.
- The `scheduler` service (`python -m app.scheduler`, every 30 s, `SCHEDULER_INTERVAL`) enqueues `send_outbox` so no row is stuck. After editing `backend/app/*.py` restart it: `docker compose restart scheduler`. New service or changed compose/env: `docker compose up -d --no-deps --force-recreate worker scheduler`, and recreate the API container as above.
- `MAILER=log` (the only mailer; `backend/dev.env`): each mail is the file `cache/mail/<outbox id>.eml` (cache/ is git-ignored). Look at them there. No real email is sent.
- Templates: `config/email/<name>.txt` (first line `Subject: ...`) and `<name>.html`, Jinja2; `config/` is mounted read-only into the api and worker. Example: `test_message`.
- Rows: `docker compose exec db psql -U fyp -c "select id, status, attempts, next_attempt_at, last_error from outbox order by created_at desc limit 10"`. A `failed` row gave up after 8 attempts; set `status='pending', attempts=0` by hand to retry.
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test27_outbox.py` (an isolated part in a throwaway schema, then a stack part with the real worker and scheduler; `--no-stack` skips the second; its rows and files are removed; no Gemini). Backups include the table, so take a new one after a migration before `restore-check`.

## Accounts and login (T1.2)

- Routes under `/auth` (see http://localhost:8002/docs): signup, login, logout, me, password forgot/reset/change, verify. The session is the cookie `session` (HttpOnly, SameSite=Lax, 12 h idle / 7 days). Every other route but `/health` needs it (T1.3).
- `backend/dev.env`: `APP_URL=http://localhost:3001` (the base of the links in reset and verify mails: the frontend pages `/reset-password` and `/verify-email`) and `COOKIE_SECURE=0` (dev is plain http; leave it unset in production so the cookie is `Secure`). Changing them needs the containers recreated (see above).
- Mails are the files in `cache/mail/` (`MAILER=log`): open the newest to get a reset or verify link. A curl try-out: `curl -c jar -X POST localhost:8002/auth/signup -H 'content-type: application/json' -d '{"email":"me@example.com","name":"Me","password":"a long passphrase 42"}'`, then read the mail, `POST /auth/verify {"token": ...}`, `POST /auth/login`, `curl -b jar localhost:8002/auth/me`.
- A script that sends a POST while carrying the session cookie must also send `Origin: <one of CORS_ORIGINS>` (the CSRF check, `docs/ARCHITECTURE.md` §7); without a cookie no Origin is needed. A browser page on another origin gets 403.
- Login limit: 5 failed logins per email and 20 per address in 15 minutes give 429. Signup and forgot-password: 5 per email and 20 per address per hour; over it they answer the usual 202 and send nothing. To clear them by hand: `docker compose exec redis redis-cli --scan --pattern 'login_fail:*'` (and `'mail_rate:*'`) then `DEL` the keys.
- Users: `docker compose exec db psql -U fyp -c "select email, email_verified_at, disabled_at from users"`. Disable one with `update users set disabled_at = now() where email = '...'` (their sessions stop working at once).
- `argon2-cffi` is in `backend/requirements.txt`: after adding a dependency rebuild (`docker compose build api worker scheduler`) and recreate the containers.
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test28_auth.py` (TestClient part, then a live part against the API on :8002 and the real worker via `host.docker.internal`; `--no-live` skips the live part; test users `*@t28.invalid` are removed; no Gemini).

## Dev login and roles (T1.3)

- `backend/dev.env` has `DEV_ADMIN_EMAIL=admin@demo.invalid` and `DEV_ADMIN_PASSWORD` (dev values). Create or reset that account (a county admin in `demo`, email verified; idempotent; refuses when `COOKIE_SECURE` is on):
  `docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/seed_dev.py`. Log in at the frontend `/login` with it.
- Scripts that call the API (`validation/score_*.py`, `a1_pages.py`, `a2_score.py`, `scripts/upload_package.py`) log in through `scripts/devlogin.py` (env `DEV_ADMIN_*`, else `backend/dev.env`); anything of yours that sends a POST with the cookie must also send `Origin: http://localhost:3001`. The API default in these scripts is now :8002.
- A membership by hand (as the owner; roles `county_admin`, `review_lead`, `reviewer`, `outside_reviewer`; limits only for outside reviewers):
  `insert into memberships (id, jurisdiction_id, user_id, role, limits) select gen_random_uuid()::text, j.id, u.id, 'reviewer', '{}' from jurisdictions j, users u where j.slug='demo' and u.email='...'` (outside reviewer limits: `'{"applications": ["<project id>"], "disciplines": ["structural"]}'`). End one with `update memberships set ended_at = now() where ...`. The role x action table is `docs/ARCHITECTURE.md` section 7. Normally a county admin invites people (next section).
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test29_authz.py` (throwaway counties and users, removed at the end; no Gemini). `test24` (stack) and `test26` log in through `validation/authkit.py`.

## Members and invitations (T1.6)

- A county admin opens **Members** (top bar, only shown to admins; `/members`) and invites by email with a role. An outside reviewer is given applications, disciplines and optionally an end date. The person gets the mail `invite` (a file in `cache/mail/` with `MAILER=log`; the link is `APP_URL/accept-invite?token=...`, valid 7 days, one use), sets a name and password there (or logs in first when the email already has an account), and joins. Resend gives a new link (the old one stops), revoke kills it; re-inviting the same email replaces the pending invitation.
- API (county admin, header `X-Jurisdiction`): `GET /members`, `POST /members/invitations`, `POST /members/invitations/<id>/resend`, `DELETE /members/invitations/<id>`, `PATCH /members/<id>`, `POST /members/<id>/end`; open to a token holder: `POST /auth/invite/preview`, `POST /auth/invite/accept`; any role: `GET /me/access` (own role and actions). The last county admin cannot be ended or demoted. 50 invitations per county per hour (Redis key `invite_rate:<county id>`; `docker compose exec redis redis-cli DEL invite_rate:<id>` to reset).
- A county's first admin is invited by the platform root (T1.4, below). Pending invitations: `docker compose exec db psql -U fyp -c "select email, role, valid_until, accepted_at, revoked_at from invitations order by created_at desc"`.
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test31_invites.py` (two throwaway counties; a live part against :8002 and the real worker invites into `demo` and cleans up; `--no-live` skips it; no Gemini). The migration `d9b4f2a61c37` adds the table and `memberships.expires_at`: take a backup before it, `restore-check` after.

## Activity log (T1.7)

- Table `activity`: one row per change, append-only (the app role cannot UPDATE or DELETE; a trigger refuses it for the owner too). Read it per application: `GET /projects/<id>/activity?limit=50&offset=0` (admin, review lead, reviewer), or `docker compose exec db psql -U fyp -c "select created_at, actor_kind, event, payload from activity order by created_at desc limit 20"`.
- Write one from code: `activity.record(session, who, "thing.did", project_id=..., target=("thing", id), payload={...})` before the commit (`who` = the `need(...)` result, or None in the worker). A new endpoint that changes data must do this and get a step in `validation/test30_activity.py`, or the test fails.
- Deleting rows (test clean-up, a retention purge) is possible only as the owner inside a transaction that first runs `select set_config('app.purge_activity', 'on', true)` (`authkit.purge_activity(conn, "where ...")`). Tests that run against the demo county's real projects (test24) leave their activity rows; purge them with that setting.
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test30_activity.py` (two throwaway counties, removed at the end; no Gemini, no real worker needed).

## Platform root and support grants (T1.4)

- **A root account.** (Since T1.8 a root also passes a second factor, next section.) Make an existing account a platform root, as the DB owner (no API can): `docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/make_root.py <email>` (`--remove` takes it away). Dev: `seed_dev.py` also creates the root `DEV_ROOT_EMAIL` / `DEV_ROOT_PASSWORD` (`backend/dev.env`, dev values; `root@platform.invalid`). A root has no role in any county. Log in at the frontend `/login`, enter the code at `/mfa`: it lands on `/platform`.
- **New county, first admin** (root, `/platform` or the API): `POST /platform/counties` {slug, name, state}, then `POST /platform/counties/<id>/admins` {email} (the invitation mail in `cache/mail/`; at any time since T2.1, also when the county already has an admin; a root's email is refused). `GET /platform/counties` gives usage per county (counts only).
- **Support access.** A county admin gives a root read-only access at **Members, Support access** (or `POST /support/grants` {grantee_email, hours 1-72, reason}); it ends by itself or with **End now** (`POST /support/grants/<id>/revoke`). The root then sends `X-Jurisdiction: <slug>` like anyone else; without an active grant the answer is the stranger's 404. Every request under a grant (GET too) is a `support.accessed` row in the county's activity (`GET /support/log`, or `GET /projects/<id>/activity` for an application).
- **Platform audit log** (`platform_events`, append-only): `docker compose exec db psql -U fyp -c "select created_at, event, actor_user_id, target, ip, payload from platform_events order by created_at desc limit 20"`, or `GET /platform/events` as a root. Deleting rows (retention, test clean-up) only as the owner in a transaction that first runs `select set_config('app.purge_platform_events', 'on', true)` (`authkit.purge_platform_events`). Tests that log in through a `TestClient` write rows with the address `testclient`; `authkit.remove_users` purges them, a test that does not (test24) leaves them: purge `where ip = 'testclient'`.
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test32_platform.py` (two throwaway counties and counties made through the root API, removed at the end; no Gemini). The migration `f6a3d1b8e259` adds `users.is_platform_root`, `platform_events`, `support_grants` and three definer functions: take a backup before it, `restore-check` after.

## Root two-factor, grant mails, invitation clean-up (T1.8)

- **A root needs a second factor** (TOTP, any authenticator app). Until a root's session has passed it, `/platform/*` and every county route (also under a support grant) answer 403 `mfa_required` (enrolled) or `mfa_setup_required` (not yet). The frontend sends a root to `/mfa` after the password: enter the 6-digit code, or "Use a recovery code"; first time, the page shows the secret (type it into the app as a setup key, or open the link on a phone), asks for the first code, then shows **10 recovery codes once** (each works once). API: `POST /auth/mfa/setup`, `POST /auth/mfa/confirm {code}`, `POST /auth/mfa/verify {code | recovery_code}`; `GET /auth/me` has `mfa` (`none`, `ok`, `required`, `setup_required`). 5 wrong codes per account (or 20 per address) in 15 minutes give 429; clear by hand with `docker compose exec redis redis-cli --scan --pattern 'mfa_fail:*'` then `DEL`. County roles are not asked.
- **Settings** (`backend/dev.env`): `MFA_SECRET_KEY` (a Fernet key that encrypts the TOTP secrets in the database; make one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`; production sets its own and keeps it with the backups' secrets, because without it nobody can pass the second factor), `MFA_ISSUER` (name in the app, default Plan Review), `DEV_ROOT_TOTP_SECRET`, `INVITATION_KEEP_DAYS`, `GRANT_NOTICE_HOURS` (see below). Changing them needs the containers recreated.
- **Dev root.** `seed_dev.py` turns the dev root's second factor on with the fixed secret `DEV_ROOT_TOTP_SECRET` (dev value in `dev.env`; base32, 16 or more characters, a multiple of 8), so you can add it to an authenticator app once, or compute a code: `docker compose run --rm --no-deps api python -c "import os; from app import mfa; print(mfa.code_for(os.environ['DEV_ROOT_TOTP_SECRET'], mfa.current_step()))"`. A code works once: the next login needs the next 30-second code. Without that setting a root enrols itself at its first login. Run the seed after migrating.
- **Lost phone and lost recovery codes:** as the DB owner, after you are sure who asks: `docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/make_root.py <email> --reset-mfa`. It deletes the secret and recovery codes, closes that root's sessions' second-factor mark, and writes the platform event `mfa.reset`; the root enrols again at its next login. There is no API that turns it off.
- **Audit:** `select created_at, event, actor_user_id, payload, ip from platform_events where event like 'mfa.%' order by created_at desc` (events `mfa.enrolled`, `mfa.verified`, `mfa.failed`, `mfa.recovery_used`, `mfa.reset`; never a code or secret).
- **Grant mails.** Every active admin of a county gets `grant_created` when a support grant is made, and `grant_expiring` once, when the grant has 2 hours (`GRANT_NOTICE_HOURS`) or less left; a grant made shorter than 2 hours is announced right after it starts. The scheduler sends them (queue through the outbox like every mail; look in `cache/mail/`). A revoked grant gets no expiry mail. Templates: `config/email/grant_created.*`, `grant_expiring.*`.
- **Invitation clean-up.** The scheduler deletes invitations that were accepted, revoked or expired more than `INVITATION_KEEP_DAYS` (30; at least 7) days ago, in every county (database function `purge_invitations`, because `fyp_app` has no DELETE on `invitations`); the platform event `invitations.purged` records the count. By hand: `docker compose run --rm --no-deps api python -c "from app import members; print(members.purge_old_invitations())"`.
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" -v "$PWD/scripts:/code/scripts" api python /code/validation/test33_mfa.py` (two throwaway counties and users, `make_root.py` and `seed_dev.py` run in-process; waits for the clock when it needs a fresh code; the worker sends its mails; cleans up; no Gemini). Tests that log a root in through `validation/authkit.py` get a session already marked verified (`verified=False` leaves it closed). The migration `a1d5c7e93b42` adds `sessions.mfa_at`, `user_mfa`, `mfa_recovery_codes`, `support_grants.expiry_notice_sent_at` and `purge_invitations`: take a backup before it, `restore-check` after. `pyotp` and `cryptography` are in `backend/requirements.txt`: rebuild (`docker compose build api worker scheduler`) and recreate the containers.

## Configuration: permit types and versions (T2.1)

- A county admin opens **Permit types** (top bar; `/settings/permit-types`), makes one **from a starter template** (`config/templates/*.yaml`, mounted read-only like the email templates) or blank, edits the draft (Slots, Form, Settings), and **Publishes**. Staff (reviewers, leads) see it read only. Applications pin the newest published version when created with `permit_type` = the permit type's key (`POST /projects`); existing applications are not pinned.
- A new county starts with no permit types. The platform root (second factor passed) can also set up any county through `/platform/counties/<id>/permit-types...` (same routes; every write is logged in the county's activity as `platform` and in `platform_events`).
- By hand with curl (logged in, `Origin` header as above): `curl -b jar -H 'X-Jurisdiction: demo' -H 'Origin: http://localhost:3001' -H 'content-type: application/json' -d '{"template":"commercial_building"}' localhost:8002/permit-types`, then `PUT /permit-types/commercial_building/draft` {content}, `POST .../publish`. Export: `GET /permit-types/<key>/versions/<n>/export` (YAML); import: `POST /permit-types/import` with the YAML as the body. API docs: http://localhost:8002/docs.
- `jsonschema` is in `backend/requirements.txt`: rebuild (`docker compose build api worker scheduler`) and recreate the containers. The migration `b2e8f4a61d75` adds `permit_types`, `config_versions` (with the immutability trigger), `projects.permit_type_id` and `projects.config_version_id`: take a backup before it, `restore-check` after.
- Published versions cannot be changed or deleted, even by the owner. Test and clean-up code that must remove them runs `select set_config('app.purge_config', 'on', true)` first in the same transaction, then `update permit_types set current_version_id = null`, deletes `config_versions`, then `permit_types` (activity rows need `app.purge_activity`).
- Check: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test34_config.py` (three throwaway counties, removed at the end; no Gemini).

## Code library (T2.6)

- The table `code_sections` holds the building-code sections the agents refer to: section number, title, **our own summary** and key values that are facts (decision P11: no code text, none in the database and none in the repo). Seed files: `config/code_library/<code>-<edition>.yaml` (IBC 2018, 2021; CBC 2016, 2019, 2022; ASCE 7-10, 7-16; IRC 2018, 2021; 608 sections), `config/code_library/editions.yaml` (which editions exist, the ASCE 7 each adopts, the IBC a CBC edition follows), schema `config/schemas/code_library.schema.json`.
- Load (idempotent; run it after pulling new seed files; writes as the owner because the app role can only read the table): `docker compose run --rm --no-deps -T -v "$PWD/scripts:/code/scripts" api python /code/scripts/load_code_library.py` (`ibc-2021` loads one file; `--check` validates without a database). A section removed from a file is reported as `stale` and kept; delete it by hand as the owner.
- Adding or changing an entry: edit the YAML. A summary is at most 400 characters, written in our own words (what the section is for and what a reviewer looks for); a quotation of 8 words or more in quotes is refused; a `source_note` is required (the file's applies unless a section sets its own). `related` refs are `"<CODE> <edition> <section>"` and must resolve. Do not paste code text. Section numbers are written from the model codes' numbering and are to be checked against the licensed text when we hold it.
- Read: `GET /code-library?code=&edition=&prefix=&q=` and `GET /code-library/{code}/{edition}/{section}` (also `/code-library/editions`), any staff role, outside reviewers and support included; from an agent, `ctx.code(...)`.
- The migration `d6f2a8c41b95` adds the table: back up before it (`docker compose run --rm backup once`), `restore-check` after a new backup. Recreate the API container and restart worker and scheduler after backend changes.
- Check: `docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/scripts:/code/scripts" api python /code/validation/test38_code_library.py` (a throwaway county with one user per role; adds one row and removes it; no Gemini).

## County settings (T2.7)

- A county admin opens **County** (top bar; `/settings/county`): tabs **Codes** (adopted editions with effective dates and a "which edition applies on a date" check), **Numbering** (format, prefix per permit type, a live preview of the next number), **Due days** (first review and resubmittal per permit type, business or calendar days, holidays), **Branding** (display name, colour with a contrast check, contact details, logo upload) and **Emails** (subject and intro for the invitation and support-access mails), **History**. **Save as version N** stores everything as the next immutable version; staff and support see it read only. The platform root can do the same for any county through `/platform/counties/<id>/settings` (logged as `platform`).
- API (county header `X-Jurisdiction`): `GET|PUT /settings`, `GET /settings/history`, `GET /settings/versions/<n>`, `GET /settings/adopted?date=YYYY-MM-DD`, `GET /settings/numbering/preview?permit_type=&format=&prefix=`, `POST /settings/logo` (multipart `file`), `GET /settings/logo`. Docs at http://localhost:8002/docs.
- Record numbers: `POST /projects` with a permit type key that is one of the county's pinned permit types gives the application `record_number` (shown in the project list and sidebar). Default format `{type}-{yy}-{seq:4}`; a county's own format is set under **Numbering**. The counter lives in `record_counters` (one row per stem such as `BLD-2026-#`); to give a county's numbers back after deleting test applications set that row's `last_value` back as the DB owner. From code: `county_settings.next_record_number(session, county, permit_type)`, `settingscontent.due_date(start, days, calendar, holidays)`, `settingscontent.adopted_on(content, date)`.
- The demo county has generic demo settings made through the app (display name and logo, CBC 2019 to 2022-12-31 then CBC 2022, numbering `BLD-{yyyy}-{seq:5}`, due days 10 / 5 business days, two holidays, an `invite` intro) and the permit type `commercial_building`. To start the demo from scratch delete its `jurisdiction_settings` rows as the owner inside a transaction that first runs `select set_config('app.purge_settings', 'on', true)` (and the matching `activity` rows with `app.purge_activity`).
- Test clean-up that removes a county must delete its `jurisdiction_settings` (with `app.purge_settings`) and `record_counters` rows first. The migration `a8c3e5b17d94` adds both tables and `projects.record_number`: back up before it (`docker compose run --rm backup once`), `restore-check` after (take a new backup first). Recreate the API container and restart worker and scheduler after backend changes.
- Check: `docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test39_settings.py` (three throwaway counties, one user per role, 8 parallel clients for the numbering; removes everything, its mails and logos; no Gemini).

## Document slots and conditions (T2.3)

- An application's upload slots come from the config version it pins (`projects.config_version_id`); an application that pins none uses the starter template `config/templates/commercial_building.yaml` (`DEFAULT_TEMPLATE`; read once per process, so after editing a template recreate the worker and scheduler, `docker compose up -d --no-deps --force-recreate worker scheduler`, and the API container as above). `GET /projects/<id>/slots` shows them with `required` and the reason now; `GET /slots` no longer exists. A slot can carry `help` (a sentence on the upload screen) and `if_missing` (`blocked` or `warning`).
- `projects.answers` (JSONB) holds the answers to the pinned form; `POST /projects` and `PATCH /projects/<id>` accept `answers` (422 with paths when they do not fit the form). Without it the project's form columns are the answers.
- The migration `c4d7a9e25b81` adds `projects.answers`: take a backup before it (`docker compose run --rm backup once`), `restore-check` after (take a new backup first).
- Check: `docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" api python /code/validation/test36_slots.py` (a throwaway county; only reads the demo county's applications; no Gemini). The completeness agent's engine part: `test23_completeness_agents.py`.

## Commercial building template (T2.4)

- `config/templates/commercial_building.yaml` is the starter for a commercial permit type and the default for applications that pin no version. Research behind it: `docs/research/commercial_permit_forms.md`. After editing a template restart the processes that cached it: `docker restart fyp-api-8002 && docker compose restart worker scheduler`.
- Check: `docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" api python /code/validation/test37_commercial.py` (a throwaway county; reads the demo county's Oaks application and copies its file rows, with the same stored objects, into a throwaway application pinned to the template; removes everything; no Gemini).

## Application forms (T2.2)

- A permit type's form is the JSON Schema subset plus `ui` hints described in `docs/ARCHITECTURE.md` §7a. On the permit type page, **Form** shows the JSON beside a live preview; **Check answers** sends the answers (and the unsaved form) to the server. A form that uses anything outside the subset is refused when the draft is saved (422, with the path).
- By hand: `curl -b jar -H 'X-Jurisdiction: demo' -H 'Origin: http://localhost:3001' -H 'content-type: application/json' -d '{"answers": {"name": "x"}}' localhost:8002/permit-types/<key>/validate-answers` (add `/versions/<n>` before `/validate-answers` for a published version). No migration; recreate the API container after backend changes (`docker rm -f fyp-api-8002 && docker compose run -d --no-deps --name fyp-api-8002 -p 8002:8000 api`).
- Server side: `docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test35_forms.py` (a throwaway county; no Gemini; `config/` is already mounted by the compose file). Browser side, from the repo root on the host: `node validation/test35_forms_ts.cjs` (runs `frontend/lib/forms.ts` over `validation/forms_parity.json`, the same cases the Python test runs; needs `frontend/node_modules`). From Git Bash on Windows set `MSYS_NO_PATHCONV=1` before `docker compose run`, so `/code/...` is not rewritten.

## Public county pages and applicant accounts (T3.1, T3.2)

- `/<county>` shows the county's name, logo, colour and contact (Settings, County, Branding) and each ACTIVE permit type that has a PUBLISHED version, with a short description and a "What you'll need" list from its slots. The description is `settings.description` (up to 300 characters) in the permit type's configuration (edit it in the Settings tab of the permit type and publish; the starter templates carry one). A county with no open permit type, and an unknown one, show the same "not found" page. Short names that are site pages (`login`, `settings`, `projects`, `platform`, ...) cannot be used for a county (`portal.RESERVED_SLUGS`).
- Applicants: Start on a permit type goes to `/<county>/login?next=/<county>/apply/<key>` unless logged in; there they log in, create an account (name, email, password of 12+ characters, a verification mail) or reset a password. Dev mails are files in `cache/mail/`. After login they land on `/<county>/apply/<key>`, which starts a draft (or offers to continue one of the same type) and opens the wizard at `/<county>/applications/<id>/edit` (T3.3): a step per form section and a review; answers save themselves a moment after typing stops. Drafts are not shown to county staff. Submitting comes with T3.6. Signing up gives no role in any county.
- API (no login, per-address limit `PUBLIC_RATE_PER_MINUTE`, default 120 a minute): `GET /public/counties/<slug>`, `/permit-types`, `/permit-types/<key>`, `/logo`. Logged in: `GET /me/counties`. By hand: `curl localhost:8002/public/counties/demo/permit-types`.
- Check: `docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test40_public_portal.py` (three throwaway counties, users, a live sign-up mail through the worker; removes everything; no Gemini). Drafts: `... api python /code/validation/test41_drafts.py` (two throwaway counties; no Gemini). T3.3 adds migration `b5f9c2d84e17` (back up first: `docker compose run --rm backup once`); recreate the API container after backend changes.

## Frontend (Next.js 16)

```
cd frontend
npm ci                        # once (node_modules needs @carbon/icons-react)
npm run dev                   # http://localhost:3000 (or 3001 if 3000 is taken)
NEXT_PUBLIC_API_URL=http://localhost:8002 NEXT_DIST_DIR=.next-3002 npx next dev -p 3002   # a second server on another API
```

The API URL comes from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`). Allowed origins (3000, 3001, 3002) are set in `CORS_ORIGINS` in `backend/dev.env`; another port needs adding there (and the API container recreated). The county is not set at build time (T3.1): a county's public pages are `/<county>` (e.g. http://localhost:3002/demo, no login), and the staff workspace takes the county from the user's roles (`GET /me/counties`; a switcher in the top bar when there are several; every request carries the session cookie and `X-Jurisdiction: <slug>`); without a session a staff page goes to `/login`, a county page's Start goes to `/<county>/login`. While a dev server runs on one dist dir, build into another so the two do not clash: `NEXT_DIST_DIR=.next-build npm run build` (Next rewrites `tsconfig.json` when it does; `git checkout frontend/tsconfig.json` afterwards). Type check: `npx tsc --noEmit`; build: `npm run build`.

## Load the test projects

The packages are built by `scripts/make_packages.py` from the fixture YAMLs. They live outside the repo, in `fyp_local/packages`.

```
python scripts/upload_package.py "<fyp_local>/packages" oaks      # also: sgrcg, tide
```

This creates the project, uploads each slot file and prints the intake report.

## API

The full, current list of endpoints is at http://localhost:8000/docs (FastAPI's OpenAPI page).

Extraction runs the steps built so far (`STEPS` in `backend/app/jobs.py`); pages, documents, sheets, reports, facts.

Check a project after extraction: `python validation/a1_pages.py <project id>`.

## Backups

The `backup` service (in `docker-compose.yml`, runs `scripts/backup.sh`) checks every hour and backs up when the newest backup is over 24 h old, so a laptop that slept through the night catches up when Docker Desktop is back. It starts with `docker compose up -d`.

- **Where:** `${BACKUP_DIR:-../fyp_local/backups}` (outside the repo, same disk as Docker). Copy this folder to an external or synced disk now and then; that second copy is not automatic.
- **What:** `snapshots/<YYYYmmdd-HHMMSS>/` holds `db.dump` (`pg_dump -Fc` of `fyp`), `cache/` (the Gemini cache) and `objects.tsv` (key and size of every object). `objects/` is one synced copy of the `submissions` bucket (only new or changed keys are copied); keys removed from the bucket move to `objects_deleted/<date>/` and are erased after 7 days. `.env` is never mounted or copied. Redis is not backed up (queues only).
- **Retention:** the newest 7 snapshots, plus the newest snapshot of each of the 4 earlier weeks.
- **By hand:** `docker compose run --rm backup once` (backs up now). Check it: `docker compose run --rm backup restore-check`. It restores the newest dump into a separate database `fyp_restore`, prints live vs restored row counts for every table, and checks the backed-up object keys and sizes against the live bucket and the `objects/` copy. Ends with `RESTORE CHECK: OK`. Rows added after the backup show as differences.
- **Size now:** dump 7 MB, cache 22 MB per snapshot, objects 687 MB once. First run about 40 s.
- **Restore (real recovery):** start `db` and `storage` on empty volumes, then
  1. Database: `docker compose exec -T db createdb -U fyp fyp_new`, then `docker compose run --rm --entrypoint pg_restore backup --no-owner -h db -U fyp -d fyp_new /backups/snapshots/<ts>/db.dump` (or restore into `fyp` after dropping it).
  2. Objects: re-upload `fyp_local/backups/objects/` into the bucket `submissions` with the same keys (any S3 client; `boto3` `upload_file(path, "submissions", key)`).
  3. Cache: copy `snapshots/<ts>/cache/` over `./cache`.
- **Tested:** 2026-11-12, restore check against the 3 test projects: all 14 tables equal, 534 objects (719 MB) matching.
