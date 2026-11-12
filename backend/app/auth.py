"""Accounts (T1.2): signup, login, logout, password reset and change, email verification, and the `current_user`
dependency. Own small code: argon2id password hashes, server sessions in Postgres, a random 32-byte token in the
`session` cookie (HttpOnly, SameSite=Lax, Secure unless COOKIE_SECURE=0), emailed links through the outbox (T1.5).

Only hashes are stored: `sessions.id` and `auth_tokens.token_hash` are the sha256 of the token, so a copy of the database
cannot log anyone in. Errors never tell whether an email has an account: wrong email and wrong password give the same
401; forgot-password and signup always give 202.

Signup and forgot-password are limited per hour (5 per email, 20 per address; over it they answer 202 and do nothing).

The CSRF check is in `app/main.py` (`csrf_origin_check`), because it covers every unsafe request, not only /auth.
"""
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from redis import Redis
from sqlalchemy import delete, select, text, update

from . import config, outbox
from .db import Session
from .models import AuthSession, AuthToken, User

log = logging.getLogger("auth")

COOKIE = "session"
IDLE_TIMEOUT = timedelta(hours=12)        # no request for this long ends the session
ABSOLUTE_LIFETIME = timedelta(days=7)     # a session ends this long after login, however active
RESET_TTL = timedelta(hours=1)
VERIFY_TTL = timedelta(hours=48)
TOUCH_EVERY = timedelta(minutes=1)        # last_seen_at is written at most this often
LOGIN_WINDOW = 15 * 60                    # seconds
EMAIL_FAILURES = 5                        # failed logins per email per window, then 429
IP_FAILURES = 20                          # failed logins per client address per window, then 429
MAIL_WINDOW = 60 * 60                     # seconds
MAIL_EMAIL_LIMIT = 5                      # signup / forgot-password requests per email per window; more are ignored
MAIL_IP_LIMIT = 20                        # ... and per client address
MIN_PASSWORD = 12
MAX_PASSWORD = 128                        # argon2 cost grows with length: refuse huge inputs

_hasher = PasswordHasher()                # argon2id
_DUMMY_HASH = _hasher.hash("not-a-real-password")   # verified for unknown emails, so timing does not tell if one exists
_COMMON = {line.strip().lower() for line in (Path(__file__).parent / "common_passwords.txt").read_text().splitlines() if line.strip()}
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_redis = None


def now():
    return datetime.now(timezone.utc)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_token():
    return secrets.token_urlsafe(32)


# ---------- passwords ----------

def password_problem(password, email=None):
    """Why this password is refused (a sentence), or None."""
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters."
    lowered = password.lower()
    base = lowered.rstrip("0123456789!@#$%^&*()-_=+.,?")     # "iloveyou2024!" is "iloveyou"
    if lowered in _COMMON or (base and base in _COMMON) or len(set(lowered)) <= 2 or (email and lowered == email):
        return "This password is too common or too simple. Choose another."
    return None


def hash_password(password):
    return _hasher.hash(password)


def password_ok(password_hash, password):
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


# ---------- login rate limit (Redis) ----------

def redis():
    global _redis
    if _redis is None:
        _redis = Redis.from_url(config.REDIS_URL)
    return _redis


def _keys(email, ip):
    return f"login_fail:email:{hashlib.sha256(email.encode()).hexdigest()}", f"login_fail:ip:{ip}"


def check_login_allowed(email, ip):
    """429 when this email has had 5, or this address 20, failed logins in the last 15 minutes. Without Redis it refuses
    (503) rather than letting guesses through unlimited."""
    email_key, ip_key = _keys(email, ip)
    try:
        counts = redis().mget(email_key, ip_key)
        if int(counts[0] or 0) >= EMAIL_FAILURES or int(counts[1] or 0) >= IP_FAILURES:
            raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.",
                                headers={"Retry-After": str(max(redis().ttl(email_key), redis().ttl(ip_key), 1))})
    except HTTPException:
        raise
    except Exception:
        log.exception("login limiter unavailable")
        raise HTTPException(503, "Login is temporarily unavailable.")


def record_login_failure(email, ip):
    try:
        pipe = redis().pipeline()
        for key in _keys(email, ip):
            pipe.incr(key)
            pipe.expire(key, LOGIN_WINDOW, nx=True)     # the window starts at the first failure
        pipe.execute()
    except Exception:
        log.exception("login limiter unavailable")


def clear_login_failures(email):
    try:
        redis().delete(_keys(email, "-")[0])
    except Exception:
        log.exception("login limiter unavailable")


