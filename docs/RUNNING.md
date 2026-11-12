# Running the platform

## Services (Docker)

```
docker compose up -d          # db (Postgres 17), redis, storage (SeaweedFS S3 on :8333), api (:8000), worker
docker compose logs -f api worker
```

- The API runs `alembic upgrade head` on start. New tables: add a model in `backend/app/models.py`, then
  `docker compose run --rm api alembic revision --autogenerate -m "<what>"`.
- Object storage: SeaweedFS, because MinIO no longer publishes Docker images. The code uses plain S3 (boto3), so any S3 store works (set `S3_*` in `backend/dev.env`).
- The worker (RQ) runs the queues `outbox`, `intake` and `extraction`. Restart it after editing `pipeline/` or `backend/app/jobs.py`: `docker compose restart worker`.

## Database roles and jurisdictions (T1.1)

Postgres row-level security keeps each county's rows apart (`docs/ARCHITECTURE.md` §7). Two logins:

| Role | Used by | Setting |
|---|---|---|
| `fyp` (owner, superuser in dev) | alembic migrations, backups, tests that set up data | `MIGRATION_DATABASE_URL` (alembic), `PGUSER`/`PGPASSWORD` in the `backup` service |
| `fyp_app` (not owner, no BYPASSRLS) | API and worker | `DATABASE_URL` |

- `backend/dev.env`: `DATABASE_URL=postgresql+psycopg://fyp_app:fyp_app@db:5432/fyp`, `MIGRATION_DATABASE_URL=...fyp:fyp@...`,
  `APP_DB_PASSWORD=fyp_app` (the password the migration gives `fyp_app`; in production set a real one and use it in
  `DATABASE_URL`), `DEV_DEFAULT_JURISDICTION=demo`.
- Every request needs a jurisdiction: the header `X-Jurisdiction: <slug>`, or, in dev, `DEV_DEFAULT_JURISDICTION` when the
  header is missing (the frontend and `validation/score_*.py` rely on it; T1.3 removes it). Existing data is in the
  jurisdiction `demo` ("Demo County"). Unknown slug: 404. None and no default: 400.
- Scripts and tests that open a database session call `app.db.use_dev_default()` first (or `use_jurisdiction(id)`).
- A new jurisdiction is inserted as the owner for now (`INSERT INTO jurisdictions ...`); the root admin screen comes in T1.4.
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

## Frontend (Next.js 16)

```
cd frontend
npm run dev                   # http://localhost:3000 (or 3001 if 3000 is taken)
```

The API URL comes from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`). Allowed origins are set in `CORS_ORIGINS` in `backend/dev.env`.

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
