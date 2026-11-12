import os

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