def mail_limited(kind, email, ip):
    """Count a signup or forgot-password request (`kind`) and say whether it is over the limit: more than 5 for this email or
    20 from this address in an hour. The caller then answers 202 as usual but does nothing, so the answer never shows the limit
    (and never whether an account exists). Every request counts, limited or not. Without Redis: 503, whatever the email."""
    keys = [f"mail_rate:{kind}:ip:{ip}"] + ([f"mail_rate:{kind}:email:{hashlib.sha256(email.encode()).hexdigest()}"] if email else [])
    try:
        pipe = redis().pipeline()
        for key in keys:
            pipe.incr(key)
            pipe.expire(key, MAIL_WINDOW, nx=True)
        counts = pipe.execute()[0::2]
    except Exception:
        log.exception("mail limiter unavailable")
        raise HTTPException(503, "This is temporarily unavailable.")
    return counts[0] > MAIL_IP_LIMIT or (len(counts) > 1 and counts[1] > MAIL_EMAIL_LIMIT)


# ---------- sessions ----------

def client_ip(request):
    # request.client is the direct peer. Behind a proxy this must be taken from a trusted forwarded header (deployment ticket).
    return request.client.host if request.client else "unknown"


def start_session(session, request, response, user):
    """A new session (always a new token) and the cookie for it."""
    token = new_token()
    session.add(AuthSession(id=digest(token), user_id=user.id, expires_at=now() + ABSOLUTE_LIFETIME, ip=client_ip(request),
                            user_agent=(request.headers.get("user-agent") or "")[:300]))
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at < now()))
    response.set_cookie(COOKIE, token, max_age=int(ABSOLUTE_LIFETIME.total_seconds()), httponly=True, samesite="lax",
                        secure=config.COOKIE_SECURE, path="/")


def end_other_sessions(session, user_id, keep=None):
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id, AuthSession.id != (keep or "")))


def db():
    with Session() as session:
        yield session


def session_user(session, token):
    """(user, session row) for a cookie token that is valid now, else (None, None). Slides last_seen_at."""
    if not token:
        return None, None
    row = session.get(AuthSession, digest(token))
    if row is None:
        return None, None
    t = now()
    if row.expires_at <= t or row.last_seen_at + IDLE_TIMEOUT <= t:
        session.delete(row)
        session.commit()
        return None, None
    user = session.get(User, row.user_id)
    if user is None or user.disabled_at is not None:
        return None, None
    if t - row.last_seen_at > TOUCH_EVERY:
        row.last_seen_at = t
        session.commit()
    return user, row


def optional_user(request: Request, session=Depends(db)):
    """The logged-in user, or None."""
    return session_user(session, request.cookies.get(COOKIE))[0]


def current_user(request: Request, session=Depends(db)):
    """The logged-in user, or 401."""
    user = session_user(session, request.cookies.get(COOKIE))[0]
    if user is None:
        raise HTTPException(401, "Not logged in")
    return user


def purge_expired():
    """Scheduler task: delete sessions past their lifetime or idle limit, and tokens expired over a day ago."""
    t = now()
    with Session() as session:
        session.execute(delete(AuthSession).where((AuthSession.expires_at < t) | (AuthSession.last_seen_at < t - IDLE_TIMEOUT)))
        session.execute(delete(AuthToken).where(AuthToken.expires_at < t - timedelta(days=1)))
        session.commit()


# ---------- emailed tokens ----------

def issue_token(session, user, purpose, ttl):
    """A new single-use token (older unused ones of this purpose stop working). Returns the raw token for the link."""
    session.execute(update(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None))
                    .values(used_at=now()))
    token = new_token()
    session.add(AuthToken(token_hash=digest(token), user_id=user.id, purpose=purpose, expires_at=now() + ttl))
    return token


def use_token(session, token, purpose):
    """Mark an unused, unexpired token used and return its user id, or None. One statement, so two requests cannot both use it."""
    return session.execute(text("UPDATE auth_tokens SET used_at = now() WHERE token_hash = :h AND purpose = :p "
                                "AND used_at IS NULL AND expires_at > now() RETURNING user_id"),
                           {"h": digest(token or ""), "p": purpose}).scalar()


def mail(session, user, template, **context):
    """Queue an email in the caller's transaction (sent after commit by the worker). A payload marked `secret` has its
    context (it holds the link with the token) removed once sent."""
    outbox.add(session, "email", {"to": user.email, "template": template, "secret": True,
                                  "context": {"name": user.name, "app_url": config.APP_URL, **context}})


# ---------- routes ----------

router = APIRouter(prefix="/auth", tags=["auth"])


class SignupIn(BaseModel):
    email: str
    name: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    password: str


class VerifyIn(BaseModel):
    token: str


class ChangeIn(BaseModel):
    current_password: str
    new_password: str


def user_out(user):
    return {"id": user.id, "email": user.email, "name": user.name, "email_verified": user.email_verified_at is not None}


def clean_email(value):
    email = (value or "").strip().lower()
    return email if len(email) <= 254 and _EMAIL.fullmatch(email) else None


