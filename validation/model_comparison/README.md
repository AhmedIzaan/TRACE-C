# Butterfield model comparison

The five one-based PDF page numbers, source checksums, and expected values are in
[butterfield.json](butterfield.json). Put the three PDFs linked in that file in
`output/model-comparison/source/` under the listed filenames. Install
`pymupdf`, `pydantic`, `pyyaml`, `httpx`, `python-dotenv`, and `google-genai`
in a local Python environment.

From the repo root, run `python validation/compare_models.py` to verify the
source files, render the pages, and write the initial scorecard offline.
For live requests, set `GEMINI_API_KEY` or `DASHSCOPE_API_KEY` in the root
`.env` and verify that each account cannot bill past its free quota.
Run `python validation/compare_models.py --free-provider gemini --free-provider qwen`
with only the providers you have verified. Set `DASHSCOPE_BASE_URL` if the key
requires a regional workspace endpoint. Use `--pause` to adjust the delay
between requests to match the available quota.

For alternates, use `--alternate-provider groq` after confirming the Groq Free
plan, or use `--alternate-provider openrouter`. These options append to the
existing scorecard. Set `GROQ_API_KEY` or `OPENROUTER_API_KEY`, respectively.
The regular Groq run covers the two text cases. Use `--alternate-provider groq-drawings`
to add the three drawing cases with a two-image layout, shortened known text,
and a limited output. It is scored separately from the original drawing inputs.
OpenRouter uses a fixed `:free` vision model and a zero-price routing cap for
all five original cases.
For Cloudflare, use `--alternate-provider cloudflare` with
`CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` after verifying the
Workers Free plan. It runs the original cases on Gemma 4 26B.

For an explicitly approved paid Qwen run, pass
`--allow-paid-qwen --qwen-model qwen3.8-flash` instead of
`--free-provider qwen`. The runner sends at most one request per case.

The runner saves the scorecard, response details, and source-page renders under
`output/model-comparison/`. It reuses the sheet and fact prompts and schemas
from the pipeline. The drawings use the native PDF text layer for this
comparison. The two fact requests use page text, as the application does.
Gemini and Qwen 3.8 Flash apply the response schema natively. The Qwen3-VL
Flash JSON mode gets the schema in the system message. The runner validates
all responses locally. The scorecard reports
misses and unsupported values in labeled fields. Unlabeled drawing regions
still need manual review. The source values describe this bid package, with no
attempt to validate its design or correct discrepancies in the source.
