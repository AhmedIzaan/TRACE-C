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
MAIL_DIR = Path(os.environ.get("MAIL_DIR", _ROOT / "cache" / "mail"))
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR", _ROOT / "config"))
# Seconds between scheduler ticks (the loop that enqueues send_outbox).
SCHEDULER_INTERVAL = int(os.environ.get("SCHEDULER_INTERVAL", "30"))
# Accounts (T1.2). APP_URL is the frontend's base URL, used in the links of reset and verification emails.
APP_URL = os.environ.get("APP_URL", "http://localhost:3000").rstrip("/")
# The session cookie is Secure unless COOKIE_SECURE=0 (plain http in dev).
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1").lower() not in ("0", "false", "no")
