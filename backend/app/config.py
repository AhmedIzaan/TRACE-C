import os
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://fyp:fyp@localhost:5432/fyp")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "http://localhost:8333")
S3_ACCESS_KEY = os.environ.get("S3_ACCESS_KEY", "fypadmin")
S3_SECRET_KEY = os.environ.get("S3_SECRET_KEY", "fypadmin123")
S3_BUCKET = os.environ.get("S3_BUCKET", "submissions")
CORS_ORIGINS = [o for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",") if o]
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "250"))
# One-click demo logins on the sign-in page (off unless set; T10.8). Such a session is a normal, writable session of a shared demo account,
# marked `auth.DEMO` so the guard in app/main.py can refuse what would spoil the account for the next visitor (its password, name, second
# factor, and the county's members and support grants). Its uploads must be one of the sample files (DEMO_SAMPLES_DIR). `DEMO_ACCOUNTS`
# names the buttons, in order: "key:email,key:email"; only `@...invalid` addresses (which no real person can have) are ever offered, and
# never a platform root.
DEMO_LOGIN = os.environ.get("DEMO_LOGIN", "0") == "1"
DEMO_ACCOUNTS = dict(pair.strip().split(":", 1) for pair in os.environ.get(
    "DEMO_ACCOUNTS", "applicant:demo-applicant@demo.invalid,reviewer:demo-reviewer@demo.invalid,lead:demo-lead@demo.invalid,"
                     "admin:demo-admin@demo.invalid").split(",") if ":" in pair)
# The county the demo's applicant button opens (its portal, /<slug>).
DEMO_COUNTY = os.environ.get("DEMO_COUNTY", "demo")
# The sample files a demo session may upload (scripts/make_demo_samples.py): PDFs and manifest.json (name, slot, sha256, pages).
DEMO_SAMPLES_DIR = Path(os.environ.get("DEMO_SAMPLES_DIR", Path(__file__).resolve().parents[2] / "cache" / "demo_samples"))
# Seconds an extraction of sample files waits before it finishes, so a demo application takes about as long as a real one (0 = none).
DEMO_PROCESSING_SECONDS = int(os.environ.get("DEMO_PROCESSING_SECONDS", "0"))
# Virus scan of uploads (D11): ClamAV's clamd. No host = no scan (the structural checks still run). docs/SECURITY.md.
CLAMAV_HOST = os.environ.get("CLAMAV_HOST", "")
CLAMAV_PORT = int(os.environ.get("CLAMAV_PORT", "3310"))
CLAMAV_TIMEOUT = float(os.environ.get("CLAMAV_TIMEOUT", "60"))
# Direct uploads (T3.4): the browser sends a file straight to storage with a signed URL. The URL is signed for the address the BROWSER
# reaches storage at (inside compose the API reaches it at S3_ENDPOINT, which a browser cannot). Valid UPLOAD_URL_SECONDS; an upload
# never finished is removed after UPLOAD_ABANDON_HOURS.
S3_PUBLIC_ENDPOINT = os.environ.get("S3_PUBLIC_ENDPOINT", S3_ENDPOINT)
UPLOAD_URL_SECONDS = int(os.environ.get("UPLOAD_URL_SECONDS", "3600"))
UPLOAD_ABANDON_HOURS = int(os.environ.get("UPLOAD_ABANDON_HOURS", "24"))
# Gemini requests per minute, shared by all workers (0 = no limit). Set to the tier limit once it is known.
GEMINI_RPM = int(os.environ.get("GEMINI_RPM", "60"))
# Owner connection, used by alembic only (the app connects as the non-owner role in DATABASE_URL, so row-level security applies).
MIGRATION_DATABASE_URL = os.environ.get("MIGRATION_DATABASE_URL", DATABASE_URL)
# Scripts and tests only (db.use_dev_default): the jurisdiction they work in. The API ignores it: every request names its county
# in X-Jurisdiction and the user needs a membership there.
SCRIPT_JURISDICTION = os.environ.get("SCRIPT_JURISDICTION", "demo")
# Email (T1.5). MAILER=log writes each mail to MAIL_DIR/<outbox id>.eml; a real provider is chosen before the first county.
MAILER = os.environ.get("MAILER", "log")
MAIL_FROM = os.environ.get("MAIL_FROM", "noreply@example.invalid")
_ROOT = Path(__file__).resolve().parents[2]          # the repo root (/code in the containers)
# MAILER=smtp sends through a real server (any provider's SMTP relay). Port 587 starts TLS; 465 is TLS from the first byte. Credentials are optional (a relay on a private network).
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
MAIL_DIR = Path(os.environ.get("MAIL_DIR", _ROOT / "cache" / "mail"))
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR", _ROOT / "config"))
# Where the examples counties allowed us to keep are collected (B6, T10.7; app/improvement_export.py). Not in git.
IMPROVEMENT_DIR = Path(os.environ.get("IMPROVEMENT_DIR", _ROOT / "cache" / "improvement"))
# The starter template (config/templates/<key>.yaml) whose form and slots an application uses when it pins no config version (T2.3):
# every application made before configuration existed.
DEFAULT_TEMPLATE = os.environ.get("DEFAULT_TEMPLATE", "commercial_building")
# Seconds between scheduler ticks (the loop that enqueues send_outbox).
SCHEDULER_INTERVAL = int(os.environ.get("SCHEDULER_INTERVAL", "30"))
# Accounts (T1.2). APP_URL is the frontend's base URL, used in the links of reset and verification emails.
APP_URL = os.environ.get("APP_URL", "http://localhost:3000").rstrip("/")
# The session cookie is Secure unless COOKIE_SECURE=0 (plain http in dev).
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1").lower() not in ("0", "false", "no")
# Second factor for platform roots (T1.8). MFA_SECRET_KEY is a Fernet key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`)
# that encrypts the TOTP secrets in the database; without it enrolment and verification answer 503. MFA_ISSUER is the name an authenticator app shows.
MFA_SECRET_KEY = os.environ.get("MFA_SECRET_KEY", "")
MFA_ISSUER = os.environ.get("MFA_ISSUER", "Plan Review")
# Invitations that were accepted, revoked or ran out more than this many days ago are deleted by the scheduler (at least 7).
INVITATION_KEEP_DAYS = max(7, int(os.environ.get("INVITATION_KEEP_DAYS", "30")))
# Mail the county's admins when a support grant has this many hours left (or at its start, when it is shorter).
GRANT_NOTICE_HOURS = int(os.environ.get("GRANT_NOTICE_HOURS", "2"))
# The hour (UTC) after which the daily digest of overdue tasks may be sent to a county's leads (T5.4); one a day.
DIGEST_HOUR_UTC = int(os.environ.get("DIGEST_HOUR_UTC", "13"))
# Public portal data (T3.1: /public/*, no login): requests per client address per minute; more get 429. Per address, because there is no account to count.
PUBLIC_RATE_PER_MINUTE = int(os.environ.get("PUBLIC_RATE_PER_MINUTE", "120"))
# Changes (POST, PUT, PATCH, DELETE) one session, or one address without a login, may make in a minute (T10.6); 0 turns it off.
WRITES_PER_MINUTE = int(os.environ.get("WRITES_PER_MINUTE", "300"))
