"""Accounts (T1.2): signup, login, logout, password reset and change, email verification, and the `current_user`
dependency. Own small code: argon2id password hashes, server sessions in Postgres, a random 32-byte token in the
`session` cookie (HttpOnly, SameSite=Lax, Secure unless COOKIE_SECURE=0), emailed links through the outbox (T1.5).

Only hashes are stored: `sessions.id` and `auth_tokens.token_hash` are the sha256 of the token, so a copy of the database
cannot log anyone in. Errors never tell whether an email has an account: wrong email and wrong password give the same
401; forgot-password and signup always give 202.

Signup and forgot-password take an optional `county` (the portal's short name, T3.2): the mail's link then carries `&county=<slug>`, so the
verify and reset pages lead back to `/<county>/login`. It is only a link hint.

Signup and forgot-password are limited per hour (5 per email, 20 per address; over it they answer 202 and do nothing).

Staff join by invitation (T1.6, `/auth/invite/*`): the emailed token names a pending invitation of one county (`invitations`,
created by `app/members.py`); accepting creates the account when the email has none, and the membership.

A platform root must also pass a second factor (T1.8, `app/mfa.py`): its session carries `mfa_at` once a TOTP or recovery code
was verified, and `mfa_status` / `need_mfa` (here, because the platform routes and `main.access` both use them) refuse a root
session without it. County roles are never asked.

Logins, logouts, signups, password resets and changes and accepted invitations are written to the platform audit log
(`app/audit.py`, table `platform_events`, T1.4); a failed login with the sha256 of the email only.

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

from . import activity, audit, authz, config, outbox
from .db import Session, use_jurisdiction
from .models import AuthSession, AuthToken, Invitation, Jurisdiction, Membership, User, UserMfa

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


# The start of a one-click demo session's token (T10.8). The session row is found by the whole token's hash, so the mark cannot be taken off.
DEMO = "demo."


def demo_session(request):
    """Whether this request comes with a one-click demo session: a writable session of a shared demo account (the guard is in
    app/main.py; its uploads must be sample files, app/demo_samples.py)."""
    return request.cookies.get(COOKIE, "").startswith(DEMO)


def start_session(session, request, response, user, prefix=""):
    """A new session (always a new token) and the cookie for it."""
    token = prefix + new_token()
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


def mfa_status(session, user, row):
    """The second-factor state of this session: "none" (not a platform root: not asked), "ok" (verified in this session),
    "required" (a root with a second factor, not yet verified) or "setup_required" (a root that has not enrolled)."""
    if not user.is_platform_root:
        return "none"
    if row is not None and row.mfa_at is not None:
        return "ok"
    enabled = session.scalar(select(UserMfa.enabled_at).where(UserMfa.user_id == user.id))
    return "required" if enabled is not None else "setup_required"


def need_mfa(state):
    """403 `mfa_required` / `mfa_setup_required` when a platform root's session has not passed the second factor."""
    if state in ("required", "setup_required"):
        raise HTTPException(403, f"mfa_{state}")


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
    county: str | None = None       # the county portal the person signed up from (T3.2): its short name goes in the mail's links, so they come back there


def county_slug(value):
    """`value` when it looks like a county's short name, else None. Only a path hint for links in mails (the frontend builds `/<county>/login`
    from it and checks it too); it grants nothing."""
    slug = (value or "").strip().lower()
    return slug if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,58}[a-z0-9]", slug) else None


def county_link(value):
    """`&county=<slug>` to add to a link's query, or "" ."""
    slug = county_slug(value)
    return f"&county={slug}" if slug else ""


class LoginIn(BaseModel):
    email: str
    password: str


class ForgotIn(BaseModel):
    email: str
    county: str | None = None       # as in SignupIn


class ResetIn(BaseModel):
    token: str
    password: str


class VerifyIn(BaseModel):
    token: str


class ChangeIn(BaseModel):
    current_password: str
    new_password: str


