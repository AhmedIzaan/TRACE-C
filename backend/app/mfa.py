"""Two-factor sign-in for platform roots (T1.8). Our own staff accounts open `/platform` and, under a county's support grant, county
data, so a stolen password alone must not be enough. County roles are not asked for a second factor (not offered yet).

TOTP as in RFC 6238 (`pyotp`: 6 digits, 30 s steps, SHA-1, what every authenticator app does). One accepted code works once: the
newest accepted step is stored (`user_mfa.last_step`) and only a later step is taken, so a code seen over a shoulder cannot be
replayed. A code from the step before or after the current one is accepted (clock drift).

Enrolment, by a logged-in root: `POST /auth/mfa/setup` -> secret and `otpauth://` URI (shown as text; a QR code can be drawn from the
URI); `POST /auth/mfa/confirm {code}` -> turns it on, marks this session verified and returns 10 one-time recovery codes. The secret
is stored encrypted (Fernet, `MFA_SECRET_KEY`) and never returned again; the recovery codes are stored only as sha256 hashes and shown
once. Each later login: `POST /auth/mfa/verify {code}` or `{recovery_code}` sets `sessions.mfa_at`. Until then a root session gets 403
`mfa_required` (or `mfa_setup_required` when not enrolled) on every `/platform/*` route and on every county route (`main.access`),
and the same under a support grant. Turning it off is not an API: `scripts/make_root.py --reset-mfa <email>` as the database owner.

Wrong codes are limited like passwords: 5 failures per account and 20 per address in 15 minutes give 429 (Redis keys `mfa_fail:*`;
503 when Redis is down). Events in the platform audit log: `mfa.enrolled`, `mfa.verified`, `mfa.failed`, `mfa.recovery_used`
(`mfa.reset` is written by the script).
"""
import hashlib
import hmac
import logging
import re
import secrets

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text

from . import audit, auth, config
from .models import MfaRecoveryCode, UserMfa, now

log = logging.getLogger("mfa")

router = auth.router           # the routes are /auth/mfa/*: part of the /auth router, imported by app/main.py before it is included

STEP = 30                  # seconds per TOTP step
DRIFT = 1                  # steps either side of the current one that still count
RECOVERY_CODES = 10
FAILURES_PER_USER = 5
FAILURES_PER_IP = 20
WINDOW = 15 * 60           # seconds
_DIGITS = re.compile(r"\d{6}")
_RECOVERY = re.compile(r"[0-9a-f]{16}")


# ---------- secret and codes ----------

def _fernet():
    if not config.MFA_SECRET_KEY:
        log.error("MFA_SECRET_KEY is not set")
        raise HTTPException(503, "Two-factor sign-in is not configured.")
    try:
        return Fernet(config.MFA_SECRET_KEY.encode())
    except ValueError:
        log.error("MFA_SECRET_KEY is not a valid Fernet key")
        raise HTTPException(503, "Two-factor sign-in is not configured.")


def encrypt(secret):
    return _fernet().encrypt(secret.encode()).decode()


