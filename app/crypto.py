"""Шифрование секретов (API-ключей маркетплейсов) через Fernet."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

import config

_LOCK = threading.Lock()
_CACHED: Fernet | None = None


def _load_key() -> bytes:
    env_key = os.environ.get("APP_ENCRYPTION_KEY", "").strip() or config.APP_ENCRYPTION_KEY
    if env_key:
        return env_key.encode("utf-8")
    key_file = Path(os.environ.get("ENCRYPTION_KEY_FILE", str(config.ENCRYPTION_KEY_FILE)))
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip().encode("utf-8")
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    key_file.write_bytes(key)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return key


def get_fernet() -> Fernet:
    global _CACHED
    if _CACHED is not None:
        return _CACHED
    with _LOCK:
        if _CACHED is None:
            _CACHED = Fernet(_load_key())
    return _CACHED


def encrypt_secret(value: str) -> str:
    token = get_fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return "fernet:" + token


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    raw = value[len("fernet:") :] if value.startswith("fernet:") else value
    try:
        return get_fernet().decrypt(raw.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Не удалось расшифровать секрет: проверьте APP_ENCRYPTION_KEY") from exc


def secret_hint(value: str) -> str:
    if not value:
        return ""
    tail = value[-4:] if len(value) >= 4 else value
    return "••••" + tail
