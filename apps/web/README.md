# TRACE-C evidence workspace

Requires Node >=20.9, the existing Python virtual environment, and the authorized local
curated sample campaign. Private PDFs/images and model outputs are not bundled here.

From the repository root:

```bash
projenv/bin/python -m src.demo_workspace.api
```

In another terminal:

```bash
cd apps/web
npm ci
NEXT_TELEMETRY_DISABLED=1 npm run dev
```

Open **http://localhost:3000** or **http://127.0.0.1:3000**.
The workspace CORS policy permits only these two exact frontend origins; other ports
and external origins remain blocked.
The API defaults to localhost:8000. A different trusted API origin can be configured
with `NEXT_PUBLIC_API_ORIGIN` before building. Never put credentials in public variables.

Production: `npm run build`, then `npm start` (both bind to localhost by default).
The new Python entry point extends Milestone B; legacy entry points remain unchanged.

Current runs use `outputs/demo_frontend_jobs`; read-only historical runs are validated
from `outputs/demo_pipeline_validation_03/jobs` when available. Missing local data is an
explicit unavailable state. No samples, transcription answers or model results are mocked
in the application. Synthetic fixtures exist only in `tests/`.

`Run Extraction Pipeline` sends only a sample ID plus an explicit new-attempt intent
in the endpoint query. The server decides applicable processing. Legacy POST without
the query remains idempotent. Concurrent clicks share the current active job; completed
runs remain preserved.
On this workstation, the owner has authorized the five existing Oaks/San Gabriel crops.
The backend automatically loads `outputs/demo_workspace_gemini_policy.json` on startup;
no approval prompt or `--visual-policy` argument is needed. The local policy stays ignored
by Git. It authorizes bounded images only, with existing one-request-per-approved-crop
budgets and zero retries. Existing consumed pilot records are preserved. Restart the
backend to load it; no provider request occurs until an eligible extraction job runs.

No browser action grants cloud consent. Gemini is always planned and runs automatically when a protected operator policy
authorizes the exact source/crop and prerequisites/budgets permit. Without that policy
it reports NOT_AUTHORIZED. Historical Gemini proposals are separate and remain unverified.
See docs/demo/DEMO_EXTRACTION_ACTION_FIX.md for operator configuration; no new cloud
request is authorized by this frontend.

Checks: `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`.
`npm run test:e2e -- live.spec.ts` is an **opt-in local development acceptance run** requiring both servers,
authorized source data and installed Google Chrome. It performs one bounded native-routed
extraction and requires a fresh `TRACE_C_QA_OUTPUT` directory. With an approved local
Gemini policy loaded, browser tests that submit jobs can also consume an approved live
request; do not run them unless that is intended. Ordinary unit tests use synthetic
sources and perform no live requests. Screenshots
and source content remain ignored under the repository's outputs directory.

Use `TRACE_C_QA_OUTPUT=../../outputs/<fresh-campaign>` for every browser campaign.
The targeted `finish.spec.ts` checks saved history/mobile review without new inference;
run it separately with a fresh output directory. Neither browser suite is ordinary CI.

For server-owned reader demonstrations use `--diagnostic-trace` on the Python command.
It preserves reliable native evidence while tracing bounded readers. Run a real one-click
acceptance campaign with `npm run test:e2e -- action.spec.ts` only after both servers are
ready and with a fresh TRACE_C_QA_OUTPUT. Recovery tests require an explicit existing job;
TRACE_C_QA_OBSERVE_ONLY=1 is read-only and never repeats extraction.
