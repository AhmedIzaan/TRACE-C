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
