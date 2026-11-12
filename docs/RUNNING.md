# Running the platform

## Services (Docker)

```
docker compose up -d          # db (Postgres 17), redis, storage (SeaweedFS S3 on :8333), api (:8000), worker
docker compose logs -f api worker
```

- The API runs `alembic upgrade head` on start. New tables: add a model in `backend/app/models.py`, then
  `docker compose run --rm api alembic revision --autogenerate -m "<what>"`.
- Object storage: SeaweedFS, because MinIO no longer publishes Docker images. The code uses plain S3 (boto3), so any S3 store works (set `S3_*` in `backend/dev.env`).
- The worker (RQ) runs the queues `intake` and `extraction`. Restart it after editing `pipeline/` or `backend/app/jobs.py`: `docker compose restart worker`.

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