def decrypt(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        log.error("a stored TOTP secret could not be decrypted (wrong MFA_SECRET_KEY?)")
        raise HTTPException(503, "Two-factor sign-in is not configured.")


def new_secret():
    return pyotp.random_base32()


def uri(secret, email):
    return pyotp.TOTP(secret, interval=STEP).provisioning_uri(name=email, issuer_name=config.MFA_ISSUER)


def code_for(secret, step):
    """The 6-digit code of one step (used by tests and the dev seed to compute codes)."""
    return pyotp.TOTP(secret, interval=STEP).generate_otp(step)


def current_step(at=None):
    return int((now().timestamp() if at is None else at) // STEP)


def _clean(value):
    return re.sub(r"[\s-]", "", (value or "")).lower()


def recovery_hash(code):
    return hashlib.sha256(_clean(code).encode()).hexdigest()


def new_recovery_codes():
    """10 codes like `a1b2-c3d4-e5f6-0718` (64 random bits each)."""
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = secrets.token_hex(8)
        codes.append("-".join(raw[i:i + 4] for i in range(0, 16, 4)))
    return codes


def accept_totp(session, user_id, secret, code):
    """True when `code` is the code of the current step or one next to it, and a later step than any accepted before. The step is
    stored in one statement, so two requests with the same code cannot both pass."""
    code = _clean(code)
    if not _DIGITS.fullmatch(code):
        return False
    current = current_step()
    matched = [s for s in range(current - DRIFT, current + DRIFT + 1) if hmac.compare_digest(code_for(secret, s), code)]
    if not matched:
        return False
    step = max(matched)
    done = session.execute(text("UPDATE user_mfa SET last_step = :s WHERE user_id = :u AND last_step < :s"), {"s": step, "u": user_id})
    return done.rowcount == 1


# ---------- wrong-code limiter (Redis) ----------

def _keys(user_id, ip):
    return f"mfa_fail:user:{user_id}", f"mfa_fail:ip:{ip}"


def check_allowed(user_id, ip):
    """429 when this account has had 5, or this address 20, wrong codes in the last 15 minutes; 503 without Redis."""
    user_key, ip_key = _keys(user_id, ip)
    try:
        counts = auth.redis().mget(user_key, ip_key)
        if int(counts[0] or 0) >= FAILURES_PER_USER or int(counts[1] or 0) >= FAILURES_PER_IP:
            raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.",
                                headers={"Retry-After": str(max(auth.redis().ttl(user_key), auth.redis().ttl(ip_key), 1))})
    except HTTPException:
        raise
    except Exception:
        log.exception("mfa limiter unavailable")
        raise HTTPException(503, "Two-factor sign-in is temporarily unavailable.")


def record_failure(user_id, ip):
    try:
        pipe = auth.redis().pipeline()
        for key in _keys(user_id, ip):
            pipe.incr(key)
            pipe.expire(key, WINDOW, nx=True)
        pipe.execute()
    except Exception:
        log.exception("mfa limiter unavailable")


def clear_failures(user_id):
    try:
        auth.redis().delete(_keys(user_id, "-")[0])
    except Exception:
        log.exception("mfa limiter unavailable")


# ---------- routes ----------

class CodeIn(BaseModel):
    code: str


class VerifyIn(BaseModel):
    code: str | None = None
    recovery_code: str | None = None


def root_session(request: Request, session=Depends(auth.db)):
    """(user, session row) of a logged-in platform root: 401 without a session, 404 for anyone else (the second factor is not offered
    to county roles)."""
    user, row = auth.session_user(session, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Not logged in")
    if not user.is_platform_root:
        raise HTTPException(404, "Not found")
    return user, row


def _wrong(session, user, ip, method, stage):
    session.rollback()
    record_failure(user.id, ip)
    audit.log("mfa.failed", actor=user.id, ip=ip, payload={"method": method, "stage": stage})
    raise HTTPException(400, "That code is not right.")


@router.post("/mfa/setup")
def setup(request: Request, found=Depends(root_session), session=Depends(auth.db)):
    """Start enrolment: a new secret (replacing an unconfirmed one) and its `otpauth://` URI. Not available once the second factor is on."""
    user, _ = found
    mfa = session.get(UserMfa, user.id)
    if mfa is not None and mfa.enabled_at is not None:
        raise HTTPException(409, "Two-factor sign-in is already on. The platform owner can reset it.")
    secret = new_secret()
    if mfa is None:
        session.add(UserMfa(user_id=user.id, secret_enc=encrypt(secret), last_step=0))
    else:
        mfa.secret_enc, mfa.last_step = encrypt(secret), 0
    session.commit()
    return {"secret": secret, "otpauth_uri": uri(secret, user.email), "issuer": config.MFA_ISSUER, "account": user.email}


@router.post("/mfa/confirm")
def confirm(body: CodeIn, request: Request, found=Depends(root_session), session=Depends(auth.db)):
    """Finish enrolment with the first code from the app: turns the second factor on, marks this session verified, and returns the 10
    recovery codes (the only time they are shown)."""
    user, row = found
    ip = auth.client_ip(request)
    mfa = session.get(UserMfa, user.id)
    if mfa is None:
        raise HTTPException(409, "Start the setup first.")
    if mfa.enabled_at is not None:
        raise HTTPException(409, "Two-factor sign-in is already on.")
    check_allowed(user.id, ip)
    if not accept_totp(session, user.id, decrypt(mfa.secret_enc), body.code):
        _wrong(session, user, ip, "totp", "confirm")
    codes = new_recovery_codes()
    session.add_all([MfaRecoveryCode(user_id=user.id, code_hash=recovery_hash(c)) for c in codes])
    mfa.enabled_at = now()
    row.mfa_at = now()
    audit.record(session, "mfa.enrolled", actor=user.id, ip=ip)
    session.commit()
    clear_failures(user.id)
    return {"ok": True, "recovery_codes": codes}


@router.post("/mfa/verify")
def verify(body: VerifyIn, request: Request, found=Depends(root_session), session=Depends(auth.db)):
    """Pass the second factor for this session with the current code from the app, or with a recovery code (works once)."""
    user, row = found
    ip = auth.client_ip(request)
    if (body.code is None) == (body.recovery_code is None):
        raise HTTPException(422, "Send a code or a recovery code.")
    mfa = session.get(UserMfa, user.id)
    if mfa is None or mfa.enabled_at is None:
        raise HTTPException(409, "Set up two-factor sign-in first.")
    check_allowed(user.id, ip)
    if body.code is not None:
        if not accept_totp(session, user.id, decrypt(mfa.secret_enc), body.code):
            _wrong(session, user, ip, "totp", "verify")
        row.mfa_at = now()
        audit.record(session, "mfa.verified", actor=user.id, ip=ip)
        session.commit()
        clear_failures(user.id)
        return {"ok": True}
    code = _clean(body.recovery_code)
    spent = _RECOVERY.fullmatch(code) and session.execute(
        text("UPDATE mfa_recovery_codes SET used_at = now() WHERE user_id = :u AND code_hash = :h AND used_at IS NULL RETURNING id"),
        {"u": user.id, "h": recovery_hash(code)}).scalar()
    if not spent:
        _wrong(session, user, ip, "recovery", "verify")
    left = session.scalar(text("SELECT count(*) FROM mfa_recovery_codes WHERE user_id = :u AND used_at IS NULL"), {"u": user.id})
    row.mfa_at = now()
    audit.record(session, "mfa.recovery_used", actor=user.id, ip=ip, payload={"codes_left": left})
    session.commit()
    clear_failures(user.id)
    return {"ok": True, "recovery_codes_left": left}
