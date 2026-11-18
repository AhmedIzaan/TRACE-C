"""Log in to the dev API as the seeded demo county admin, for scripts (score_*.py, upload_package.py, ...).

    from devlogin import headers, get_json
    urllib.request.urlopen(urllib.request.Request(url, headers=headers(api)))      # or requests.get(url, headers=headers(api))

The email and password are DEV_ADMIN_EMAIL / DEV_ADMIN_PASSWORD from the environment, else from backend/dev.env (dev values;
`python scripts/seed_dev.py` creates the account). The headers carry the session cookie, `X-Jurisdiction` (env
DEV_JURISDICTION, default `demo`) and an `Origin` (the API refuses a cookie without one).
"""
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("API", "http://localhost:8002")
ORIGIN = "http://localhost:3001"
_cache = {}


def _dev_env():
    values = {}
    try:
        for line in (ROOT / "backend" / "dev.env").read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    except OSError:
        pass
    return values


def credentials():
    env = _dev_env()
    email = os.environ.get("DEV_ADMIN_EMAIL") or env.get("DEV_ADMIN_EMAIL")
    password = os.environ.get("DEV_ADMIN_PASSWORD") or env.get("DEV_ADMIN_PASSWORD")
    if not (email and password):
        raise SystemExit("Set DEV_ADMIN_EMAIL and DEV_ADMIN_PASSWORD (backend/dev.env) and run scripts/seed_dev.py")
    return email, password


def headers(api=API):
    """Headers for a logged-in request to `api` (logs in once per process)."""
    if api not in _cache:
        email, password = credentials()
        request = urllib.request.Request(f"{api}/auth/login", data=json.dumps({"email": email, "password": password}).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request) as reply:
            cookie = reply.headers["Set-Cookie"].split(";")[0]
        _cache[api] = {"Cookie": cookie, "Origin": ORIGIN, "X-Jurisdiction": os.environ.get("DEV_JURISDICTION", "demo")}
    return dict(_cache[api])


def get_json(api, path):
    with urllib.request.urlopen(urllib.request.Request(f"{api}{path}", headers=headers(api))) as reply:
        return json.load(reply)
