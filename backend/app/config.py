from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _get_bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ["1", "true", "yes", "y", "on", "да"]


def parse_cors_origins(raw: str) -> list[str]:
    origins = []
    for item in raw.split(","):
        origin = item.strip()
        if not origin:
            continue
        if origin != "*":
            origin = origin.rstrip("/")
        origins.append(origin)
    return origins or ["*"]


def _resolve_path(raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    return (BASE_DIR / path).resolve()


class Settings(BaseModel):
    base_dir: Path = BASE_DIR
    environment: str = os.getenv("APP_ENV", "development").lower()
    data_dir: Path = _resolve_path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
    db_path: Path = _resolve_path(os.getenv("DB_PATH", str(data_dir / "db.xlsx")))
    versions_dir: Path = _resolve_path(os.getenv("VERSIONS_DIR", str(data_dir / "versions")))
    exports_dir: Path = _resolve_path(os.getenv("EXPORTS_DIR", str(data_dir / "exports")))
    templates_dir: Path = _resolve_path(os.getenv("TEMPLATES_DIR", str(data_dir / "templates")))
    uploads_dir: Path = _resolve_path(os.getenv("UPLOADS_DIR", str(data_dir / "uploads")))
    trash_dir: Path = _resolve_path(os.getenv("TRASH_DIR", str(data_dir / "trash")))

    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{Path(os.getenv('DATA_DIR', str(BASE_DIR / 'data'))) / 'app.db'}",
    )
    session_ttl_days: int = int(os.getenv("SESSION_TTL_DAYS", "7"))
    invite_ttl_days: int = int(os.getenv("INVITE_TTL_DAYS", "3650"))
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
    login_rate_limit_attempts: int = int(os.getenv("LOGIN_RATE_LIMIT_ATTEMPTS", "10"))
    login_rate_limit_window_seconds: int = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60"))
    allow_admin_header: bool = _get_bool_env("ALLOW_ADMIN_HEADER", False)

    admin_password: str = os.getenv("ADMIN_PASSWORD", "admin")
    default_user_password: str = os.getenv("DEFAULT_USER_PASSWORD", "change-me")
    app_base_url: str = os.getenv("APP_BASE_URL", "http://localhost:3000")

    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_pass: str = os.getenv("SMTP_PASS", "")
    smtp_from: str = os.getenv("SMTP_FROM", "noreply@example.com")
    requests_to_email: str = os.getenv("REQUESTS_TO_EMAIL", "")

    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")
    telegram_thread_id: str = os.getenv("TELEGRAM_THREAD_ID", "")

    cors_origins: str = os.getenv("CORS_ORIGINS", "*")


def validate_production_settings(settings: Settings) -> None:
    if settings.environment != "production":
        return
    if "*" in parse_cors_origins(settings.cors_origins):
        raise RuntimeError("CORS_ORIGINS cannot be '*' in production")
    if settings.admin_password in {"admin", "change-me"}:
        raise RuntimeError("ADMIN_PASSWORD must be changed in production")
    if settings.default_user_password == "change-me":
        raise RuntimeError("DEFAULT_USER_PASSWORD must be changed in production")


settings = Settings()
validate_production_settings(settings)
