"""Конфигурация приложения Селлер-ИИ (читается из окружения и app/.env)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv(ROOT / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


HOST = os.environ.get("HOST", "127.0.0.1").strip()
PORT = env_int("PORT", 3100)
DB_PATH = Path(os.environ.get("DB_PATH", str(ROOT / "data" / "app.db")))
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1214").strip()
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
SITE_URL = os.environ.get("SITE_URL", "https://antonleon.github.io/partner-otdel/").strip()
PUBLIC_APP_URL = os.environ.get("PUBLIC_APP_URL", f"http://127.0.0.1:{PORT}").strip().rstrip("/")
GLOBAL_DAILY_LIMIT = env_int("GLOBAL_DAILY_LIMIT", 300)
INVITE_CODE = os.environ.get("INVITE_CODE", "").strip()
ADMIN_EMAILS = {
    email.strip().lower()
    for email in os.environ.get("ADMIN_EMAILS", "").split(",")
    if email.strip()
}
MOCK_LLM = env_bool("MOCK_LLM", False)
SESSION_DAYS = 30

APP_ENCRYPTION_KEY = os.environ.get("APP_ENCRYPTION_KEY", "").strip()
ENCRYPTION_KEY_FILE = Path(
    os.environ.get("ENCRYPTION_KEY_FILE", str(ROOT / "data" / "encryption.key"))
)

PAYMENT_PROVIDER = os.environ.get("PAYMENT_PROVIDER", "mock").strip().lower()
SELFWORK_API_KEY = os.environ.get("SELFWORK_API_KEY", "").strip()
SELFWORK_MERCHANT_ID = os.environ.get("SELFWORK_MERCHANT_ID", "").strip()
SELFWORK_SITE_URL = os.environ.get("SELFWORK_SITE_URL", "").strip()
SELFWORK_SIGNATURE_CONFIRMED = os.environ.get("SELFWORK_SIGNATURE_CONFIRMED", "").strip()
SELFWORK_AMOUNT_ENFORCE = env_bool("SELFWORK_AMOUNT_ENFORCE", False)
SELFWORK_API_BASE = os.environ.get("SELFWORK_API_BASE", "https://pro.selfwork.ru/merchant/v1").strip().rstrip("/")

WB_API_BASE = os.environ.get("WB_API_BASE", "https://content-api.wildberries.ru").strip().rstrip("/")
WB_SANDBOX_BASE = os.environ.get("WB_SANDBOX_BASE", "https://content-api-sandbox.wildberries.ru").strip().rstrip("/")
WB_USE_SANDBOX = env_bool("WB_USE_SANDBOX", False)
MAX_SYNC_PRODUCTS = env_int("MAX_SYNC_PRODUCTS", 200)
WB_REQUEST_TIMEOUT = env_int("WB_REQUEST_TIMEOUT", 30)

PUBLISH_MAX_ATTEMPTS = env_int("PUBLISH_MAX_ATTEMPTS", 3)
PUBLISH_RETRY_BASE_SECONDS = env_int("PUBLISH_RETRY_BASE_SECONDS", 30)
WORKER_POLL_SECONDS = float(os.environ.get("WORKER_POLL_SECONDS", "1"))
DEMO_MODE_ENABLED = env_bool("DEMO_MODE_ENABLED", True)

TELEGRAM_BOT_USERNAME = os.environ.get("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
