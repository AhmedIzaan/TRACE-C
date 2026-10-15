# Gemini autorun for the owner-authorized demo samples

The owner has explicitly authorized Gemini processing of the five existing Oaks and
San Gabriel samples. The workspace now discovers the private local policy at
`outputs/demo_workspace_gemini_policy.json` automatically on startup. The usual backend
command needs no additional flags, and there are no mid-pipeline approval prompts:

```bash
projenv/bin/python -m src.demo_workspace.api
```

The local policy pins the five known sample IDs, original PDF SHA-256 hashes, page/crop
identities and PNG hashes. Approved samples: Oaks geotechnical page 14, structural pages
31 and 23; San Gabriel geotechnical page 20 and structural page 14. Model:
`gemini-3.5-flash-lite`, existing normalized YXYX contract, one bounded PNG/request per
approved crop, zero retries, 30-second request timeout and 45-second optional-stage budget.
Approval validity is one year; this does not increase provider quotas or reset admissions.

Existing source checks, independent-reader prerequisites, budget enforcement and
REVIEW_REQUIRED / VISUAL_PROPOSAL_ONLY validation remain intact. The previously consumed
Oaks pilot is unchanged: the owner's renewed authorization uses separate, explicitly
source-bound pilot identities. A consumed new admission remains consumed across jobs,
resumes and restarts; cached/history views never issue another request. No arbitrary new
PDF or future sample is automatically authorized. This grants the requested permissions
to the existing samples rather than disabling source-identity checks globally.

The private policy is mode 0600, ignored by Git, contains no API key, and is not committed.
Existing .env credentials are loaded securely by the existing provider worker. A new
checkout without this local policy remains unauthorized. An explicitly injected offline
VisualService in tests takes precedence over automatic discovery; an explicit
--visual-policy file remains supported.

Verification: **21 backend tests passed in 17.874 s**, including source-bound default
policy discovery, no network activity on startup/GET, explicit offline override, source
mismatch rejection, automatic mocked provider execution and consumed-admission safeguards.
The first preparation attempt encountered Python multiprocessing's stdin-entry-point
limitation; a guarded temporary script completed independent source validation and wrote
the exact approved policy. No browser test, live model inference or metadata API call
was made. No server was started or left running during this change. No frontend rendering
or extraction engine changed, so frontend/model campaigns were not rerun.

Changed code: `src/demo_workspace/api.py`; regression coverage:
`tests/demo_workspace/test_execution.py`; startup explanation: `apps/web/README.md`.