def user_out(user, mfa="none", demo=False):
    """`mfa`: "none" | "ok" | "required" | "setup_required" (`mfa_status`); the frontend sends a root to the code page unless "ok"."""
    return {"id": user.id, "email": user.email, "name": user.name, "email_verified": user.email_verified_at is not None,
            "is_platform_root": bool(user.is_platform_root), "mfa": mfa, "demo": demo}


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
            mail(session, existing, "account_exists", link=f"{config.APP_URL}/{county_slug(body.county) + '/' if county_slug(body.county) else ''}login")
    else:
        user = User(email=email, name=name, password_hash=password_hash)
        session.add(user)
        session.flush()
        mail(session, user, "verify_email", link=f"{config.APP_URL}/verify-email?token={issue_token(session, user, 'verify', VERIFY_TTL)}{county_link(body.county)}",
             hours=int(VERIFY_TTL.total_seconds() // 3600))
        audit.record(session, "signup", actor=user.id, ip=client_ip(request))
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
        audit.log("login.failed", actor=user.id if user else None, ip=ip, payload={"email_hash": audit.email_hash(email)})
        raise HTTPException(401, "Wrong email or password")
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    old = request.cookies.get(COOKIE)
    if old:
        session.execute(delete(AuthSession).where(AuthSession.id == digest(old)))
    start_session(session, request, response, user)
    audit.record(session, "login.ok", actor=user.id, ip=ip)
    session.commit()
    clear_login_failures(email)
    return user_out(user, mfa_status(session, user, None))        # a new session has not passed the second factor


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, session=Depends(db)):
    token = request.cookies.get(COOKIE)
    if token:
        row = session.get(AuthSession, digest(token))
        if row is not None:
            audit.record(session, "logout", actor=row.user_id, ip=client_ip(request))
        session.execute(delete(AuthSession).where(AuthSession.id == digest(token)))
        session.commit()
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    response.status_code = 204


@router.get("/me")
def me(request: Request, session=Depends(db)):
    user, row = session_user(session, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "Not logged in")
    return user_out(user, mfa_status(session, user, row), demo_session(request))


# ---------- one-click demo logins ----------

class DemoIn(BaseModel):
    account: str


def demo_user(session, key):
    """The account behind a demo button, or None: demo logins are on, the key is configured, the address can belong to no real person,
    and the account exists, is not disabled and is not a platform root."""
    email = clean_email(config.DEMO_ACCOUNTS.get(key)) if config.DEMO_LOGIN else None
    if email is None or not email.endswith(".invalid"):
        return None
    user = session.scalar(select(User).where(User.email == email))
    return user if user is not None and user.disabled_at is None and not user.is_platform_root else None


@router.get("/demo")
def demo_accounts(session=Depends(db)):
    """The demo buttons a sign-in page may show (none when demo logins are off)."""
    users = [(key, demo_user(session, key)) for key in config.DEMO_ACCOUNTS] if config.DEMO_LOGIN else []
    return {"county": config.DEMO_COUNTY, "accounts": [{"key": key, "name": user.name} for key, user in users if user is not None]}


@router.post("/demo")
def demo_login(body: DemoIn, request: Request, response: Response, session=Depends(db)):
    """Log in to a demo account without its password. The session is marked `DEMO` for as long as it lives."""
    user = demo_user(session, body.account)
    if user is None:
        raise HTTPException(404, "Demo logins are not available.")
    ip = client_ip(request)
    old = request.cookies.get(COOKIE)
    if old:
        session.execute(delete(AuthSession).where(AuthSession.id == digest(old)))
    start_session(session, request, response, user, prefix=DEMO)
    audit.record(session, "login.demo", actor=user.id, ip=ip)
    session.commit()
    return user_out(user, demo=True)


class ProfileIn(BaseModel):
    name: str


@router.put("/me")
def update_me(body: ProfileIn, request: Request, user=Depends(current_user), session=Depends(db)):
    """A person changes their own display name (the account page). The email is the login and is not changed here."""
    name = " ".join(body.name.split())
    if not 1 <= len(name) <= 120:
        raise HTTPException(422, "Give a name of 1 to 120 characters")
    row = session.get(User, user.id)
    row.name = name
    audit.record(session, "profile.updated", actor=user.id, ip=client_ip(request))
    session.commit()
    return {"ok": True, "name": name}


@router.post("/password/forgot", status_code=202)
def forgot_password(body: ForgotIn, request: Request, session=Depends(db)):
    """Always 202. If the email has an active account, a reset link (valid 1 hour, one use) is emailed, unless the hourly
    limit (5 per email, 20 per address) is passed: then nothing is sent and the answer is the same."""
    email = clean_email(body.email)
    if mail_limited("forgot", email, client_ip(request)):
        return {"ok": True}
    user = session.scalar(select(User).where(User.email == email)) if email else None
    if user is not None and user.disabled_at is None:
        mail(session, user, "password_reset", link=f"{config.APP_URL}/reset-password?token={issue_token(session, user, 'reset', RESET_TTL)}{county_link(body.county)}",
             minutes=int(RESET_TTL.total_seconds() // 60))
        session.commit()
    return {"ok": True}


@router.post("/password/reset")
def reset_password(body: ResetIn, request: Request, session=Depends(db)):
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
    audit.record(session, "password.reset", actor=user.id, ip=client_ip(request))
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
    audit.record(session, "password.changed", actor=user.id, ip=ip)
    session.commit()
    return {"ok": True}


# ---------- staff invitations (T1.6) ----------

class InviteTokenIn(BaseModel):
    token: str


class InviteAcceptIn(BaseModel):
    token: str
    name: str | None = None          # only for an email that has no account yet
    password: str | None = None


BAD_INVITE = "This invitation is invalid or has expired. Ask your county admin for a new one."


def invitation_county(session, token):
    """The id of the county of a pending, unexpired invitation token, else 400 (the same answer for unknown, used, revoked and
    expired). The token has no county context yet, so a database function answers this one question across counties."""
    jurisdiction_id = session.execute(text("SELECT invitation_jurisdiction(:h)"), {"h": digest(token or "")}).scalar()
    if jurisdiction_id is None:
        raise HTTPException(400, BAD_INVITE)
    return jurisdiction_id


@router.post("/invite/preview")
def invite_preview(body: InviteTokenIn, session=Depends(db)):
    """What a valid invitation token is for, so the page can ask for a password (new email) or a login (existing account).
    Only the holder of the token learns this."""
    jurisdiction_id = invitation_county(session, body.token)
    with use_jurisdiction(jurisdiction_id), Session() as s:
        inv = s.scalar(select(Invitation).where(Invitation.token_hash == digest(body.token), Invitation.accepted_at.is_(None),
                                                Invitation.revoked_at.is_(None), Invitation.valid_until > now()))
        if inv is None:
            raise HTTPException(400, BAD_INVITE)
        user = s.scalar(select(User).where(User.email == inv.email))
        return {"email": inv.email, "role": inv.role, "county": s.get(Jurisdiction, jurisdiction_id).name,
                "has_account": user is not None and user.disabled_at is None}


@router.post("/invite/accept")
def invite_accept(body: InviteAcceptIn, request: Request, session=Depends(db)):
    """Accept an invitation: the membership is created in the invitation's county. An email with no account gets one (verified:
    the link reached its mailbox), from `name` and `password`; an existing account must be logged in as that email. The token
    is used up in the same transaction, so any failure leaves it valid; unknown, used, revoked and expired are one 400."""
    jurisdiction_id = invitation_county(session, body.token)
    logged_in = session_user(session, request.cookies.get(COOKIE))[0]
    with use_jurisdiction(jurisdiction_id), Session() as s:
        row = s.execute(text("UPDATE invitations SET accepted_at = now() WHERE token_hash = :h AND accepted_at IS NULL "
                             "AND revoked_at IS NULL AND valid_until > now() RETURNING id, email, role, limits, expires_at, invited_by"),
                        {"h": digest(body.token)}).first()
        if row is None:
            raise HTTPException(400, BAD_INVITE)
        user = s.scalar(select(User).where(User.email == row.email))
        existed = user is not None
        if existed:
            if user.disabled_at is not None:
                raise HTTPException(400, BAD_INVITE)
            if user.is_platform_root:
                raise HTTPException(409, "A platform account cannot join a county.")
            if logged_in is None:
                raise HTTPException(401, f"Log in as {row.email} to accept this invitation.")
            if logged_in.id != user.id:
                raise HTTPException(403, f"This invitation is for {row.email}. Log out and log in as that account.")
        else:
            name = (body.name or "").strip()
            if not 0 < len(name) <= 200:
                raise HTTPException(422, "Enter your name.")
            problem = password_problem(body.password or "", row.email)
            if problem:
                raise HTTPException(422, problem)
            user = User(email=row.email, name=name, password_hash=hash_password(body.password))
            s.add(user)
            s.flush()
        user.email_verified_at = user.email_verified_at or now()
        current = s.scalar(select(Membership).where(Membership.user_id == user.id, Membership.ended_at.is_(None)))
        if current is not None:
            if current.expires_at is None or current.expires_at > now():
                raise HTTPException(409, "You are already a member of this county.")
            current.ended_at = now()                 # an expired outside-reviewer membership makes way for the new one
            s.flush()
        member = Membership(user_id=user.id, role=row.role, limits=row.limits, expires_at=row.expires_at)
        s.add(member)
        s.flush()
        activity.record(s, authz.Access(user=user, jurisdiction_id=jurisdiction_id, role=row.role, limits=row.limits), "member.joined",
                        target=("membership", member.id), payload={"email": activity.clip(row.email), "role": row.role,
                                                                   "invited_by": row.invited_by, "new_account": not existed})
        county = s.get(Jurisdiction, jurisdiction_id)
        audit.record(s, "invite.accepted", actor=user.id, target=("jurisdiction", jurisdiction_id), ip=client_ip(request),
                     payload={"role": row.role, "new_account": not existed})
        s.commit()
        return {"ok": True, "county": county.slug, "county_name": county.name, "role": row.role, "new_account": not existed}
