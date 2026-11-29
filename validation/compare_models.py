"""Run the five Butterfield benchmark requests outside the application."""

import argparse
import base64
from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlparse

import httpx
import pymupdf
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import fact_read, ingest, sheet_read  # noqa: E402

LABELS = ROOT / "validation/model_comparison/butterfield.json"
DEFAULT_OUTPUT = ROOT / "output/model-comparison"
# Standard USD / million input and output tokens, reference date 2026-11-28.
MODELS = (
    ("gemini", "gemini-3.8-flash", 0.75, 3.75),
    ("gemini", "gemini-3.5-flash-lite", 0.30, 2.50),
    ("qwen", "qwen3-vl-flash", None, None),
)
KEYS = {"gemini": "GEMINI_API_KEY", "qwen": "DASHSCOPE_API_KEY"}
ALTERNATES = {
    "groq": ("GROQ_API_KEY", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1"),
    "groq-drawings": ("GROQ_API_KEY", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1"),
    "openrouter": ("OPENROUTER_API_KEY", "nvidia/nemotron-3.5-super-vl:free", "https://openrouter.ai/api/v1"),
    "cloudflare": ("CLOUDFLARE_API_TOKEN", "@cf/google/gemma-4-26b-a4b-it", "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"),
}


@dataclass
class Case:
    label: dict
    prompt: str
    items: list
    schema: type
    unit: dict | None = None
    source_points: dict | None = None


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_cases(labels, sources, output):
    cases = []
    for name, source in labels["sources"].items():
        path = sources / source["filename"]
        with path.open("rb") as pdf:
            if hashlib.file_digest(pdf, "sha256").hexdigest() != source["sha256"]:
                raise ValueError(f"Source PDF differs from the labeled edition: {path.name}")
    for label in labels["cases"]:
        with pymupdf.open(sources / labels["sources"][label["source"]]["filename"]) as pdf:
            page = pdf[label["page"] - 1]
            # The reference pages have native text. Use the same parser as the worker.
            parsed = ingest.read_page(page, ocr=False)
            blocks = parsed["blocks"]
            lines = [line for block in blocks for line in block["lines"]]
            if label["kind"] == "sheet":
                dims = {"width": page.rect.width, "height": page.rect.height}
                whole, *quarters = sheet_read.images(page)
                (output / f'{label["id"]}.png').write_bytes(whole)
                known = "TEXT ALREADY KNOWN:\n" + sheet_read.known_text(dims, lines)
                points = {}
                for field in label["fields"]:
                    matches = page.search_for(field["anchor"])
                    if not matches:
                        raise ValueError(f'Source anchor missing: {label["id"]} / {field["field"]}')
                    points[field["field"]] = []
                    for match in matches:
                        rect = match * page.rotation_matrix
                        x = (rect.x0 + rect.x1) * 500 / page.rect.width
                        y = (rect.y0 + rect.y1) * 500 / page.rect.height
                        if field["field"] == "plan_region":
                            if 650 <= y <= 690:
                                points[field["field"]].append((x, y))
                        elif x >= 930 and y >= 840:
                            points[field["field"]].append((x, y))
                    if not points[field["field"]]:
                        raise ValueError(f'Source anchor outside its expected area: {label["id"]} / {field["field"]}')
                cases.append(Case(label, sheet_read.PROMPT, [whole, *quarters, known],
                                  sheet_read.SheetRead, source_points=points))
            else:
                page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(output / f'{label["id"]}.png')
                unit, = fact_read.report_units(
                    [{"id": label["id"], "number": label["page"], "blocks": blocks}], [], label["id"] + "-"
                )
                for field in label["fields"]:
                    if field.get("anchor") and not fact_read.locate(field["anchor"], unit["lines"]):
                        raise ValueError(f'Source anchor missing: {label["id"]} / {field["field"]}')
                cases.append(Case(label, fact_read.PROMPT.format(topics=fact_read._topics()),
                                  [fact_read._render([unit])], fact_read.FactsRead, unit=unit))
    return cases


def gemini_ask(model, key, case, thinking_level=None):
    from google import genai
    from google.genai import types

    parts = [types.Part.from_bytes(data=item, mime_type="image/png")
             if isinstance(item, bytes) else item for item in case.items]
    # Disable SDK retries so the harness stops at the first transport or quota failure.
    options = types.HttpOptions(timeout=180_000, retry_options=types.HttpRetryOptions(attempts=1))
    config = types.GenerateContentConfig(
        response_mime_type="application/json", response_schema=case.schema,
        thinking_config=types.ThinkingConfig(thinking_level=thinking_level) if thinking_level else None,
    )
    with genai.Client(api_key=key, http_options=options) as client:
        response = client.models.generate_content(
            model=model, contents=parts + [case.prompt], config=config,
        )
    usage = response.usage_metadata
    return response.text or "", (
        usage.prompt_token_count if usage else None,
        ((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)) if usage else None,
    )


def strict_objects(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            schema["additionalProperties"] = False
        for value in schema.values():
            strict_objects(value)
    elif isinstance(schema, list):
        for value in schema:
            strict_objects(value)


def groq_drawing_case(case, output):
    whole, *quarters, known = case.items
    # Preserve all four crops in one second image. The first image still defines
    # the same coordinate frame as the normal TRACE-C drawing prompt.
    with pymupdf.open() as grid:
        page = grid.new_page(width=2304, height=2304)
        for index, image in enumerate(quarters):
            x, y = (index % 2) * 1152, (index // 2) * 1152
            page.insert_image(pymupdf.Rect(x, y, x + 1152, y + 1152), stream=image)
        contact = page.get_pixmap().tobytes("jpeg", jpg_quality=86)
    full = pymupdf.Pixmap(whole).tobytes("jpeg", jpg_quality=88)
    name = case.label["id"]
    (output / f"groq-{name}-whole.jpg").write_bytes(full)
    (output / f"groq-{name}-quarters.jpg").write_bytes(contact)
    prompt = case.prompt.replace(
        "Images 2-5 are its top-left, top-right, bottom-left and bottom-right quarters\n"
        "(they overlap a little), for reading small text.",
        "Image 2 is a two-by-two grid of overlapping crops in reading order.",
    )
    prompt += ("\nFor this compact trial, prioritize the title block and the main views. "
               "Use a one-sentence summary, include at most 8 regions and 8 references, "
               "and include at most 8 pieces of missing text. Keep regional descriptions short.")
    known = known[:1800].rsplit("\n", 1)[0] if len(known) > 1800 else known
    return replace(case, prompt=prompt, items=[full, contact, known])


def chat_ask(provider, model, key, case, base_url):
    content = [{"type": "text", "text": item} if isinstance(item, str) else
               {"type": "image_url", "image_url": {
                   "url": ("data:image/jpeg;base64," if item.startswith(b"\xff\xd8") else "data:image/png;base64,")
                   + base64.b64encode(item).decode("ascii")}}
               for item in case.items]
    content.append({"type": "text", "text": case.prompt})
    schema = case.schema.model_json_schema()
    messages = [{"role": "user", "content": content}]
    options = {"enable_thinking": False} if provider == "qwen" else {}
    if provider in ALTERNATES or model in {"qwen3.7-flash", "qwen3.8-flash"}:
        strict_objects(schema)
        response_format = {"type": "json_schema", "json_schema": {
            "name": case.schema.__name__, "strict": True, "schema": schema,
        }}
    else:
        response_format = {"type": "json_object"}
        messages.insert(0, {"role": "system", "content": "Return JSON matching this schema: " + json.dumps(schema)})
    if provider in {"groq", "groq-drawings"}:
        # Leave room for the fact prompt under the Free plan's token rate limit.
        options["max_completion_tokens"] = 2048
    if provider == "groq-drawings":
        options["reasoning_effort"] = "none"
    if provider == "openrouter":
        options["provider"] = {"max_price": {"prompt": 0, "completion": 0, "request": 0},
                               "require_parameters": True}
    response = httpx.post(
        base_url.rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {key}"}, timeout=180,
        json={"model": model, "temperature": 0, "response_format": response_format,
              "messages": messages, **options},
    )
    response.raise_for_status()
    payload = response.json()
    usage = payload.get("usage") or {}
    return payload["choices"][0]["message"]["content"] or "", (
        usage.get("prompt_tokens"), usage.get("completion_tokens")
    )


def matches(value, expected):
    def canonical(text):
        return " ".join(str(text or "").casefold().replace(",", "").split())

    return canonical(value) == canonical(expected)


def contains(box, points):
    if len(box) != 4:
        return False
    y0, x0, y1, x1 = box
    return (0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000
            and any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in points))


def assess_sheet(case, answer, label):
    if label["field"] == "plan_region":
        regions = [r for r in answer["regions"] if r["kind"] == "view"
                   and any(matches(r["title"], title) for title in label["expected"])]
        located = any(contains(r["box"], case.source_points[label["field"]]) for r in regions)
        return ("correct" if located else "wrong location") if regions else "missed"
    value = answer["title_block"][label["field"]]
    if value is None or value == "":
        return "missed"
    if not any(matches(value, expected) for expected in label["expected"]):
        return "wrong value"
    located = any(r["kind"] == "title_block" and contains(r["box"], case.source_points[label["field"]])
                  for r in answer["regions"])
    return "correct" if located else "wrong location"


def fact_quote(case, fact):
    if fact["unit_id"] != case.unit["id"] or not fact_read.norm(fact["quote"]):
        return None
    value = re.sub(r"(?<=\d),(?=\d)", "", fact["value"].strip())
    quote = re.sub(r"(?<=\d),(?=\d)", "", fact["quote"])
    suffix = r"(?![\d.])" if fact_read.number(value) is not None else r"(?!\w)"
    if not value or not re.search(rf"(?<![\w.]){re.escape(value)}{suffix}", quote, re.I):
        return None
    return fact_read.locate(fact["quote"], case.unit["lines"])


def assess_fact(case, answer, label):
    facts = [f for f in answer["facts"] if f["topic"] == label["field"]]
    if label.get("absent"):
        return "invented" if facts else "correct"
    if not facts:
        return "missed"
    for fact in facts:
        if not any(matches(fact["value"], value) for value in label["expected"]):
            continue
        if "units" in label and not any(matches(fact["unit"], unit) for unit in label["units"]):
            continue
        qualifier = fact_read.norm(fact["condition"])
        if not all(fact_read.norm(term) in qualifier for term in label.get("qualifiers", [])):
            continue
        quote = fact_quote(case, fact)
        anchor = fact_read.locate(label["anchor"], case.unit["lines"])
        if quote and anchor and pymupdf.Rect(quote).intersects(pymupdf.Rect(anchor)):
            return "correct"
    if not any(any(matches(f["value"], v) for v in label["expected"]) for f in facts):
        return "wrong value"
    candidates = [f for f in facts if any(matches(f["value"], v) for v in label["expected"])]
    if "units" in label:
        candidates = [f for f in candidates if any(matches(f["unit"], unit) for unit in label["units"])]
        if not candidates:
            return "wrong unit"
    if label.get("qualifiers") and not any(
        all(fact_read.norm(term) in fact_read.norm(f["condition"]) for term in label["qualifiers"])
        for f in candidates
    ):
        return "wrong qualifier"
    return "wrong location"


def score(case, answer):
    assess = assess_sheet if case.unit is None else assess_fact
    fields = [{"field": label["field"], "critical": label.get("critical", False),
               "absent": label.get("absent", False), "result": assess(case, answer, label)}
              for label in case.label["fields"]]
    # Additional grounded facts can be legitimate on a partly labeled page.
    ungrounded = [] if case.unit is None else [
        {"topic": f["topic"], "value": f["value"]} for f in answer["facts"] if not fact_quote(case, f)
    ]
    return fields, ungrounded


def run_cases(provider, model, cases, key, qwen_url, rates, pause, thinking_level=None):
    rows = []
    for case in cases:
        started = time.monotonic()
        row = {"case": case.label["id"]}
        rows.append(row)
        try:
            raw, (tokens_in, tokens_out) = (gemini_ask(model, key, case, thinking_level) if provider == "gemini"
                                          else chat_ask(provider, model, key, case, qwen_url))
        except Exception as error:
            message = str(error)
            if isinstance(error, httpx.HTTPStatusError):
                try:
                    detail = error.response.json()
                    detail = detail.get("error", detail) if isinstance(detail, dict) else {}
                    if isinstance(detail, dict):
                        code, reason = detail.get("code"), detail.get("message")
                        if code or reason:
                            message = f"HTTP {error.response.status_code}: {code or ''} {reason or ''}"
                except ValueError:
                    pass
            message = message.replace(key, "[redacted]")
            row.update(status="request failed", error=f"{type(error).__name__}: {message[:400]}",
                       seconds=round(time.monotonic() - started, 3))
            print(f'{model} {row["case"]}: request failed ({type(error).__name__})', flush=True)
            if provider == "gemini" and (getattr(error, "code", None) == 504
                                          or isinstance(error, httpx.TimeoutException)):
                continue
            break
        row.update(seconds=round(time.monotonic() - started, 3),
                   tokens_in=tokens_in, tokens_out=tokens_out, raw=raw)
        if None not in (tokens_in, tokens_out, *rates):
            in_rate, out_rate = rates
            if model == "qwen3.7-flash":
                if tokens_in > 256_000:
                    in_rate, out_rate = 0.165, 0.660
                elif tokens_in > 32_000:
                    in_rate, out_rate = 0.083, 0.330
            row["estimated_paid_usd"] = (tokens_in * in_rate + tokens_out * out_rate) / 1_000_000
        try:
            answer = json.loads(raw)
        except ValueError:
            row.update(status="invalid JSON", json_valid=False, schema_valid=False)
        else:
            row["json_valid"] = True
            try:
                answer = case.schema.model_validate(answer, strict=True).model_dump()
            except ValueError as error:
                row.update(status="invalid schema", schema_valid=False, error=str(error)[:400])
            else:
                fields, ungrounded = score(case, answer)
                row.update(status="scored", schema_valid=True, fields=fields, ungrounded=ungrounded)
        print(f'{model} {row["case"]}: {row["status"]} ({row["seconds"]:.1f}s)', flush=True)
        if pause and case is not cases[-1]:
            time.sleep(pause)
    return rows


def summarize(result, baseline):
    rows = result.get("rows", [])
    fields = [f for r in rows for f in r.get("fields", [])]
    correct = sum(f["result"] == "correct" and not f["absent"] for f in fields)
    critical = {(r["case"], f["field"]): f["result"]
                for r in rows for f in r.get("fields", []) if f["critical"]}
    complete = len(rows) == result["case_count"] and all(r["status"] == "scored" for r in rows)
    baseline_rows = baseline.get("rows", [])
    baseline_complete = (len(baseline_rows) == baseline["case_count"]
                         and all(r["status"] == "scored" for r in baseline_rows))
    passed_baseline = {(r["case"], f["field"]) for r in baseline_rows for f in r.get("fields", [])
                       if f["critical"] and f["result"] == "correct"}
    rate_rows = [r["estimated_paid_usd"] for r in rows if "estimated_paid_usd" in r]
    cost_per_correct = sum(rate_rows) / correct if correct and len(rate_rows) == len(rows) else None
    no_false_critical = all(status in {"missed", "correct"} for status in critical.values())
    ungrounded = sum(len(r.get("ungrounded", [])) for r in rows)
    eligible = (complete and baseline_complete and no_false_critical and not ungrounded
                and all(critical.get(field) == "correct" for field in passed_baseline))
    return dict(correct=correct, labeled_present=sum(not f["absent"] for f in fields),
                complete=complete, baseline_complete=baseline_complete, ungrounded=ungrounded, eligible=eligible,
                estimated_paid_usd=sum(rate_rows) if rows and len(rate_rows) == len(rows) else None,
                estimated_usd_per_correct=cost_per_correct)


def scorecard(results, labels, path):
    lines = [
        "# Butterfield Fire Station model comparison", "",
        "Estimated paid rates are reference prices, not charges. Correct counts omit absent-field checks.",
        "Unlabeled drawing regions are not exhaustively graded. Fact evidence is checked against source text.",
        "", "| Model | Status | JSON / schema | Correct fields | Ungrounded facts | Total request seconds | Est. USD | USD per correct field | Larger trial |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for result in results:
        summary = summarize(result, results[0])
        result["summary"] = summary
        rows = result["rows"]
        fields = f'{summary["correct"]}/{summary["labeled_present"]}' if summary["labeled_present"] else "—"
        has_response = any("json_valid" in r for r in rows)
        valid = (f'{sum(r.get("json_valid", False) for r in rows)}/{sum(r.get("schema_valid", False) for r in rows)}'
                 if has_response else "—")
        cost = summary["estimated_usd_per_correct"]
        total = summary["estimated_paid_usd"]
        latency = f'{sum(r.get("seconds", 0) for r in rows):.2f}' if rows else "—"
        baseline_cost = results[0]["summary"]["estimated_usd_per_correct"]
        if not summary["complete"] or not summary["baseline_complete"]:
            advance = "Unverified"
        elif not summary["eligible"]:
            advance = "No"
        elif cost is None or baseline_cost is None:
            advance = "Cost unverified"
        else:
            advance = "Eligible" if cost < baseline_cost else "No cost improvement"
        if result is results[0]:
            advance = "Baseline"
        lines.append(f'| {result["model"]} | {result["status"]} | {valid} | {fields} | '
                     f'{summary["ungrounded"] if summary["labeled_present"] else "—"} | {latency} | '
                     f'{f"${total:.6f}" if total is not None else "—"} | '
                     f'{f"${cost:.6f}" if cost is not None else "—"} | {advance} |')
    lines.extend(["", "## Source documents", ""])
    for source in labels["sources"].values():
        lines.append(f'- [{source["filename"]}]({source["url"]})')
    for result in results:
        if not result["rows"]:
            continue
        lines.extend(["", f'## {result["model"]}', ""])
        if result.get("thinking_level"):
            lines.append(f'Thinking level: {result["thinking_level"]}.')
            lines.append("")
        for row in result.get("previous_attempts", []):
            lines.append(f'- Earlier attempt on {row["case"]} — {row["status"]} after {row["seconds"]:.1f}s.')
        for row in result["rows"]:
            fields = ", ".join(f'{f["field"]} ({f["result"]})' for f in row.get("fields", []))
            detail = fields or row.get("error")
            lines.append(f'- {row["case"]} — {row["status"]}' + (f'. {detail}' if detail else "."))
    if len(results) >= 2 and results[1]["model"] == MODELS[1][1]:
        flash, lite = ({r["case"]: r for r in result["rows"] if r["status"] == "scored"}
                       for result in results[:2])
        if flash.keys() & lite.keys():
            lines.extend(["", "## Matched Gemini cases", "",
                          "| Case | Gemini 3.8 Flash | Gemini 3.5 Flash-Lite |", "| --- | --- | --- |"])
            for case in sorted(flash.keys() & lite.keys()):
                cells = []
                for row in (flash[case], lite[case]):
                    present = [f for f in row["fields"] if not f["absent"]]
                    correct = sum(f["result"] == "correct" for f in present)
                    cells.append(f'{correct}/{len(present)} in {row["seconds"]:.1f}s')
                lines.append("| " + case + " | " + " | ".join(cells) + " |")
        lines.extend(["", "## Gemini-first routing on the recorded responses", "",
                      "| Case | Selected model | Reason |", "| --- | --- | --- |"])
        selected_rows = []
        for case in labels["cases"]:
            name = case["id"]
            priority = [results[0]["model"], results[1]["model"]]
            if case["kind"] == "facts":
                priority.append(ALTERNATES["groq"][1])
            priority.extend([ALTERNATES["openrouter"][1], ALTERNATES["cloudflare"][1]])
            available = {result["model"]: row for result in results for row in result["rows"]
                         if row["case"] == name and row["status"] == "scored"}
            selected = next((model for model in priority if model in available), None)
            reason = ("Primary Gemini response" if selected == priority[0] else
                      "Gemini fallback" if selected == priority[1] else
                      "Alternate provider" if selected else "No schema-valid response recorded")
            lines.append(f'| {name} | {selected or "—"} | {reason} |')
            if selected:
                selected_rows.append(available[selected])
        selected_fields = [field for row in selected_rows for field in row["fields"] if not field["absent"]]
        correct = sum(field["result"] == "correct" for field in selected_fields)
        lines.extend(["", f'Usable responses on {len(selected_rows)}/{len(labels["cases"])} cases. '
                          f'{correct}/{len(selected_fields)} present fields correct across the selected responses. '
                          'This replays saved responses and does not measure fallback latency.'])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=DEFAULT_OUTPUT / "source")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--free-provider", action="append", choices=KEYS, default=[],
                        help="Confirm a provider account with a free-only limit and enable its live requests")
    parser.add_argument("--allow-paid-qwen", action="store_true",
                        help="Permit up to one live Qwen request per benchmark case")
    parser.add_argument("--qwen-model", choices=("qwen3-vl-flash", "qwen3.7-flash", "qwen3.8-flash"),
                        default="qwen3-vl-flash")
    parser.add_argument("--resume-gemini-38-low", action="store_true",
                        help="Retry an incomplete Gemini 3.8 result with low thinking and preserve other models")
    parser.add_argument("--alternate-provider", action="append", choices=ALTERNATES, default=[],
                        help="Add a provider to the existing scorecard; confirm Free plans for Groq and Cloudflare")
    parser.add_argument("--pause", type=float, default=15, help="Seconds between live requests")
    args = parser.parse_args()
    if args.pause < 0:
        parser.error("--pause must be nonnegative")
    if args.resume_gemini_38_low and (set(args.free_provider) != {"gemini"} or args.allow_paid_qwen):
        parser.error("--resume-gemini-38-low requires --free-provider gemini and runs only Gemini 3.8 Flash")
    if args.alternate_provider and (args.free_provider or args.allow_paid_qwen or args.resume_gemini_38_low):
        parser.error("--alternate-provider is a separate run that preserves existing model results")
    env = {**dotenv_values(ROOT / ".env"), **os.environ}
    url = env.get("DASHSCOPE_BASE_URL") or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    parsed = urlparse(url)
    qwen_enabled = "qwen" in args.free_provider or args.allow_paid_qwen
    if qwen_enabled and (parsed.scheme != "https" or not parsed.hostname
            or not parsed.hostname.endswith(".aliyuncs.com") or parsed.username or parsed.query or parsed.fragment):
        parser.error("DASHSCOPE_BASE_URL must be an Alibaba Cloud HTTPS endpoint")
    # Global and US/EU reference prices differ. Estimate only for known endpoints.
    standard_qwen_rates = {
        "qwen3-vl-flash": (0.022, 0.215),
        "qwen3.7-flash": (0.028, 0.110),
        "qwen3.8-flash": (0.113, 0.382),
    }
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    cases = load_cases(labels, args.sources, args.output)
    results = []
    if args.alternate_provider:
        result_path = args.output / "results.json"
        if not result_path.is_file():
            parser.error("An existing comparison is required to append alternate providers")
        results = json.loads(result_path.read_text(encoding="utf-8"))
        for provider in dict.fromkeys(args.alternate_provider):
            key_name, model, base_url = ALTERNATES[provider]
            key = (env.get(key_name) or (env.get("CLOUDFARE_API_TOKEN") if provider == "cloudflare" else "") or "").strip()
            missing = key_name if not key else None
            if provider == "cloudflare":
                account = (env.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
                if not re.fullmatch(r"[a-fA-F0-9]{32}", account):
                    missing = "valid CLOUDFLARE_ACCOUNT_ID"
                base_url = base_url.format(account=account)
            label = model + " (adapted drawings)" if provider == "groq-drawings" else model
            if any(r["model"] == label and r["rows"] for r in results):
                continue
            selected = [case for case in cases if case.unit is not None] if provider == "groq" else cases
            if provider == "groq-drawings":
                selected = [groq_drawing_case(case, args.output) for case in cases if case.unit is None]
            pause = max(62, args.pause) if provider == "groq-drawings" else args.pause
            rows = (run_cases(provider, model, selected, key, base_url, (None, None), pause)
                    if not missing else [])
            status = run_status(rows, len(selected))
            if missing:
                status = f"Blocked — {missing} missing"
            elif provider == "groq" and status == "Scored":
                status = "Scored (two text cases)"
            elif provider == "groq-drawings" and status == "Scored":
                status = "Scored (two-image layout)"
            results = [r for r in results if r["model"] != label]
            results.append(dict(model=label, status=status, case_count=len(cases), rows=rows))
            scorecard(results, labels, args.output / "scorecard.md")
            write_json(result_path, results)
        print(args.output / "scorecard.md")
        return
    if args.resume_gemini_38_low:
        results = json.loads((args.output / "results.json").read_text(encoding="utf-8"))
        baseline = results[0]
        if baseline["model"] != MODELS[0][1] or baseline["status"] == "Scored":
            parser.error("Expected an incomplete Gemini 3.8 Flash baseline")
        key = (env.get(KEYS["gemini"]) or "").strip()
        if not key:
            parser.error("GEMINI_API_KEY missing")
        baseline["previous_attempts"] = baseline.get("previous_attempts", []) + baseline["rows"]
        baseline["thinking_level"] = "low"
        baseline["rows"] = run_cases("gemini", baseline["model"], cases, key, url,
                                    MODELS[0][2:], args.pause, thinking_level="low")
        baseline["status"] = run_status(baseline["rows"], len(cases))
        scorecard(results, labels, args.output / "scorecard.md")
        write_json(args.output / "results.json", results)
        print(args.output / "scorecard.md")
        return
    for provider, model, in_rate, out_rate in MODELS:
        if provider == "qwen":
            model = args.qwen_model
            if (parsed.hostname == "dashscope-intl.aliyuncs.com"
                    or (parsed.hostname or "").endswith(".ap-southeast-1.maas.aliyuncs.com")):
                in_rate, out_rate = standard_qwen_rates[model]
        key = (env.get(KEYS[provider]) or "").strip()
        result = dict(model=model, case_count=len(cases), rows=[])
        if not key:
            result["status"] = f"Blocked — {KEYS[provider]} missing"
        elif provider not in args.free_provider and not (provider == "qwen" and args.allow_paid_qwen):
            result["status"] = "Blocked — free-only quota unconfirmed"
        else:
            result["rows"] = run_cases(provider, model, cases, key, url, (in_rate, out_rate), args.pause)
            result["status"] = run_status(result["rows"], len(cases))
        results.append(result)
        scorecard(results, labels, args.output / "scorecard.md")
        write_json(args.output / "results.json", results)
    print(args.output / "scorecard.md")


def run_status(rows, count):
    return ("Scored" if len(rows) == count and all(row["status"] == "scored" for row in rows)
            else "Incomplete — see case results")


if __name__ == "__main__":
    main()
