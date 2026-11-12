"""One way to call Gemini: retries, and a cache on disk so the same question is never paid for twice.

The key is read from FYP/.env and never printed; errors have it replaced with [key].
"""
import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "gemini-3.8-flash"
CACHE = ROOT / "cache" / "gemini"
WORKERS = int(os.environ.get("GEMINI_WORKERS", "16"))   # requests in flight at once


class Gemini:
    def __init__(self, model=MODEL, offline=False):
        """offline=True answers only from the cache and returns None for anything not cached."""
        self.model, self.offline, self.client, self.key = model, offline, None, ""
        self.misses = 0   # asks the cache could not answer: unanswered when offline, API calls when online
        CACHE.mkdir(parents=True, exist_ok=True)

    _lock = threading.Lock()

    def _connect(self):
        with self._lock:
            if self.client is not None:
                return
            from dotenv import load_dotenv
            from google import genai

            load_dotenv(ROOT / ".env")
            self.key = os.environ["GEMINI_API_KEY"]
            self.client = genai.Client(api_key=self.key)

    def map(self, fn, items, done=None):
        """fn(item) for every item, WORKERS at a time (calls are network-bound). Results in item order.
        done(n_finished, n_total) is called on the caller's thread after each one."""
        items = list(items)
        out = [None] * len(items)
        with ThreadPoolExecutor(max_workers=max(1, WORKERS)) as pool:
            futures = {pool.submit(fn, item): i for i, item in enumerate(items)}
            for n, f in enumerate(as_completed(futures), 1):
                out[futures[f]] = f.result()
                if done:
                    done(n, len(items))
        return out

    def ask(self, prompt, images=(), schema=None, label="", attempts=4, pause=2):
        """Ask about PNG images (Pixmaps or bytes). Returns a dict if a Pydantic schema is given, else text.

        A str in images is sent as text in that place, so several sheets can go in one call, each labeled.
        """
        from google.genai import types

        data = [image.encode() if isinstance(image, str) else image if isinstance(image, bytes) else image.tobytes("png")
                for image in images]
        texts = {n for n, image in enumerate(images) if isinstance(image, str)}
        digest = hashlib.sha256(self.model.encode() + prompt.encode() + b"".join(data)
                                + (json.dumps(schema.model_json_schema()).encode() if schema else b"")).hexdigest()[:24]
        path = CACHE / f"{digest}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["answer"]
        with self._lock:
            self.misses += 1
        if self.offline:
            return None
        self._connect()
        parts = [images[n] if n in texts else types.Part.from_bytes(data=d, mime_type="image/png")
                 for n, d in enumerate(data)] + [prompt]
        config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema) if schema else None
        for attempt in range(attempts):
            try:
                start = time.time()
                response = self.client.models.generate_content(model=self.model, contents=parts, config=config)
                answer = response.parsed.model_dump() if schema else response.text.strip()
                usage = response.usage_metadata
                print(f"  gemini {label}: {time.time() - start:.1f}s, tokens in {usage.prompt_token_count}, out {usage.candidates_token_count}")
                path.write_text(json.dumps({"model": self.model, "label": label, "answer": answer}, ensure_ascii=False), encoding="utf-8")
                time.sleep(pause)
                return answer
            except Exception as error:
                message = str(error).replace(self.key, "[key]") if self.key else str(error)
                print(f"  gemini {label} attempt {attempt + 1}:", message[:140])
                if message.startswith("402") or "credits are depleted" in message:
                    print("  gemini: out of credit, answering only from the cache from now on")
                    self.offline = True
                    return None
                time.sleep(10 * (attempt + 1))
        return None
