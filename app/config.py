"""Central configuration, read from environment variables (or a .env file)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _database_url() -> str:
    url = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "").strip()
    if not url:
        folder = Path("/tmp") if os.getenv("VERCEL") else BASE_DIR / "data"
        return f"sqlite:///{(folder / 'enablid.db').as_posix()}"
    # Neon / Vercel Postgres give postgres:// URLs; SQLAlchemy needs the driver name.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Settings:
    APP_NAME = "Enablid"
    ON_VERCEL = bool(os.getenv("VERCEL"))
    DATABASE_URL = _database_url()
    # Serverless platforms may stop work after the response is sent, so run analysis inline there.
    SYNC_ANALYSIS = os.getenv("SYNC_ANALYSIS", "1" if os.getenv("VERCEL") else "0") == "1"
    # Used to sign auth tokens. MUST be set to a fixed secret in production.
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "12"))
    # Initial researcher/admin account created on first start (if both are set).
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
    # Pause thresholds (ms) used by keystroke analysis.
    PAUSE_THRESHOLD_MS = int(os.getenv("PAUSE_THRESHOLD_MS", "2000"))
    SHORT_PAUSE_MS = int(os.getenv("SHORT_PAUSE_MS", "2000"))
    LONG_PAUSE_MS = int(os.getenv("LONG_PAUSE_MS", "5000"))
    INACTIVITY_FLAG_MS = int(os.getenv("INACTIVITY_FLAG_MS", "60000"))
    # Optional directories holding output CSVs of the external desktop tools.
    EXTERNAL_TOOLS_DIR = Path(os.getenv("EXTERNAL_TOOLS_DIR", str(BASE_DIR / "data" / "external")))
    NORMS_DIR = Path(os.getenv("NORMS_DIR", str(BASE_DIR / "data" / "norms")))
    # Optional: use LanguageTool (the engine behind GAMET) if installed.
    USE_LANGUAGETOOL = os.getenv("USE_LANGUAGETOOL", "0") == "1"
    MIN_AGE = int(os.getenv("MIN_AGE", "10"))  # quick activity age limits
    MAX_AGE = int(os.getenv("MAX_AGE", "25"))
    DATA_RETENTION_DAYS = int(os.getenv("DATA_RETENTION_DAYS", "1825"))


settings = Settings()
