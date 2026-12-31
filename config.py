"""Application configuration for ROSY DIARY (My 2027 Memories).

Loads environment variables from a local .env file using python-dotenv
and provides separate classes for development, testing, and production.
"""

from __future__ import annotations

import os
import tempfile
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# Base directory points to rosy_diary/
BASE_DIR = Path(__file__).resolve().parent

# Detect serverless environments (Vercel / AWS Lambda) where only /tmp is writable
IS_SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
WRITABLE_BASE_DIR = (Path(tempfile.gettempdir()).resolve() / "rosy_diary") if IS_SERVERLESS else BASE_DIR

# Load variables from .env if present (never overwrites real environment vars)
load_dotenv(BASE_DIR / ".env")


def _resolve_raw_database_url() -> str | None:
    """Resolve the database URL across standard and Vercel-prefixed Neon env vars."""
    for var in (
        "DATABASE_URL",
        "DATABASE_URL_DATABASE_URL",
        "DATABASE_URL_POSTGRES_URL",
        "POSTGRES_URL",
        "POSTGRES_PRISMA_URL",
        "DATABASE_URL_POSTGRES_PRISMA_URL",
    ):
        val = (os.getenv(var) or "").strip()
        if val:
            return val
    return None


def _normalize_database_url(raw_url: str | None) -> str:
    """Return a SQLAlchemy-compatible database URL.

    Defaults to a local SQLite database inside instance/rosy_diary.db
    (or /tmp/rosy_diary/rosy_diary.db on read-only serverless hosts).
    Converts ``postgres://`` and ``postgresql://`` URLs to ``postgresql+psycopg://``
    for SQLAlchemy 2.x with psycopg v3.
    """
    if not raw_url:
        db_path = WRITABLE_BASE_DIR / "instance" / "rosy_diary.db"
        return f"sqlite:///{db_path.as_posix()}"

    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)

    return raw_url


def _str_to_bool(value: str | None, default: bool = False) -> bool:
    """Convert an environment variable string into a boolean."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base configuration shared across all environments."""

    # App identity
    APP_NAME = "ROSY DIARY"
    APP_YEAR = 2027
    APP_TAGLINE = "Every moment tells a story."
    APP_PHASE = "Phase 1 — Foundation & Setup"

    # Security
    SECRET_KEY = os.getenv("SECRET_KEY")
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600  # 1 hour

    # Session security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _str_to_bool(os.getenv("SESSION_COOKIE_SECURE"), False)
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # Database (SQLite locally, PostgreSQL-ready via DATABASE_URL / Neon Postgres)
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(_resolve_raw_database_url())
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # Uploads & media storage (uses /tmp/rosy_diary/uploads on serverless hosts)
    UPLOAD_FOLDER = str(WRITABLE_BASE_DIR / "uploads")
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50")) * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "webp", "gif"})
    ALLOWED_VIDEO_EXTENSIONS = frozenset({"mp4", "webm", "mov"})
    ALLOWED_DOC_EXTENSIONS = frozenset({"pdf", "png", "jpg", "jpeg", "webp"})

    # Storage backend: "local" for development, "supabase" for private cloud buckets
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
    SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "rosy-diary-private")

    # AI auto-categorization (optional Gemini Vision API with local Pillow fallback)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    AI_AUTO_CATEGORIZE = _str_to_bool(os.getenv("AI_AUTO_CATEGORIZE"), True)


class DevelopmentConfig(Config):
    """Local development configuration."""

    DEBUG = True
    ENV_NAME = "development"
    SECRET_KEY = os.getenv("SECRET_KEY") or "dev-only-rosy-diary-2027-change-in-env"
    SEND_FILE_MAX_AGE_DEFAULT = 0  # Always serve fresh CSS/JS during development


class TestingConfig(Config):
    """Automated test configuration using an in-memory SQLite database."""

    TESTING = True
    DEBUG = False
    ENV_NAME = "testing"
    SECRET_KEY = "testing-only-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    """Hardened production configuration."""

    DEBUG = False
    ENV_NAME = "production"
    SESSION_COOKIE_SECURE = True
    SEND_FILE_MAX_AGE_DEFAULT = 31536000  # 1 year (safe with ?v=<hash> cache busting)


CONFIG_BY_NAME: dict[str, type[Config]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
