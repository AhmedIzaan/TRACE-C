"""Security headers and a limit on changes per minute (T10.6, M1, M6). The checklist, with what is done and what is not, is `docs/SECURITY.md`.

**Headers** on every API answer: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Permissions-Policy` with nothing granted, `Cross-Origin-Resource-Policy:
same-site`, and for the JSON, PDF and ZIP the API sends: `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (not on the interactive docs, which need scripts), and `Strict-Transport-Security`
when cookies are Secure (https). Answers that carry a person's data are not cached (`Cache-Control: no-store` unless the route set its own).

**Rate limit**: every unsafe request (POST, PUT, PATCH, DELETE) counts against the logged-in session, or the client address without one; over `WRITES_PER_MINUTE` (default 300) in a minute it is refused
with 429 and `Retry-After`. A person typing in a form or uploading files stays far below it; a script hammering a route does not. Reads are not limited here (the public pages have their own limit,
`PUBLIC_RATE_PER_MINUTE`; logins and signups have theirs in `auth.py`). If Redis is down the limit is skipped rather than blocking everyone (fail open), and that is logged.
"""
import hashlib
import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from . import auth, config

log = logging.getLogger("security")

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Resource-Policy": "same-site",
}
DOCS = ("/docs", "/redoc", "/openapi.json")
UNSAFE = ("POST", "PUT", "PATCH", "DELETE")


async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for k, v in HEADERS.items():
        response.headers.setdefault(k, v)
    if not request.url.path.startswith(DOCS):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if config.COOKIE_SECURE:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.method == "GET" and request.url.path not in ("/health",) and "Cache-Control" not in response.headers and not request.url.path.startswith(("/public",)):
        response.headers["Cache-Control"] = "no-store"
    return response


def _who(request):
    token = request.cookies.get(auth.COOKIE)
    if token:
        return "s:" + hashlib.sha256(token.encode()).hexdigest()[:24]
    return "ip:" + (request.client.host if request.client else "unknown")


async def write_limit(request: Request, call_next):
    if request.method in UNSAFE and config.WRITES_PER_MINUTE > 0:
        key = f"writes:{_who(request)}"
        try:
            pipe = auth.redis().pipeline()
            pipe.incr(key)
            pipe.expire(key, 60, nx=True)
            count, _ = pipe.execute()
            if int(count) > config.WRITES_PER_MINUTE:
                return JSONResponse({"detail": "Too many changes in a minute. Wait a moment and try again."}, status_code=429, headers={"Retry-After": "60"})
        except Exception:
            log.warning("the write limit could not reach Redis: not applied")
    return await call_next(request)
