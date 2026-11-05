# Running the platform (A0)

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

## API (A0)

| Method | Path | What it does |
|---|---|---|
| POST / GET | `/projects` | Create a project (application form) or list projects |
| GET / PATCH | `/projects/{id}` | Project with files, jobs and the intake report; PATCH can set `warnings_accepted` |
| POST | `/projects/{id}/files` | Multipart: `slot`, `file`, optional `note`. Quick checks first; blocked files are not stored |
| DELETE | `/files/{id}` | Remove a file |
| GET | `/projects/{id}/intake` | Intake report: status, can_extract, project checks, files |
| POST | `/projects/{id}/extract` | Start extraction. Returns 409 unless intake is ok, or has warnings that were accepted |
| GET | `/jobs/{id}` | Job status, step, progress and per-step summary |
| GET | `/projects/{id}/pages` | Pages: size, PDF words, OCR mode and words, notes |
| GET | `/pages/{id}` | One page with its text blocks and line boxes |
| GET | `/pages/{id}/preview` | Page preview JPEG (1600 px) |
| GET | `/projects/{id}/search?q=` | Full-text search over all pages (PDF text, comments, OCR) with boxes |

Extraction runs the steps built so far (`STEPS` in `backend/app/jobs.py`); step 1 = pages, text, OCR.

Check a project after extraction: `python validation/a1_pages.py <project id>`.
