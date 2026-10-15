# TRACE-C local evidence-review backend

This is a single-host demonstration API for a future Next.js client. It exposes prepared
samples, bounded native extraction and review results. It performs no compliance check,
cross-document semantic matching or cloud inference. Existing engines are called from
an adapter; route handlers do not implement extraction rules.

## Setup and start

```bash
projenv/bin/python -m pip install -r requirements-demo.txt
projenv/bin/python scripts/prepare_demo_samples.py --all
projenv/bin/python -m apps.api
```

The launcher binds `127.0.0.1:8000`, one API process, access logs disabled. CORS permits
only `http://localhost:3000`, GET/POST and Content-Type; credentials are disabled. Do
not expose this service publicly. No login/upload/multi-tenant security is implemented.
Private local PDF text is returned to the local browser for review.

Server-side Python configuration can use `apps.api.main.create_app(sample_root=...,
job_root=..., workspace=..., max_concurrent=1, max_pending=4, timeout=90)`. Browsers cannot
set these paths or limits. The defaults are ignored `outputs/demo_samples` and
`outputs/demo_jobs`. A file lock prevents two server processes sharing one job store.

## Endpoints

| Method and path | Result |
|---|---|
| GET `/api/v1/datasets` | Validated datasets and sample counts |
| GET `/api/v1/datasets/{dataset_id}/samples` | Topics, source roles and unresolved pairing states |
| GET `/api/v1/samples/{sample_id}` | Source metadata, crop coordinates, validation and capabilities |
| GET `/api/v1/samples/{sample_id}/preview?side=structural` | Validated structural PNG; use `geotechnical` for the other side |
| POST `/api/v1/extractions` | HTTP 202 job ID, or existing compatible job |
| GET `/api/v1/extractions/{job_id}` | State, stage, completed sides, safe failure and timing |
| GET `/api/v1/extractions/{job_id}/results` | Separately identified per-side outputs; canonical evidence statuses retained |
| POST `/api/v1/extractions/{job_id}/cancel` | Cancels queued work or terminates the active worker process group |

Submission body:

```json
{
  "sample_id": "sample-<24 hex characters>",
  "sides": ["geotechnical", "structural"],
  "mode": "offline",
  "enable_semantic_discovery": true
}
```

Only offline mode is accepted. Extra fields, model IDs, credentials, source paths and
cloud flags are rejected with redacted validation errors. Request bodies are limited
to 4 KiB, including streamed bodies. Unknown IDs and unavailable sides fail explicitly.

## Execution and results

A bounded local FIFO queue supervises fixed Python worker subprocesses, with no shell.
Defaults: one concurrent job, at most four admitted running/queued jobs, 90-second
wall timeout. Worker limits on Linux: 2 GiB address space, 110 CPU seconds and 32 MB
per output file. Process groups are terminated on timeout/cancel. Credential environment
variables are not passed; workers block Python socket connections and never load .env.
This guard is not a sandbox for arbitrary hostile native code.

Workers reopen original PDFs, select fully contained original native blocks, use
`candidates_from_tokens` and `collect_evidence`, and validate canonical v1 records.
Structural semantic discovery reuses Phase 4 context/discovery/link/schema APIs. An
empty native crop remains PARTIAL with NO_NATIVE_TEXT_REQUIRES_OCR. A finished job
means available bounded processing completed, not the drawing was fully understood.

Each side returns tokens, candidates, `evidence_v1`, optional structural `semantic_v2`,
relationships, omissions and limitations. Geotechnical semantic v2 is null. FOUND
retains its existing software-grounding meaning, not engineering approval. No Gemini
proposal or newly parsed semantic candidate is promoted. No original canonical output
or confirmed-evidence file is modified.

Fresh work is labelled FRESH_NATIVE_EXTRACTION; preparation reuse is selection/crop
reuse only. Repeated compatible submissions return the same job with `reused: true`.
Results are labelled VALIDATED_SAVED_RESULT and `cached: true` because GET serves saved
worker output after input integrity checks and deterministic native/rule replay.
Timing and peak RSS refer to the original worker, not a repeated inference.

Durable atomic job records bind sample, source manifest, sides, semantics, rules and
limits. Missing/corrupt artifacts fail closed. Restarted unfinished jobs become FAILED
with SERVER_RESTART_INTERRUPTED_JOB; they are not silently resumed or relabelled complete.
Historical jobs/results remain preserved. Stale failed IDs are inspectable; there is no
automatic retry or budget reset.

## Compatibility and scope

Core requirements and existing CLIs remain independent of FastAPI. Install the optional
demo requirements to run backend tests. Synthetic tests use fake workers, real bounded
native extraction and blocked network paths. Source PDFs and runtime previews must not
be committed. No Next.js, new comparison rules, Gemini, model download or Phase 5 work
is included.

Reference: [FastAPI CORS](https://fastapi.tiangolo.com/tutorial/cors/),
[manual server operation](https://fastapi.tiangolo.com/deployment/manually/) and
[background-task guidance](https://fastapi.tiangolo.com/tutorial/background-tasks/).
Long extraction uses supervised processes rather than event-loop background tasks.

## Prepared campaign in this checkout

The validated current campaign uses a fresh root; earlier roots are preserved with
historical code bindings. Start it explicitly:

```bash
projenv/bin/python -m apps.api \
  --sample-root outputs/demo_samples_20261015_v3 \
  --job-root outputs/demo_jobs_20261015
```

Metadata requests retain the independent startup geometry attestation only while the
manifest, preparation code, inventories, source PDFs and PNG hashes remain identical.
Preview retrieval additionally checks the selected side. Workers independently rerender
only the chosen extraction crops, not all prepared samples. Rehashed execution specs
must still reproduce the deterministic job ID before a worker or saved result is used.