@router.post("/signup", status_code=202)
def signup(body: SignupIn, request: Request, session=Depends(db)):
    """Create an applicant account and email a verification link. The answer is the same whether or not the email already
    has an account (that person is told by email instead); the new user then logs in. Over the hourly limit (5 per email,
    20 per address) it answers the same 202 and does nothing."""
    email = clean_email(body.email)
    name = body.name.strip()
    if email is None:
        raise HTTPException(422, "Enter a valid email address.")
    if not 0 < len(name) <= 200:
        raise HTTPException(422, "Enter your name.")
    problem = password_problem(body.password, email)
    if problem:
        raise HTTPException(422, problem)
    if mail_limited("signup", email, client_ip(request)):
        return {"ok": True}
    password_hash = hash_password(body.password)       # hashed before the lookup, so the time does not tell if the email exists
    existing = session.scalar(select(User).where(User.email == email))
    if existing is not None:
        if existing.disabled_at is None:
            mail(session, existing, "account_exists", link=f"{config.APP_URL}/login")
    else:
        user = User(email=email, name=name, password_hash=password_hash)
        session.add(user)
        session.flush()
        mail(session, user, "verify_email", link=f"{config.APP_URL}/verify-email?token={issue_token(session, user, 'verify', VERIFY_TTL)}",
             hours=int(VERIFY_TTL.total_seconds() // 3600))
    session.commit()
    return {"ok": True}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, session=Depends(db)):
    email = clean_email(body.email) or ""
    ip = client_ip(request)
    check_login_allowed(email, ip)
    user = session.scalar(select(User).where(User.email == email)) if email else None
    ok = password_ok(user.password_hash if user else _DUMMY_HASH, body.password) and user is not None and user.disabled_at is None
    if not ok:
        record_login_failure(email, ip)
        raise HTTPException(401, "Wrong email or password")
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    old = request.cookies.get(COOKIE)
    if old:
        session.execute(delete(AuthSession).where(AuthSession.id == digest(old)))
    start_session(session, request, response, user)
    session.commit()
    clear_login_failures(email)
    return user_out(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, session=Depends(db)):
    token = request.cookies.get(COOKIE)
    if token:
        session.execute(delete(AuthSession).where(AuthSession.id == digest(token)))
        session.commit()
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    response.status_code = 204


@router.get("/me")
def me(user=Depends(current_user)):
    return user_out(user)


@router.post("/password/forgot", status_code=202)
def forgot_password(body: ForgotIn, request: Request, session=Depends(db)):
    """Always 202. If the email has an active account, a reset link (valid 1 hour, one use) is emailed, unless the hourly
    limit (5 per email, 20 per address) is passed: then nothing is sent and the answer is the same."""
    email = clean_email(body.email)
    if mail_limited("forgot", email, client_ip(request)):
        return {"ok": True}
    user = session.scalar(select(User).where(User.email == email)) if email else None
    if user is not None and user.disabled_at is None:
        mail(session, user, "password_reset", link=f"{config.APP_URL}/reset-password?token={issue_token(session, user, 'reset', RESET_TTL)}",
             minutes=int(RESET_TTL.total_seconds() // 60))
        session.commit()
    return {"ok": True}


@router.post("/password/reset")
def reset_password(body: ResetIn, session=Depends(db)):
    """Set a new password with a reset token. Ends every session of that user. (Reaching the mailbox also proves the email.)"""
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(422, problem)
    user_id = use_token(session, body.token, "reset")
    user = session.get(User, user_id) if user_id else None
    if user is None or user.disabled_at is not None:
        session.rollback()
        raise HTTPException(400, "This link is invalid or has expired. Ask for a new one.")
    if password_problem(body.password, user.email):
        session.rollback()
        raise HTTPException(422, password_problem(body.password, user.email))
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or now()
    end_other_sessions(session, user.id)
    session.commit()
    return {"ok": True}


@router.post("/verify")
def verify_email(body: VerifyIn, session=Depends(db)):
    user_id = use_token(session, body.token, "verify")
    user = session.get(User, user_id) if user_id else None
    if user is None:
        session.rollback()
        raise HTTPException(400, "This link is invalid or has expired.")
    user.email_verified_at = user.email_verified_at or now()
    session.commit()
    return {"ok": True}


@router.post("/password/change")
def change_password(body: ChangeIn, request: Request, user=Depends(current_user), session=Depends(db)):
    """Needs the current password (a stolen session alone cannot change it; wrong guesses count like failed logins).
    Ends every other session."""
    ip = client_ip(request)
    check_login_allowed(user.email, ip)
    if not password_ok(user.password_hash, body.current_password):
        record_login_failure(user.email, ip)
        raise HTTPException(403, "The current password is wrong")
    problem = password_problem(body.new_password, user.email)
    if problem:
        raise HTTPException(422, problem)
    row = session.get(User, user.id)
    row.password_hash = hash_password(body.new_password)
    end_other_sessions(session, user.id, keep=digest(request.cookies[COOKIE]))
    session.commit()
    return {"ok": True}
