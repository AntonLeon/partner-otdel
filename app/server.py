#!/usr/bin/env python3
"""Селлер-ИИ: self-serve кабинет для селлеров Wildberries.

MVP: AI-генерация карточек товаров + публикация в WB Content API.
Запуск: python3 app/server.py
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import ai
import billing
import config
import crypto
import db
import health
import wb
from worker import PublicationWorker

logger = logging.getLogger("seller-ai")

MARKETPLACES = ["Wildberries", "Ozon", "Яндекс Маркет"]
CARD_TONES = ["Продающий", "Экспертный", "Дружелюбный", "Премиальный"]
REVIEW_TONES = ["Официальный", "Дружелюбный", "Краткий", "Экспертный"]
REVIEW_GOALS = ["Ответить на отзыв", "Поблагодарить", "Вернуть клиента", "Уточнить детали"]
SESSION_DAYS = 30

RATE_LOCK = threading.Lock()
LOGIN_ATTEMPTS: dict[str, list[float]] = {}
REGISTER_ATTEMPTS: dict[str, list[float]] = {}
GEN_RATE: dict[int, list[float]] = {}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


LLMError = ai.LLMError


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    if hasattr(hashlib, "scrypt"):
        try:
            n, r, p = 2**14, 8, 1
            dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
            return f"scrypt${n}${r}${p}${salt.hex()}${dk.hex()}"
        except (ValueError, AttributeError):
            pass
    iterations = 200_000
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        parts = stored.split("$")
        if parts[0] == "scrypt" and len(parts) == 6:
            _, n, r, p, salt_hex, hash_hex = parts
            dk = hashlib.scrypt(
                password.encode("utf-8"),
                salt=bytes.fromhex(salt_hex),
                n=int(n),
                r=int(r),
                p=int(p),
                dklen=len(bytes.fromhex(hash_hex)),
            )
            return hmac.compare_digest(dk.hex(), hash_hex)
        if parts[0] == "pbkdf2" and len(parts) == 4:
            _, iterations, salt_hex, hash_hex = parts
            dk = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                int(iterations),
                dklen=len(bytes.fromhex(hash_hex)),
            )
            return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False
    return False


DUMMY_HASH = hash_password("dummy-password-for-timing")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
        (
            token_hash(token),
            user_id,
            now.isoformat(timespec="seconds"),
            (now + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds"),
        ),
    )
    return token


def user_public(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "plan": row["plan"],
        "generationsUsed": row["generations_used"],
        "generationLimit": row["generation_limit"],
        "defaultTone": row["default_tone"],
        "signature": row["signature"],
        "createdAt": row["created_at"],
    }


def is_admin(user) -> bool:
    return str(user["email"]).lower() in config.ADMIN_EMAILS


def connection_public(row) -> dict | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "marketplace": row["marketplace"],
        "mode": row["mode"],
        "title": row["title"],
        "keyHint": row["key_hint"],
        "status": row["status"],
        "lastSyncAt": row["last_sync_at"],
        "lastError": row["last_error"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def version_public(row) -> dict:
    validation = ai.validate_wb_card(row["title"], row["description"])
    return {
        "id": row["id"],
        "productId": row["product_id"],
        "versionNo": row["version_no"],
        "title": row["title"],
        "description": row["description"],
        "keywords": json.loads(row["keywords_json"] or "[]"),
        "benefits": json.loads(row["benefits_json"] or "[]"),
        "infographic": json.loads(row["infographic_json"] or "[]"),
        "seoTitle": row["seo_title"],
        "checklist": json.loads(row["checklist_json"] or "[]"),
        "result": json.loads(row["result_json"] or "{}"),
        "status": row["status"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "validation": validation,
    }


def publication_public(row) -> dict:
    response = None
    if row["response_json"]:
        try:
            response = json.loads(row["response_json"])
        except json.JSONDecodeError:
            response = None
    return {
        "id": row["id"],
        "productId": row["product_id"],
        "versionId": row["version_id"],
        "status": row["status"],
        "attempts": row["attempts"],
        "maxAttempts": row["max_attempts"],
        "nextAttemptAt": row["next_attempt_at"],
        "error": row["error"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "publishedAt": row["published_at"],
        "verifiedAt": row["verified_at"],
        "response": response,
    }


def product_public(row, latest_version=None, latest_publication=None, include_card: bool = False) -> dict:
    data = {
        "id": row["id"],
        "externalId": row["external_id"],
        "vendorCode": row["vendor_code"],
        "title": row["title"],
        "description": row["description"],
        "brand": row["brand"],
        "subjectName": row["subject_name"],
        "healthScore": row["health_score"],
        "healthIssues": json.loads(row["health_issues_json"] or "[]"),
        "photosCount": len(json.loads(row["photos_json"] or "[]")),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "latestVersion": version_public(latest_version) if latest_version else None,
        "latestPublication": publication_public(latest_publication) if latest_publication else None,
    }
    if include_card:
        try:
            card = json.loads(row["raw_json"] or "{}")
        except json.JSONDecodeError:
            card = {}
        data["card"] = card
        data["characteristics"] = card.get("characteristics") or []
        data["dimensions"] = card.get("dimensions") or {}
        data["photos"] = card.get("photos") or []
    return data


def auth_payload(conn, user) -> dict:
    effective = billing.effective_plan(conn, user["id"])
    connection = conn.execute(
        "SELECT * FROM marketplace_connections WHERE user_id = ? AND marketplace = 'wb'",
        (user["id"],),
    ).fetchone()
    return {
        "user": user_public(user),
        "usage": billing.usage_for_user(conn, user["id"]),
        "subscription": {
            "plan": effective["subscription"]["plan"],
            "status": effective["subscription"]["status"],
            "currentPeriodStart": effective["subscription"]["current_period_start"],
            "currentPeriodEnd": effective["subscription"]["current_period_end"],
            "active": effective["active"],
            "expired": effective["expired"],
        },
        "plan": effective["plan"],
        "connection": connection_public(connection),
        "isAdmin": is_admin(user),
    }


def clean_text(value, min_len: int, max_len: int, label: str, required: bool = True) -> str:
    text = str(value if value is not None else "").strip()
    if required and len(text) < min_len:
        raise ApiError(400, f"Поле «{label}» должно быть не короче {min_len} символов.")
    if len(text) > max_len:
        raise ApiError(400, f"Поле «{label}» слишком длинное (максимум {max_len} символов).")
    return text


def normalize_marketplace(value) -> str:
    text = str(value or "").strip()
    if text not in MARKETPLACES:
        raise ApiError(400, "Выберите маркетплейс: Wildberries, Ozon или Яндекс Маркет.")
    return text


def normalize_tone(value, allowed: list[str], default: str) -> str:
    text = str(value or "").strip() or default
    if text not in allowed:
        raise ApiError(400, "Недопустимый тон ответа.")
    return text


def normalize_goal(value) -> str:
    text = str(value or "").strip() or REVIEW_GOALS[0]
    if text not in REVIEW_GOALS:
        raise ApiError(400, "Недопустимая цель ответа.")
    return text


def validate_email(value) -> str:
    email = str(value or "").strip().lower()
    if len(email) > 254 or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ApiError(400, "Укажите корректную почту.")
    return email


def validate_password(value) -> str:
    password = str(value or "")
    if len(password) < 8:
        raise ApiError(400, "Пароль должен быть не короче 8 символов.")
    if len(password) > 128:
        raise ApiError(400, "Пароль слишком длинный.")
    return password


def check_login_rate(ip: str) -> None:
    now = time.time()
    with RATE_LOCK:
        attempts = [t for t in LOGIN_ATTEMPTS.get(ip, []) if now - t < 600]
        if len(attempts) >= 10:
            raise ApiError(429, "Слишком много попыток входа. Попробуйте через 10 минут.")
        attempts.append(now)
        LOGIN_ATTEMPTS[ip] = attempts


def clear_login_rate(ip: str) -> None:
    with RATE_LOCK:
        LOGIN_ATTEMPTS.pop(ip, None)


def check_register_rate(ip: str) -> None:
    now = time.time()
    with RATE_LOCK:
        attempts = [t for t in REGISTER_ATTEMPTS.get(ip, []) if now - t < 3600]
        if len(attempts) >= 5:
            raise ApiError(429, "Слишком много регистраций с этого адреса. Попробуйте позже.")
        attempts.append(now)
        REGISTER_ATTEMPTS[ip] = attempts


def check_gen_rate(user_id: int) -> None:
    now = time.time()
    with RATE_LOCK:
        attempts = [t for t in GEN_RATE.get(user_id, []) if now - t < 300]
        if len(attempts) >= 12:
            raise ApiError(429, "Слишком много генераций подряд. Подождите пару минут.")
        attempts.append(now)
        GEN_RATE[user_id] = attempts


def check_global_daily_limit(conn) -> None:
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    count = conn.execute(
        "SELECT COUNT(*) FROM usage_log WHERE created_at > ?", (since,)
    ).fetchone()[0]
    if count >= config.GLOBAL_DAILY_LIMIT:
        raise ApiError(429, "На сегодня общий лимит генераций исчерпан. Попробуйте завтра.")


def save_generation(
    conn: sqlite3.Connection,
    user,
    kind: str,
    marketplace: str,
    product_name: str,
    input_data: dict,
    result: dict,
) -> dict:
    now = config.utcnow()
    cur = conn.execute(
        "INSERT INTO generations(user_id, type, marketplace, product_name, input_json, result_json, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            user["id"],
            kind,
            marketplace,
            product_name,
            json.dumps(input_data, ensure_ascii=False),
            json.dumps(result, ensure_ascii=False),
            now,
        ),
    )
    gen_id = cur.lastrowid
    conn.execute(
        "UPDATE users SET generations_used = generations_used + 1 WHERE id = ?",
        (user["id"],),
    )
    conn.execute(
        "INSERT INTO usage_log(user_id, kind, created_at) VALUES (?,?,?)",
        (user["id"], kind, now),
    )
    return {
        "id": gen_id,
        "type": kind,
        "marketplace": marketplace,
        "productName": product_name,
        "createdAt": now,
        "input": input_data,
        "result": result,
    }


def get_connection(conn, user_id: int):
    return conn.execute(
        "SELECT * FROM marketplace_connections WHERE user_id = ? AND marketplace = 'wb'",
        (user_id,),
    ).fetchone()


def get_product_or_404(conn, user_id: int, product_id: int):
    row = conn.execute(
        "SELECT * FROM products WHERE id = ? AND user_id = ?", (product_id, user_id)
    ).fetchone()
    if not row:
        raise ApiError(404, "Товар не найден.")
    return row


def get_version_or_404(conn, user_id: int, version_id: int):
    row = conn.execute(
        "SELECT * FROM product_versions WHERE id = ? AND user_id = ?", (version_id, user_id)
    ).fetchone()
    if not row:
        raise ApiError(404, "Версия карточки не найдена.")
    return row


def get_publication_or_404(conn, user_id: int, publication_id: int):
    row = conn.execute(
        "SELECT * FROM publications WHERE id = ? AND user_id = ?", (publication_id, user_id)
    ).fetchone()
    if not row:
        raise ApiError(404, "Публикация не найдена.")
    return row


def latest_version(conn, product_id: int):
    return conn.execute(
        "SELECT * FROM product_versions WHERE product_id = ? ORDER BY version_no DESC, id DESC LIMIT 1",
        (product_id,),
    ).fetchone()


def latest_publication(conn, product_id: int):
    return conn.execute(
        "SELECT * FROM publications WHERE product_id = ? ORDER BY id DESC LIMIT 1",
        (product_id,),
    ).fetchone()


def ticket_detail(conn, ticket_id: int) -> dict:
    ticket = conn.execute(
        "SELECT t.*, u.email, u.name FROM support_tickets t JOIN users u ON u.id = t.user_id WHERE t.id = ?",
        (ticket_id,),
    ).fetchone()
    if not ticket:
        raise ApiError(404, "Обращение не найдено.")
    messages = conn.execute(
        "SELECT id, ticket_id, user_id, role, body, created_at FROM support_messages "
        "WHERE ticket_id = ? ORDER BY id ASC",
        (ticket_id,),
    ).fetchall()
    return {
        "ticket": {
            "id": ticket["id"],
            "subject": ticket["subject"],
            "status": ticket["status"],
            "createdAt": ticket["created_at"],
            "updatedAt": ticket["updated_at"],
            "userEmail": ticket["email"],
            "userName": ticket["name"],
        },
        "messages": [dict(row) for row in messages],
    }


def payment_page_shell(title: str, body: str, script: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{html.escape(title)}</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; padding:24px; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif; background:#f1f5f9; color:#0f172a; }}
.card {{ width:100%; max-width:520px; background:#fff; border:1px solid #e2e8f0; border-radius:18px; padding:32px; box-shadow:0 20px 60px rgba(15,23,42,.08); }}
.brand {{ display:inline-flex; align-items:center; gap:8px; margin-bottom:18px; font-weight:800; color:#0f172a; text-decoration:none; }}
.brand span {{ width:28px; height:28px; border-radius:8px; background:#2563eb; color:#fff; display:inline-flex; align-items:center; justify-content:center; font-size:14px; }}
h1 {{ margin:0 0 10px; font-size:1.6rem; line-height:1.2; }}
p {{ margin:0 0 14px; color:#475569; line-height:1.55; }}
.rows {{ display:grid; gap:8px; margin:18px 0 22px; padding:16px; border-radius:12px; background:#f8fafc; }}
.row {{ display:flex; justify-content:space-between; gap:16px; font-size:.95rem; }}
.row span {{ color:#64748b; }}
.row strong {{ text-align:right; }}
.btn {{ display:inline-flex; align-items:center; justify-content:center; width:100%; padding:14px 18px; border:0; border-radius:12px; background:#2563eb; color:#fff; font-size:1rem; font-weight:700; text-decoration:none; cursor:pointer; }}
.btn:hover {{ background:#1d4ed8; }}
.links {{ margin-top:14px; text-align:center; font-size:.9rem; }}
.links a {{ color:#2563eb; text-decoration:none; }}
.note {{ margin-top:16px; padding:12px 14px; border-radius:10px; background:#eff6ff; color:#1e40af; font-size:.86rem; line-height:1.45; }}
.hidden {{ display:none !important; }}
</style>
</head>
<body>
<main class="card">
<a class="brand" href="/"><span>С</span>Селлер-ИИ</a>
{body}
</main>
{script}
</body>
</html>"""


def mock_pay_page(payment) -> str:
    plan = billing.PLANS.get(payment["plan"], {"name": payment["plan"]})
    amount = f"{payment['amount']:,}".replace(",", " ")
    token = html.escape(payment["provider_payment_id"] or "")
    body = f"""
<h1>Тестовая оплата</h1>
<p>Режим разработки — реальные деньги не списываются.</p>
<div class="rows">
  <div class="row"><span>Тариф</span><strong>{html.escape(plan['name'])}</strong></div>
  <div class="row"><span>Сумма</span><strong>{amount} ₽</strong></div>
  <div class="row"><span>Способ оплаты</span><strong>карта / СБП / кошелёк Самозанятые.рф</strong></div>
</div>
<form method="post" action="/api/billing/mock/complete/{token}">
  <button class="btn" type="submit">Подтвердить оплату (тест)</button>
</form>
<div class="links"><a href="/?billing=1">← Выбрать другой тариф</a></div>
"""
    return payment_page_shell("Тестовая оплата — Селлер-ИИ", body)


def payment_result_page(kind: str) -> str:
    if kind == "cancel":
        body = """
<h1>Оплата не завершена</h1>
<p>Если деньги списались, но тариф не активировался — напишите в поддержку, разберёмся.</p>
<a class="btn" href="/?billing=1">Повторить оплату</a>
<div class="links"><a href="/">В кабинет</a></div>
"""
        return payment_page_shell("Оплата не завершена — Селлер-ИИ", body)
    body = """
<div id="block-wait">
  <h1>Проверяем оплату…</h1>
  <p>Тариф активируется автоматически. Обычно это занимает несколько секунд.</p>
</div>
<div id="block-success" class="hidden">
  <h1>Спасибо! Тариф активен</h1>
  <p>Оплата получена, доступ к кабинету открыт.</p>
  <a class="btn" href="/?billing=1">Перейти в кабинет</a>
</div>
<div id="block-missing" class="hidden">
  <h1>Оплата не найдена</h1>
  <p id="missing-text">Если вы оплатили, но тариф не активировался — проверьте историю платежей или напишите в поддержку.</p>
  <a class="btn" href="/?billing=1">К истории платежей</a>
  <div class="links"><a href="/">На главную</a></div>
</div>
"""
    script = """
<script>
(function () {
  var tries = 0;
  var timer = setInterval(async function () {
    tries++;
    try {
      var r = await fetch('/api/billing/status', { headers: { 'Accept': 'application/json' } });
      if (r.status === 401) {
        clearInterval(timer);
        document.getElementById('block-wait').classList.add('hidden');
        document.getElementById('block-missing').classList.remove('hidden');
        document.getElementById('missing-text').textContent = 'Войдите в кабинет, чтобы проверить оплату.';
        return;
      }
      var d = await r.json();
      if (d.active) {
        clearInterval(timer);
        document.getElementById('block-wait').classList.add('hidden');
        document.getElementById('block-success').classList.remove('hidden');
      } else if (tries > 15) {
        clearInterval(timer);
        document.getElementById('block-wait').classList.add('hidden');
        document.getElementById('block-missing').classList.remove('hidden');
      }
    } catch (e) { /* следующая попытка */ }
  }, 2000);
})();
</script>
"""
    title = "Проверяем оплату — Селлер-ИИ" if kind == "return" else "Спасибо! Тариф активен — Селлер-ИИ"
    return payment_page_shell(title, body, script)


def payment_error_page(message: str) -> str:
    body = f"""
<h1>Оплата недоступна</h1>
<p>{html.escape(message)}</p>
<a class="btn" href="/?billing=1">Вернуться в кабинет</a>
<div class="links"><a href="/">На главную</a></div>
"""
    return payment_page_shell("Оплата недоступна — Селлер-ИИ", body)


class Handler(BaseHTTPRequestHandler):
    server_version = "SellerAI/1.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: A003
        logger.info("%s %s", self.address_string(), fmt % args)

    def do_GET(self):  # noqa: N802
        self.route("GET")

    def do_POST(self):  # noqa: N802
        self.route("POST")

    def do_PATCH(self):  # noqa: N802
        self.route("PATCH")

    def do_DELETE(self):  # noqa: N802
        self.route("DELETE")

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self.send_header("Allow", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def route(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            self._raw_body = self._read_body()
            if path.startswith("/api/"):
                self.handle_api(method, path, query)
            else:
                self.handle_static(path)
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except billing.BillingError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except LLMError as exc:
            logger.error("LLM error: %s", exc)
            self.send_json(
                502,
                {"error": "Не удалось получить ответ от ИИ. Попробуйте ещё раз через минуту."},
            )
        except wb.WBError as exc:
            logger.error("WB error: %s", exc.message)
            self.send_json(exc.status if 400 <= exc.status < 500 else 502, {"error": exc.message})
        except (BrokenPipeError, ConnectionResetError):
            logger.info("Client disconnected")
        except Exception:  # noqa: BLE001
            logger.exception("Unhandled error")
            try:
                self.send_json(500, {"error": "Внутренняя ошибка сервера."})
            except Exception:  # noqa: BLE001
                pass

    def is_secure(self) -> bool:
        proto = self.headers.get("X-Forwarded-Proto", "").lower()
        return proto == "https" or self.headers.get("Origin", "").startswith("https://")

    def client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def get_cookie(self, name: str) -> str:
        raw = self.headers.get("Cookie", "")
        if not raw:
            return ""
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            return ""
        morsel = jar.get(name)
        return morsel.value if morsel else ""

    def session_cookie(self, token: str) -> str:
        parts = [
            f"sid={token}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={SESSION_DAYS * 86400}",
        ]
        if self.is_secure():
            parts.append("Secure")
        return "; ".join(parts)

    def clear_cookie(self) -> str:
        parts = ["sid=", "Path=/", "HttpOnly", "SameSite=Lax", "Max-Age=0"]
        if self.is_secure():
            parts.append("Secure")
        return "; ".join(parts)

    def _read_body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if length > 1_000_000:
            self.close_connection = True
            raise ApiError(413, "Слишком большой запрос.")
        return self.rfile.read(length) if length > 0 else b""

    def read_json(self) -> dict:
        raw = getattr(self, "_raw_body", b"") or b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Некорректный JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Ожидается JSON-объект.")
        return data

    def read_payload(self) -> dict:
        raw = getattr(self, "_raw_body", b"") or b""
        ctype = (self.headers.get("Content-Type") or "").lower()
        if "application/json" in ctype or raw.lstrip().startswith(b"{"):
            return self.read_json()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ApiError(400, "Некорректные данные.")
        parsed = parse_qs(text, keep_blank_values=True)
        return {key: values[0] if len(values) == 1 else values for key, values in parsed.items()}

    def check_origin(self) -> None:
        origin = self.headers.get("Origin")
        if not origin:
            return
        host = self.headers.get("Host", "")
        if not host:
            return
        allowed = {f"http://{host}", f"https://{host}"}
        if origin not in allowed:
            raise ApiError(403, "Запрос с недопустимого источника.")

    def send_json(self, status: int, data: dict, extra_headers: list[tuple[str, str]] | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, html_text: str, status: int = 200, csp: bool = True) -> None:
        body = html_text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        if csp:
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
            )
        self.end_headers()
        self.wfile.write(body)

    def send_redirect(self, location: str, status: int = 303) -> None:
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def current_user(self, conn: sqlite3.Connection):
        token = self.get_cookie("sid")
        if not token:
            return None
        return conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.expires_at > ?",
            (token_hash(token), config.utcnow()),
        ).fetchone()

    def require_user(self, conn: sqlite3.Connection):
        user = self.current_user(conn)
        if not user:
            raise ApiError(401, "Нужно войти в аккаунт.")
        return user

    def require_admin(self, conn: sqlite3.Connection):
        user = self.require_user(conn)
        if not is_admin(user):
            raise ApiError(403, "Недостаточно прав.")
        return user

    def handle_api(self, method: str, path: str, query: dict) -> None:
        if method == "GET" and path == "/api/health":
            with db.db_session() as conn:
                conn.execute("SELECT 1").fetchone()
            self.send_json(200, {"ok": True, "model": config.OPENROUTER_MODEL, "mock": config.MOCK_LLM})
            return
        if method == "GET" and path == "/api/config":
            self.handle_config()
            return
        if method == "GET" and path == "/api/plans":
            self.handle_plans()
            return
        if method == "POST" and path == "/api/register":
            self.handle_register()
            return
        if method == "POST" and path == "/api/login":
            self.handle_login()
            return
        if method == "POST" and path == "/api/logout":
            self.handle_logout()
            return
        if method == "POST" and path == "/api/billing/webhook/selfwork":
            self.handle_selfwork_webhook()
            return
        if method == "GET" and path == "/api/session":
            with db.db_session() as conn:
                user = self.current_user(conn)
                if not user:
                    self.send_json(200, {"authenticated": False})
                else:
                    payload = auth_payload(conn, user)
                    payload["authenticated"] = True
                    self.send_json(200, payload)
            return
        if method == "GET" and path == "/api/me":
            with db.db_session() as conn:
                user = self.require_user(conn)
                self.send_json(200, auth_payload(conn, user))
            return
        if method == "PATCH" and path == "/api/settings":
            self.handle_settings()
            return
        if method == "POST" and path == "/api/change-password":
            self.handle_change_password()
            return
        if method == "POST" and path == "/api/generate/card":
            self.handle_generate("card")
            return
        if method == "POST" and path == "/api/generate/review":
            self.handle_generate("review")
            return
        if method == "GET" and path == "/api/history":
            self.handle_history_list(query)
            return
        match = re.match(r"^/api/history/(\d+)$", path)
        if match and method == "GET":
            self.handle_history_get(int(match.group(1)))
            return
        if match and method == "DELETE":
            self.handle_history_delete(int(match.group(1)))
            return

        if method == "POST" and path == "/api/marketplace/wb/connect":
            self.handle_wb_connect()
            return
        if method == "POST" and path == "/api/marketplace/wb/sync":
            self.handle_wb_sync()
            return
        if method == "DELETE" and path == "/api/marketplace/wb/connection":
            self.handle_wb_disconnect()
            return
        if method == "GET" and path == "/api/products":
            self.handle_products_list(query)
            return
        match = re.match(r"^/api/products/(\d+)$", path)
        if match and method == "GET":
            self.handle_product_get(int(match.group(1)))
            return
        match = re.match(r"^/api/products/(\d+)/generate$", path)
        if match and method == "POST":
            self.handle_product_generate(int(match.group(1)))
            return
        match = re.match(r"^/api/versions/(\d+)$", path)
        if match and method == "PATCH":
            self.handle_version_patch(int(match.group(1)))
            return
        match = re.match(r"^/api/versions/(\d+)/publish$", path)
        if match and method == "POST":
            self.handle_version_publish(int(match.group(1)))
            return
        match = re.match(r"^/api/publications/(\d+)$", path)
        if match and method == "GET":
            self.handle_publication_get(int(match.group(1)))
            return
        match = re.match(r"^/api/publications/(\d+)/retry$", path)
        if match and method == "POST":
            self.handle_publication_retry(int(match.group(1)))
            return
        match = re.match(r"^/api/publications/(\d+)/verify$", path)
        if match and method == "POST":
            self.handle_publication_verify(int(match.group(1)))
            return
        if method == "GET" and path == "/api/reports/summary":
            self.handle_reports_summary()
            return

        if method == "GET" and path == "/api/billing":
            self.handle_billing_get()
            return
        if method == "GET" and path == "/api/billing/status":
            self.handle_billing_status()
            return
        if method == "POST" and path == "/api/billing/checkout":
            self.handle_billing_checkout()
            return
        if method == "POST" and path == "/api/billing/mock/complete":
            self.handle_billing_mock_complete()
            return
        match = re.match(r"^/api/billing/poll/(\d+)$", path)
        if match and method == "GET":
            self.handle_billing_poll(int(match.group(1)))
            return
        match = re.match(r"^/api/billing/mock/pay/([A-Za-z0-9_-]+)$", path)
        if match and method == "GET":
            self.handle_mock_pay_page(match.group(1))
            return
        match = re.match(r"^/api/billing/mock/complete/([A-Za-z0-9_-]+)$", path)
        if match and method == "POST":
            self.handle_mock_complete_form(match.group(1))
            return
        match = re.match(r"^/api/billing/selfwork/pay/([A-Za-z0-9_-]+)$", path)
        if match and method == "GET":
            self.handle_selfwork_pay_page(match.group(1))
            return

        if method == "GET" and path == "/api/support/faq":
            self.handle_support_faq()
            return
        if method == "GET" and path == "/api/support/tickets":
            self.handle_support_tickets_list()
            return
        if method == "POST" and path == "/api/support/tickets":
            self.handle_support_ticket_create()
            return
        match = re.match(r"^/api/support/tickets/(\d+)$", path)
        if match and method == "GET":
            self.handle_support_ticket_get(int(match.group(1)))
            return
        match = re.match(r"^/api/support/tickets/(\d+)/messages$", path)
        if match and method == "POST":
            self.handle_support_ticket_message(int(match.group(1)))
            return

        if method == "GET" and path == "/api/admin/overview":
            self.handle_admin_overview()
            return
        if method == "GET" and path == "/api/admin/stats":
            self.handle_admin_overview()
            return
        match = re.match(r"^/api/admin/publications/(\d+)/retry$", path)
        if match and method == "POST":
            self.handle_admin_publication_retry(int(match.group(1)))
            return
        match = re.match(r"^/api/admin/tickets/(\d+)/messages$", path)
        if match and method == "POST":
            self.handle_admin_ticket_reply(int(match.group(1)))
            return
        match = re.match(r"^/api/admin/tickets/(\d+)$", path)
        if match and method == "GET":
            self.handle_admin_ticket_get(int(match.group(1)))
            return
        if match and method == "PATCH":
            self.handle_admin_ticket_status(int(match.group(1)))
            return
        raise ApiError(404, "Метод API не найден.")

    # --- public / auth ---

    def handle_config(self) -> None:
        self.send_json(
            200,
            {
                "siteUrl": config.SITE_URL,
                "publicAppUrl": config.PUBLIC_APP_URL,
                "paymentProvider": billing.get_provider(),
                "inviteRequired": bool(config.INVITE_CODE),
                "demoEnabled": config.DEMO_MODE_ENABLED,
                "telegramBotUsername": config.TELEGRAM_BOT_USERNAME,
                "wbSandbox": config.WB_USE_SANDBOX,
            },
        )

    def handle_plans(self) -> None:
        plans = []
        for plan_id in ("trial", "starter", "pro"):
            item = dict(billing.PLANS[plan_id])
            item["available"] = plan_id in ("starter", "pro")
            plans.append(item)
        self.send_json(200, {"plans": plans})

    def handle_register(self) -> None:
        self.check_origin()
        ip = self.client_ip()
        check_register_rate(ip)
        data = self.read_json()
        email = validate_email(data.get("email"))
        password = validate_password(data.get("password"))
        name = clean_text(data.get("name"), 1, 80, "Имя")
        invite = str(data.get("invite") or "").strip()
        if config.INVITE_CODE and not hmac.compare_digest(invite, config.INVITE_CODE):
            raise ApiError(403, "Неверный код приглашения.")
        with db.db_session() as conn:
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                raise ApiError(409, "Аккаунт с такой почтой уже существует.")
            cur = conn.execute(
                "INSERT INTO users(email, name, password_hash, created_at, plan, generation_limit) "
                "VALUES (?,?,?,?,?,?)",
                (email, name, hash_password(password), config.utcnow(), "trial", billing.PLANS["trial"]["max_generations"]),
            )
            user_id = cur.lastrowid
            db.ensure_trial_subscription(conn, user_id)
            token = create_session(conn, user_id)
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            payload = auth_payload(conn, user)
        self.send_json(201, payload, [("Set-Cookie", self.session_cookie(token))])

    def handle_login(self) -> None:
        self.check_origin()
        ip = self.client_ip()
        check_login_rate(ip)
        data = self.read_json()
        email = validate_email(data.get("email"))
        password = str(data.get("password") or "")
        with db.db_session() as conn:
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if not user:
                verify_password(password, DUMMY_HASH)
                raise ApiError(401, "Неверная почта или пароль.")
            if not verify_password(password, user["password_hash"]):
                raise ApiError(401, "Неверная почта или пароль.")
            db.ensure_trial_subscription(conn, user["id"])
            token = create_session(conn, user["id"])
            payload = auth_payload(conn, user)
        clear_login_rate(ip)
        self.send_json(200, payload, [("Set-Cookie", self.session_cookie(token))])

    def handle_logout(self) -> None:
        self.check_origin()
        token = self.get_cookie("sid")
        if token:
            with db.db_session() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
        self.send_json(200, {"ok": True}, [("Set-Cookie", self.clear_cookie())])

    def handle_settings(self) -> None:
        self.check_origin()
        data = self.read_json()
        with db.db_session() as conn:
            user = self.require_user(conn)
            name = clean_text(data.get("name", user["name"]), 1, 80, "Имя")
            tone = normalize_tone(data.get("defaultTone", user["default_tone"]), CARD_TONES, "Продающий")
            signature = clean_text(data.get("signature", user["signature"]), 0, 200, "Подпись", required=False)
            conn.execute(
                "UPDATE users SET name = ?, default_tone = ?, signature = ? WHERE id = ?",
                (name, tone, signature, user["id"]),
            )
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
            db.audit(conn, user["id"], "settings.updated", "user", user["id"], {})
        self.send_json(200, {"user": user_public(user)})

    def handle_change_password(self) -> None:
        self.check_origin()
        data = self.read_json()
        current = str(data.get("currentPassword") or "")
        new = validate_password(data.get("newPassword"))
        with db.db_session() as conn:
            user = self.require_user(conn)
            if not verify_password(current, user["password_hash"]):
                raise ApiError(400, "Текущий пароль неверный.")
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (hash_password(new), user["id"]),
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
            token = create_session(conn, user["id"])
            db.audit(conn, user["id"], "password.changed", "user", user["id"], {})
        self.send_json(200, {"ok": True}, [("Set-Cookie", self.session_cookie(token))])

    # --- manual generation / reviews / history ---

    def handle_generate(self, kind: str) -> None:
        self.check_origin()
        data = self.read_json()
        if kind == "card":
            marketplace = normalize_marketplace(data.get("marketplace"))
            product_name = clean_text(data.get("productName"), 2, 200, "Название товара")
            input_data = {
                "marketplace": marketplace,
                "productName": product_name,
                "category": clean_text(data.get("category"), 0, 120, "Категория", required=False),
                "brand": clean_text(data.get("brand"), 0, 120, "Бренд", required=False),
                "price": clean_text(data.get("price"), 0, 40, "Цена", required=False),
                "features": clean_text(data.get("features"), 10, 4000, "Характеристики"),
                "audience": clean_text(data.get("audience"), 0, 500, "Аудитория", required=False),
                "keywords": clean_text(data.get("keywords"), 0, 500, "Ключевые запросы", required=False),
                "tone": normalize_tone(data.get("tone"), CARD_TONES, "Продающий"),
            }
        else:
            marketplace = normalize_marketplace(data.get("marketplace"))
            product_name = clean_text(data.get("productName"), 2, 200, "Название товара")
            try:
                rating = int(data.get("rating", 5))
            except (TypeError, ValueError):
                raise ApiError(400, "Оценка должна быть числом от 1 до 5.")
            if rating < 1 or rating > 5:
                raise ApiError(400, "Оценка должна быть от 1 до 5.")
            input_data = {
                "marketplace": marketplace,
                "productName": product_name,
                "rating": rating,
                "reviewText": clean_text(data.get("reviewText"), 5, 4000, "Текст отзыва"),
                "tone": normalize_tone(data.get("tone"), REVIEW_TONES, "Официальный"),
                "goal": normalize_goal(data.get("goal")),
                "signature": clean_text(data.get("signature"), 0, 200, "Подпись", required=False),
            }

        with db.db_session() as conn:
            user = self.require_user(conn)
            billing.check_limit(conn, user["id"], "generations")
            check_global_daily_limit(conn)
            user_id = user["id"]
        check_gen_rate(user_id)

        result = ai.generate_card(input_data) if kind == "card" else ai.generate_review(input_data)

        with db.db_session() as conn:
            user = self.require_user(conn)
            billing.check_limit(conn, user["id"], "generations")
            generation = save_generation(conn, user, kind, marketplace, product_name, input_data, result)
            usage = billing.usage_for_user(conn, user["id"])
        self.send_json(200, {"generation": generation, "usage": usage})

    def handle_history_list(self, query: dict) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            kind = (query.get("type") or [""])[0].strip()
            try:
                limit = int((query.get("limit") or ["50"])[0])
            except ValueError:
                limit = 50
            limit = max(1, min(limit, 100))
            sql = (
                "SELECT id, type, marketplace, product_name, result_json, created_at "
                "FROM generations WHERE user_id = ?"
            )
            params: list = [user["id"]]
            if kind in ("card", "review"):
                sql += " AND type = ?"
                params.append(kind)
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
        items = []
        for row in rows:
            try:
                result = json.loads(row["result_json"])
            except json.JSONDecodeError:
                result = {}
            preview = (
                result.get("title") or result.get("shortDescription") or ""
                if row["type"] == "card"
                else result.get("reply") or ""
            )
            items.append(
                {
                    "id": row["id"],
                    "type": row["type"],
                    "marketplace": row["marketplace"],
                    "productName": row["product_name"],
                    "createdAt": row["created_at"],
                    "preview": str(preview)[:180],
                }
            )
        self.send_json(200, {"items": items})

    def handle_history_get(self, gen_id: int) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            row = conn.execute(
                "SELECT * FROM generations WHERE id = ? AND user_id = ?",
                (gen_id, user["id"]),
            ).fetchone()
        if not row:
            raise ApiError(404, "Генерация не найдена.")
        self.send_json(
            200,
            {
                "generation": {
                    "id": row["id"],
                    "type": row["type"],
                    "marketplace": row["marketplace"],
                    "productName": row["product_name"],
                    "createdAt": row["created_at"],
                    "input": json.loads(row["input_json"]),
                    "result": json.loads(row["result_json"]),
                }
            },
        )

    def handle_history_delete(self, gen_id: int) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.require_user(conn)
            cur = conn.execute(
                "DELETE FROM generations WHERE id = ? AND user_id = ?",
                (gen_id, user["id"]),
            )
            if cur.rowcount == 0:
                raise ApiError(404, "Генерация не найдена.")
        self.send_json(200, {"ok": True})

    # --- WB connection / sync ---

    def handle_wb_connect(self) -> None:
        self.check_origin()
        data = self.read_json()
        mode = str(data.get("mode") or "live").strip().lower()
        if mode not in ("live", "demo"):
            raise ApiError(400, "Недопустимый режим подключения.")
        if mode == "demo" and not config.DEMO_MODE_ENABLED:
            raise ApiError(403, "Демо-режим отключён.")
        if mode == "demo":
            adapter = wb.DemoWBAdapter()
            adapter.validate_key()
            credentials_encrypted = ""
            key_hint = "demo"
            title = "Wildberries (демо)"
        else:
            api_key = clean_text(data.get("apiKey"), 10, 500, "API-ключ")
            adapter = wb.WBAdapter(api_key)
            adapter.validate_key()
            credentials_encrypted = crypto.encrypt_secret(json.dumps({"api_key": api_key}, ensure_ascii=False))
            key_hint = crypto.secret_hint(api_key)
            title = "Wildberries"
        with db.db_session() as conn:
            user = self.require_user(conn)
            existing = get_connection(conn, user["id"])
            now = config.utcnow()
            if existing:
                if existing["mode"] != mode or existing["credentials_encrypted"] != credentials_encrypted:
                    conn.execute("DELETE FROM products WHERE connection_id = ?", (existing["id"],))
                conn.execute(
                    "UPDATE marketplace_connections SET mode = ?, title = ?, credentials_encrypted = ?, "
                    "key_hint = ?, status = 'active', last_error = NULL, updated_at = ? WHERE id = ?",
                    (mode, title, credentials_encrypted, key_hint, now, existing["id"]),
                )
                connection_id = existing["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO marketplace_connections(user_id, marketplace, mode, title, credentials_encrypted, "
                    "key_hint, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (user["id"], "wb", mode, title, credentials_encrypted, key_hint, "active", now, now),
                )
                connection_id = cur.lastrowid
            db.audit(conn, user["id"], "wb.connected", "connection", connection_id, {"mode": mode})
            row = conn.execute("SELECT * FROM marketplace_connections WHERE id = ?", (connection_id,)).fetchone()
        self.send_json(200, {"connection": connection_public(row)})

    def handle_wb_sync(self) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.require_user(conn)
            connection = get_connection(conn, user["id"])
            if not connection:
                raise ApiError(400, "Сначала подключите Wildberries.")
            effective = billing.effective_plan(conn, user["id"])
            max_products = effective["plan"]["max_products"]
            if max_products <= 0:
                raise ApiError(402, "Пробный период или подписка закончились. Выберите тариф, чтобы синхронизировать товары.")
            connection_dict = dict(connection)
            user_id = user["id"]
        try:
            adapter = wb.get_adapter(connection_dict)
            cards = adapter.list_products(max_products)
        except wb.WBError as exc:
            with db.db_session() as conn:
                conn.execute(
                    "UPDATE marketplace_connections SET status = 'error', last_error = ?, updated_at = ? WHERE id = ?",
                    (exc.message, config.utcnow(), connection_dict["id"]),
                )
            raise ApiError(exc.status if 400 <= exc.status < 500 else 502, exc.message)
        now = config.utcnow()
        with db.db_session() as conn:
            for card in cards:
                fields = health.product_fields_from_card(card)
                existing = conn.execute(
                    "SELECT id FROM products WHERE connection_id = ? AND external_id = ?",
                    (connection_dict["id"], fields["external_id"]),
                ).fetchone()
                if existing:
                    conn.execute(
                        "UPDATE products SET vendor_code = ?, title = ?, description = ?, brand = ?, "
                        "subject_id = ?, subject_name = ?, raw_json = ?, health_score = ?, health_issues_json = ?, "
                        "photos_json = ?, updated_at = ? WHERE id = ?",
                        (
                            fields["vendor_code"],
                            fields["title"],
                            fields["description"],
                            fields["brand"],
                            fields["subject_id"],
                            fields["subject_name"],
                            fields["raw_json"],
                            fields["health_score"],
                            fields["health_issues_json"],
                            fields["photos_json"],
                            now,
                            existing["id"],
                        ),
                    )
                else:
                    conn.execute(
                        "INSERT INTO products(user_id, connection_id, marketplace, external_id, vendor_code, title, "
                        "description, brand, subject_id, subject_name, raw_json, health_score, health_issues_json, "
                        "photos_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            user_id,
                            connection_dict["id"],
                            "wb",
                            fields["external_id"],
                            fields["vendor_code"],
                            fields["title"],
                            fields["description"],
                            fields["brand"],
                            fields["subject_id"],
                            fields["subject_name"],
                            fields["raw_json"],
                            fields["health_score"],
                            fields["health_issues_json"],
                            fields["photos_json"],
                            now,
                            now,
                        ),
                    )
            conn.execute(
                "UPDATE marketplace_connections SET status = 'active', last_sync_at = ?, last_error = NULL, "
                "updated_at = ? WHERE id = ?",
                (now, now, connection_dict["id"]),
            )
            db.audit(
                conn,
                user_id,
                "products.synced",
                "connection",
                connection_dict["id"],
                {"synced": len(cards), "maxProducts": max_products},
            )
            row = conn.execute("SELECT * FROM marketplace_connections WHERE id = ?", (connection_dict["id"],)).fetchone()
        self.send_json(
            200,
            {
                "synced": len(cards),
                "maxProducts": max_products,
                "truncated": len(cards) >= max_products,
                "connection": connection_public(row),
            },
        )

    def handle_wb_disconnect(self) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.require_user(conn)
            connection = get_connection(conn, user["id"])
            if not connection:
                raise ApiError(404, "Подключение не найдено.")
            conn.execute("DELETE FROM marketplace_connections WHERE id = ?", (connection["id"],))
            db.audit(conn, user["id"], "wb.disconnected", "connection", connection["id"], {})
        self.send_json(200, {"ok": True})

    # --- products / versions / publications ---

    def handle_products_list(self, query: dict) -> None:
        filter_name = (query.get("filter") or ["all"])[0].strip()
        search = (query.get("q") or [""])[0].strip().lower()
        with db.db_session() as conn:
            user = self.require_user(conn)
            rows = conn.execute(
                "SELECT * FROM products WHERE user_id = ? ORDER BY updated_at DESC, id DESC",
                (user["id"],),
            ).fetchall()
            items = []
            counts = {"all": 0, "problems": 0, "good": 0}
            for row in rows:
                version = latest_version(conn, row["id"])
                publication = latest_publication(conn, row["id"])
                item = product_public(row, version, publication)
                is_problem = row["health_score"] < 70 or any(
                    issue.get("severity") == "error" for issue in item["healthIssues"]
                )
                counts["all"] += 1
                counts["problems" if is_problem else "good"] += 1
                if filter_name == "problems" and not is_problem:
                    continue
                if filter_name == "good" and is_problem:
                    continue
                if search:
                    haystack = f"{row['title']} {row['vendor_code']} {row['external_id']}".lower()
                    if search not in haystack:
                        continue
                items.append(item)
            connection = get_connection(conn, user["id"])
        self.send_json(
            200,
            {
                "items": items,
                "counts": counts,
                "connection": connection_public(connection),
            },
        )

    def handle_product_get(self, product_id: int) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            product = get_product_or_404(conn, user["id"], product_id)
            versions = conn.execute(
                "SELECT * FROM product_versions WHERE product_id = ? ORDER BY version_no DESC, id DESC",
                (product_id,),
            ).fetchall()
            publications = conn.execute(
                "SELECT * FROM publications WHERE product_id = ? ORDER BY id DESC",
                (product_id,),
            ).fetchall()
            connection = get_connection(conn, user["id"])
            data = product_public(
                product,
                versions[0] if versions else None,
                publications[0] if publications else None,
                include_card=True,
            )
            data["versions"] = [version_public(row) for row in versions]
            data["publications"] = [publication_public(row) for row in publications]
            data["connection"] = connection_public(connection)
        self.send_json(200, {"product": data})

    def handle_product_generate(self, product_id: int) -> None:
        self.check_origin()
        data = self.read_json()
        with db.db_session() as conn:
            user = self.require_user(conn)
            product = get_product_or_404(conn, user["id"], product_id)
            billing.check_limit(conn, user["id"], "generations")
            check_global_daily_limit(conn)
            tone = normalize_tone(data.get("tone") or user["default_tone"], CARD_TONES, "Продающий")
            card = health.card_from_product_row(product)
            user_id = user["id"]
        check_gen_rate(user_id)
        result = ai.generate_wb_card(card, tone)
        now = config.utcnow()
        with db.db_session() as conn:
            user = self.require_user(conn)
            product = get_product_or_404(conn, user["id"], product_id)
            billing.check_limit(conn, user["id"], "generations")
            max_no = conn.execute(
                "SELECT COALESCE(MAX(version_no), 0) FROM product_versions WHERE product_id = ?",
                (product_id,),
            ).fetchone()[0]
            cur = conn.execute(
                "INSERT INTO product_versions(user_id, product_id, version_no, title, description, keywords_json, "
                "benefits_json, infographic_json, seo_title, checklist_json, result_json, status, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    user["id"],
                    product_id,
                    int(max_no) + 1,
                    result["title"],
                    result["description"],
                    json.dumps(result.get("keywords") or [], ensure_ascii=False),
                    json.dumps(result.get("benefits") or [], ensure_ascii=False),
                    json.dumps(result.get("infographic") or [], ensure_ascii=False),
                    result.get("seoTitle") or "",
                    json.dumps(result.get("checklist") or [], ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False),
                    "draft",
                    now,
                    now,
                ),
            )
            version_id = cur.lastrowid
            db.audit(
                conn,
                user["id"],
                "version.generated",
                "product_version",
                version_id,
                {"productId": product_id, "tone": tone},
            )
            version = conn.execute("SELECT * FROM product_versions WHERE id = ?", (version_id,)).fetchone()
            usage = billing.usage_for_user(conn, user["id"])
        self.send_json(200, {"version": version_public(version), "usage": usage})

    def handle_version_patch(self, version_id: int) -> None:
        self.check_origin()
        data = self.read_json()
        with db.db_session() as conn:
            user = self.require_user(conn)
            version = get_version_or_404(conn, user["id"], version_id)
            if version["status"] == "published":
                raise ApiError(400, "Версия уже опубликована. Сгенерируйте новую версию, чтобы изменить текст.")
            title = clean_text(data.get("title", version["title"]), 1, 200, "Заголовок")
            description = clean_text(data.get("description", version["description"]), 1, 6000, "Описание")
            now = config.utcnow()
            conn.execute(
                "UPDATE product_versions SET title = ?, description = ?, status = 'draft', updated_at = ? WHERE id = ?",
                (title, description, now, version_id),
            )
            db.audit(conn, user["id"], "version.updated", "product_version", version_id, {})
            version = conn.execute("SELECT * FROM product_versions WHERE id = ?", (version_id,)).fetchone()
        self.send_json(200, {"version": version_public(version)})

    def handle_version_publish(self, version_id: int) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.require_user(conn)
            version = get_version_or_404(conn, user["id"], version_id)
            product = get_product_or_404(conn, user["id"], version["product_id"])
            connection = get_connection(conn, user["id"])
            if not connection:
                raise ApiError(400, "Сначала подключите Wildberries.")
            validation = ai.validate_wb_card(version["title"], version["description"])
            if validation["errors"]:
                raise ApiError(400, "Исправьте ошибки перед публикацией: " + " ".join(validation["errors"]))
            idempotency_key = f"wb:{connection['id']}:{product['external_id']}:{version['id']}"
            existing = conn.execute(
                "SELECT * FROM publications WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            now = config.utcnow()
            request_json = json.dumps(
                {
                    "before": {"title": product["title"], "description": product["description"]},
                    "after": {"title": version["title"], "description": version["description"]},
                },
                ensure_ascii=False,
            )
            if existing and existing["status"] in ("queued", "publishing", "published", "verified"):
                publication = existing
            else:
                billing.check_limit(conn, user["id"], "publications")
                if existing:
                    conn.execute(
                        "UPDATE publications SET status = 'queued', attempts = 0, next_attempt_at = ?, error = NULL, "
                        "request_json = ?, updated_at = ? WHERE id = ?",
                        (now, request_json, now, existing["id"]),
                    )
                    publication_id = existing["id"]
                    action = "publication.requeued"
                else:
                    cur = conn.execute(
                        "INSERT INTO publications(user_id, product_id, version_id, connection_id, idempotency_key, "
                        "status, attempts, max_attempts, next_attempt_at, request_json, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            user["id"],
                            product["id"],
                            version["id"],
                            connection["id"],
                            idempotency_key,
                            "queued",
                            0,
                            config.PUBLISH_MAX_ATTEMPTS,
                            now,
                            request_json,
                            now,
                            now,
                        ),
                    )
                    publication_id = cur.lastrowid
                    action = "publication.queued"
                db.audit(
                    conn,
                    user["id"],
                    action,
                    "publication",
                    publication_id,
                    {"productId": product["id"], "versionId": version["id"]},
                )
                publication = conn.execute("SELECT * FROM publications WHERE id = ?", (publication_id,)).fetchone()
            usage = billing.usage_for_user(conn, user["id"])
            version_row = conn.execute("SELECT * FROM product_versions WHERE id = ?", (version_id,)).fetchone()
        self.send_json(
            200,
            {
                "publication": publication_public(publication),
                "version": version_public(version_row),
                "usage": usage,
            },
        )

    def handle_publication_get(self, publication_id: int) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            publication = get_publication_or_404(conn, user["id"], publication_id)
        self.send_json(200, {"publication": publication_public(publication)})

    def handle_publication_retry(self, publication_id: int) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.require_user(conn)
            publication = get_publication_or_404(conn, user["id"], publication_id)
            if publication["status"] not in ("failed", "mismatch"):
                raise ApiError(400, "Повторить можно только неудачную публикацию.")
            now = config.utcnow()
            conn.execute(
                "UPDATE publications SET status = 'queued', attempts = 0, next_attempt_at = ?, error = NULL, "
                "updated_at = ? WHERE id = ?",
                (now, now, publication_id),
            )
            conn.execute(
                "UPDATE product_versions SET status = 'draft', updated_at = ? WHERE id = ?",
                (now, publication["version_id"]),
            )
            db.audit(conn, user["id"], "publication.retried", "publication", publication_id, {})
            publication = conn.execute("SELECT * FROM publications WHERE id = ?", (publication_id,)).fetchone()
        self.send_json(200, {"publication": publication_public(publication)})

    def handle_publication_verify(self, publication_id: int) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.require_user(conn)
            publication = get_publication_or_404(conn, user["id"], publication_id)
            if publication["status"] not in ("published", "verified", "mismatch"):
                raise ApiError(400, "Публикация ещё не завершена.")
            product = get_product_or_404(conn, user["id"], publication["product_id"])
            version = get_version_or_404(conn, user["id"], publication["version_id"])
            connection = get_connection(conn, user["id"])
            if not connection:
                raise ApiError(400, "Подключение Wildberries не найдено.")
            connection_dict = dict(connection)
            product_dict = dict(product)
            version_dict = dict(version)
        try:
            adapter = wb.get_adapter(connection_dict)
            check = adapter.check_card(
                int(product_dict["external_id"]),
                version_dict["title"],
                version_dict["description"],
            )
        except wb.WBError as exc:
            raise ApiError(exc.status if 400 <= exc.status < 500 else 502, exc.message)
        now = config.utcnow()
        with db.db_session() as conn:
            if check.get("matched"):
                conn.execute(
                    "UPDATE publications SET status = 'verified', verified_at = ?, error = NULL, updated_at = ? WHERE id = ?",
                    (now, now, publication_id),
                )
                action = "publication.verified"
            else:
                conn.execute(
                    "UPDATE publications SET status = 'mismatch', error = ?, updated_at = ? WHERE id = ?",
                    (
                        "Изменения пока не применились в WB. Синхронизация карточки может занимать до 30 минут.",
                        now,
                        publication_id,
                    ),
                )
                action = "publication.mismatch"
            db.audit(conn, user["id"], action, "publication", publication_id, {"matched": bool(check.get("matched"))})
            publication = conn.execute("SELECT * FROM publications WHERE id = ?", (publication_id,)).fetchone()
        self.send_json(200, {"publication": publication_public(publication), "check": check})

    def handle_reports_summary(self) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            usage = billing.usage_for_user(conn, user["id"])
            products = conn.execute(
                "SELECT id, title, health_score FROM products WHERE user_id = ?", (user["id"],)
            ).fetchall()
            avg_health = round(sum(p["health_score"] for p in products) / len(products), 1) if products else 0
            problems = sum(1 for p in products if p["health_score"] < 70)
            pub_rows = conn.execute(
                "SELECT p.*, pr.title AS product_title, pr.external_id, v.title AS version_title "
                "FROM publications p JOIN products pr ON pr.id = p.product_id "
                "JOIN product_versions v ON v.id = p.version_id "
                "WHERE p.user_id = ? ORDER BY p.id DESC LIMIT 30",
                (user["id"],),
            ).fetchall()
            counts: dict[str, int] = {}
            recent = []
            for row in pub_rows:
                counts[row["status"]] = counts.get(row["status"], 0) + 1
                recent.append(
                    {
                        "id": row["id"],
                        "productId": row["product_id"],
                        "productTitle": row["product_title"],
                        "externalId": row["external_id"],
                        "versionTitle": row["version_title"],
                        "status": row["status"],
                        "attempts": row["attempts"],
                        "error": row["error"],
                        "createdAt": row["created_at"],
                        "publishedAt": row["published_at"],
                        "verifiedAt": row["verified_at"],
                    }
                )
            report_rows = conn.execute(
                "SELECT * FROM reports WHERE user_id = ? ORDER BY id DESC LIMIT 20", (user["id"],)
            ).fetchall()
            reports = []
            for row in report_rows:
                reports.append(
                    {
                        "id": row["id"],
                        "periodStart": row["period_start"],
                        "periodEnd": row["period_end"],
                        "metrics": json.loads(row["metrics_json"] or "{}"),
                        "changes": json.loads(row["changes_json"] or "[]"),
                        "createdAt": row["created_at"],
                    }
                )
        self.send_json(
            200,
            {
                "summary": {
                    "products": len(products),
                    "avgHealth": avg_health,
                    "problems": problems,
                    "publicationsByStatus": counts,
                    "usage": usage,
                },
                "recentPublications": recent,
                "reports": reports,
            },
        )

    # --- billing ---

    def handle_billing_get(self) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            payload = billing.billing_payload(conn, user)
        self.send_json(200, payload)

    def handle_billing_checkout(self) -> None:
        self.check_origin()
        data = self.read_json()
        plan_id = str(data.get("planId") or "").strip()
        with db.db_session() as conn:
            user = self.require_user(conn)
            payment = billing.create_checkout(conn, user, plan_id)
        self.send_json(200, {"payment": payment})

    def handle_billing_mock_complete(self) -> None:
        self.check_origin()
        data = self.read_json()
        try:
            payment_id = int(data.get("paymentId"))
        except (TypeError, ValueError):
            raise ApiError(400, "Не передан paymentId.")
        with db.db_session() as conn:
            user = self.require_user(conn)
            payment = billing.complete_mock_payment(conn, user["id"], payment_id)
            payload = billing.billing_payload(conn, user)
        self.send_json(200, {"payment": payment, "billing": payload})

    def handle_billing_status(self) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            effective = billing.effective_plan(conn, user["id"])
            sub = effective["subscription"]
        self.send_json(
            200,
            {
                "active": effective["active"],
                "expired": effective["expired"],
                "plan": effective["plan"]["id"],
                "planName": effective["plan"]["name"],
                "subscription": {
                    "status": sub["status"],
                    "currentPeriodEnd": sub["current_period_end"],
                },
            },
        )

    def handle_billing_poll(self, payment_id: int) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            result = billing.poll_payment_status(conn, user["id"], payment_id)
        self.send_json(200, result)

    def handle_selfwork_webhook(self) -> None:
        data = self.read_payload()
        with db.db_session() as conn:
            result = billing.handle_selfwork_webhook(conn, data)
        self.send_json(200, result)

    def handle_mock_pay_page(self, token: str) -> None:
        with db.db_session() as conn:
            user = self.current_user(conn)
            if not user:
                self.send_html(payment_error_page("Нужно войти в аккаунт, чтобы оплатить тариф."))
                return
            if not billing.mock_allowed():
                self.send_html(payment_error_page("Тестовый режим оплаты отключён."))
                return
            payment = conn.execute(
                "SELECT * FROM payments WHERE provider_payment_id = ? AND user_id = ? "
                "AND provider = 'mock' AND status = 'pending'",
                (token, user["id"]),
            ).fetchone()
            if not payment:
                self.send_html(payment_error_page("Платёж не найден или уже обработан."))
                return
            page = mock_pay_page(payment)
        self.send_html(page)

    def handle_mock_complete_form(self, token: str) -> None:
        self.check_origin()
        with db.db_session() as conn:
            user = self.current_user(conn)
            if not user:
                self.send_html(payment_error_page("Нужно войти в аккаунт, чтобы подтвердить оплату."))
                return
            try:
                billing.complete_mock_payment_by_token(conn, user["id"], token)
            except billing.BillingError as exc:
                self.send_html(payment_error_page(exc.message))
                return
        self.send_redirect("/payment/success")

    def handle_selfwork_pay_page(self, token: str) -> None:
        with db.db_session() as conn:
            user = self.current_user(conn)
            if not user:
                self.send_html(payment_error_page("Нужно войти в аккаунт, чтобы оплатить тариф."))
                return
            payment = conn.execute(
                "SELECT * FROM payments WHERE provider_payment_id = ? AND user_id = ? "
                "AND provider = 'selfwork' AND status = 'pending'",
                (token, user["id"]),
            ).fetchone()
            if not payment:
                self.send_html(payment_error_page("Платёж не найден или уже обработан."))
                return
        try:
            page = billing.SelfworkAdapter().init_page(payment)
        except billing.BillingError as exc:
            self.send_html(payment_error_page(exc.message))
            return
        self.send_html(page, csp=False)

    def handle_payment_page(self, path: str) -> None:
        kind = path.rsplit("/", 1)[-1]
        self.send_html(payment_result_page(kind))

    # --- support ---

    def handle_support_faq(self) -> None:
        with db.db_session() as conn:
            rows = conn.execute(
                "SELECT id, question, answer FROM faq WHERE published = 1 ORDER BY sort_order, id"
            ).fetchall()
        self.send_json(200, {"items": [dict(row) for row in rows]})

    def handle_support_tickets_list(self) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            rows = conn.execute(
                "SELECT t.id, t.subject, t.status, t.created_at, t.updated_at, "
                "(SELECT COUNT(*) FROM support_messages m WHERE m.ticket_id = t.id) AS messages_count, "
                "(SELECT body FROM support_messages m WHERE m.ticket_id = t.id ORDER BY m.id DESC LIMIT 1) AS last_message "
                "FROM support_tickets t WHERE t.user_id = ? ORDER BY t.updated_at DESC, t.id DESC",
                (user["id"],),
            ).fetchall()
        self.send_json(
            200,
            {
                "items": [
                    {
                        "id": row["id"],
                        "subject": row["subject"],
                        "status": row["status"],
                        "createdAt": row["created_at"],
                        "updatedAt": row["updated_at"],
                        "messagesCount": row["messages_count"],
                        "lastMessage": (row["last_message"] or "")[:160],
                    }
                    for row in rows
                ]
            },
        )

    def handle_support_ticket_create(self) -> None:
        self.check_origin()
        data = self.read_json()
        subject = clean_text(data.get("subject"), 3, 200, "Тема")
        message = clean_text(data.get("message"), 5, 4000, "Сообщение")
        now = config.utcnow()
        with db.db_session() as conn:
            user = self.require_user(conn)
            cur = conn.execute(
                "INSERT INTO support_tickets(user_id, subject, status, created_at, updated_at) VALUES (?,?,?,?,?)",
                (user["id"], subject, "open", now, now),
            )
            ticket_id = cur.lastrowid
            conn.execute(
                "INSERT INTO support_messages(ticket_id, user_id, role, body, created_at) VALUES (?,?,?,?,?)",
                (ticket_id, user["id"], "user", message, now),
            )
            db.audit(conn, user["id"], "support.ticket_created", "support_ticket", ticket_id, {})
            detail = ticket_detail(conn, ticket_id)
        self.send_json(201, detail)

    def handle_support_ticket_get(self, ticket_id: int) -> None:
        with db.db_session() as conn:
            user = self.require_user(conn)
            ticket = conn.execute(
                "SELECT id FROM support_tickets WHERE id = ? AND user_id = ?", (ticket_id, user["id"])
            ).fetchone()
            if not ticket:
                raise ApiError(404, "Обращение не найдено.")
            detail = ticket_detail(conn, ticket_id)
        self.send_json(200, detail)

    def handle_support_ticket_message(self, ticket_id: int) -> None:
        self.check_origin()
        data = self.read_json()
        body = clean_text(data.get("message"), 1, 4000, "Сообщение")
        now = config.utcnow()
        with db.db_session() as conn:
            user = self.require_user(conn)
            ticket = conn.execute(
                "SELECT * FROM support_tickets WHERE id = ? AND user_id = ?", (ticket_id, user["id"])
            ).fetchone()
            if not ticket:
                raise ApiError(404, "Обращение не найдено.")
            if ticket["status"] == "closed":
                raise ApiError(400, "Обращение закрыто. Создайте новое.")
            conn.execute(
                "INSERT INTO support_messages(ticket_id, user_id, role, body, created_at) VALUES (?,?,?,?,?)",
                (ticket_id, user["id"], "user", body, now),
            )
            conn.execute(
                "UPDATE support_tickets SET status = 'open', updated_at = ? WHERE id = ?", (now, ticket_id)
            )
            db.audit(conn, user["id"], "support.user_replied", "support_ticket", ticket_id, {})
            detail = ticket_detail(conn, ticket_id)
        self.send_json(200, detail)

    # --- admin ---

    def handle_admin_overview(self) -> None:
        with db.db_session() as conn:
            admin = self.require_admin(conn)
            now = config.utcnow()
            users_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            active_subs = conn.execute(
                "SELECT COUNT(*) FROM subscriptions WHERE status IN ('trialing','active') AND current_period_end > ?",
                (now,),
            ).fetchone()[0]
            payments_count = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
            publications_by_status = {
                row["status"]: row["cnt"]
                for row in conn.execute("SELECT status, COUNT(*) AS cnt FROM publications GROUP BY status").fetchall()
            }
            users = conn.execute(
                "SELECT u.id, u.email, u.name, u.created_at, u.plan, s.plan AS sub_plan, s.status AS sub_status, "
                "s.current_period_end, "
                "(SELECT COUNT(*) FROM products WHERE user_id = u.id) AS products_count, "
                "(SELECT COUNT(*) FROM product_versions WHERE user_id = u.id) AS generations_count, "
                "(SELECT COUNT(*) FROM publications WHERE user_id = u.id) AS publications_count "
                "FROM users u LEFT JOIN subscriptions s ON s.user_id = u.id ORDER BY u.id DESC LIMIT 100"
            ).fetchall()
            failed = conn.execute(
                "SELECT p.id, p.status, p.attempts, p.error, p.created_at, p.updated_at, "
                "pr.title AS product_title, pr.external_id, u.email "
                "FROM publications p JOIN products pr ON pr.id = p.product_id JOIN users u ON u.id = p.user_id "
                "WHERE p.status IN ('failed','mismatch') ORDER BY p.id DESC LIMIT 50"
            ).fetchall()
            tickets = conn.execute(
                "SELECT t.id, t.subject, t.status, t.created_at, t.updated_at, u.email, "
                "(SELECT COUNT(*) FROM support_messages WHERE ticket_id = t.id) AS messages_count "
                "FROM support_tickets t JOIN users u ON u.id = t.user_id ORDER BY t.updated_at DESC LIMIT 100"
            ).fetchall()
            audit_rows = conn.execute(
                "SELECT a.id, a.action, a.entity_type, a.entity_id, a.meta_json, a.created_at, u.email "
                "FROM audit_log a LEFT JOIN users u ON u.id = a.user_id ORDER BY a.id DESC LIMIT 100"
            ).fetchall()
            payments = conn.execute(
                "SELECT p.id, p.provider, p.amount, p.currency, p.status, p.plan, p.created_at, p.paid_at, u.email "
                "FROM payments p JOIN users u ON u.id = p.user_id ORDER BY p.id DESC LIMIT 50"
            ).fetchall()
        self.send_json(
            200,
            {
                "stats": {
                    "users": users_count,
                    "activeSubscriptions": active_subs,
                    "payments": payments_count,
                    "publicationsByStatus": publications_by_status,
                },
                "users": [dict(row) for row in users],
                "failedPublications": [dict(row) for row in failed],
                "tickets": [dict(row) for row in tickets],
                "payments": [dict(row) for row in payments],
                "audit": [
                    {
                        **{key: row[key] for key in ("id", "action", "entity_type", "entity_id", "created_at", "email")},
                        "meta": json.loads(row["meta_json"] or "{}"),
                    }
                    for row in audit_rows
                ],
            },
        )

    def handle_admin_publication_retry(self, publication_id: int) -> None:
        self.check_origin()
        with db.db_session() as conn:
            admin = self.require_admin(conn)
            publication = conn.execute("SELECT * FROM publications WHERE id = ?", (publication_id,)).fetchone()
            if not publication:
                raise ApiError(404, "Публикация не найдена.")
            if publication["status"] not in ("failed", "mismatch"):
                raise ApiError(400, "Повторить можно только неудачную публикацию.")
            now = config.utcnow()
            conn.execute(
                "UPDATE publications SET status = 'queued', attempts = 0, next_attempt_at = ?, error = NULL, "
                "updated_at = ? WHERE id = ?",
                (now, now, publication_id),
            )
            conn.execute(
                "UPDATE product_versions SET status = 'draft', updated_at = ? WHERE id = ?",
                (now, publication["version_id"]),
            )
            db.audit(conn, admin["id"], "admin.publication_retried", "publication", publication_id, {})
            publication = conn.execute("SELECT * FROM publications WHERE id = ?", (publication_id,)).fetchone()
        self.send_json(200, {"publication": publication_public(publication)})

    def handle_admin_ticket_get(self, ticket_id: int) -> None:
        with db.db_session() as conn:
            self.require_admin(conn)
            detail = ticket_detail(conn, ticket_id)
        self.send_json(200, detail)

    def handle_admin_ticket_reply(self, ticket_id: int) -> None:
        self.check_origin()
        data = self.read_json()
        body = clean_text(data.get("message"), 1, 4000, "Сообщение")
        now = config.utcnow()
        with db.db_session() as conn:
            admin = self.require_admin(conn)
            ticket = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if not ticket:
                raise ApiError(404, "Обращение не найдено.")
            conn.execute(
                "INSERT INTO support_messages(ticket_id, user_id, role, body, created_at) VALUES (?,?,?,?,?)",
                (ticket_id, admin["id"], "admin", body, now),
            )
            conn.execute(
                "UPDATE support_tickets SET status = 'pending', updated_at = ? WHERE id = ?", (now, ticket_id)
            )
            db.audit(conn, admin["id"], "admin.ticket_replied", "support_ticket", ticket_id, {})
            detail = ticket_detail(conn, ticket_id)
        self.send_json(200, detail)

    def handle_admin_ticket_status(self, ticket_id: int) -> None:
        self.check_origin()
        data = self.read_json()
        status = str(data.get("status") or "").strip()
        if status not in ("open", "pending", "closed"):
            raise ApiError(400, "Недопустимый статус обращения.")
        now = config.utcnow()
        with db.db_session() as conn:
            admin = self.require_admin(conn)
            ticket = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if not ticket:
                raise ApiError(404, "Обращение не найдено.")
            conn.execute(
                "UPDATE support_tickets SET status = ?, updated_at = ? WHERE id = ?", (status, now, ticket_id)
            )
            db.audit(conn, admin["id"], "admin.ticket_status", "support_ticket", ticket_id, {"status": status})
            detail = ticket_detail(conn, ticket_id)
        self.send_json(200, detail)

    # --- static ---

    def handle_static(self, path: str) -> None:
        if path in ("/payment/success", "/payment/return", "/payment/cancel"):
            self.handle_payment_page(path)
            return
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            if not rel or ".." in rel or rel.startswith("/"):
                raise ApiError(404, "Файл не найден.")
            file_path = (config.STATIC_DIR / rel).resolve()
            if not str(file_path).startswith(str(config.STATIC_DIR.resolve())) or not file_path.is_file():
                raise ApiError(404, "Файл не найден.")
            self.send_file(file_path)
            return
        if path in ("/", "/index.html") or not path.startswith("/api/"):
            index = config.STATIC_DIR / "index.html"
            if not index.is_file():
                raise ApiError(404, "Кабинет ещё не собран.")
            self.send_file(index)
            return
        raise ApiError(404, "Не найдено.")

    def send_file(self, file_path: Path) -> None:
        content = file_path.read_bytes()
        mime, _ = mimetypes.guess_type(str(file_path))
        if file_path.suffix == ".js":
            mime = "text/javascript"
        if file_path.suffix == ".css":
            mime = "text/css"
        if file_path.suffix == ".svg":
            mime = "image/svg+xml"
        mime = mime or "application/octet-stream"
        is_text = mime.startswith("text/") or mime in ("application/json", "image/svg+xml")
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if is_text else mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        if file_path.suffix == ".html":
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
            )
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.end_headers()
        self.wfile.write(content)


def main() -> None:
    db.init_db()
    worker = PublicationWorker()
    worker.start()
    server = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    logger.info(
        "Seller AI cabinet listening on http://%s:%s (db=%s, payment=%s, wb_sandbox=%s)",
        config.HOST,
        config.PORT,
        config.DB_PATH,
        config.PAYMENT_PROVIDER,
        config.WB_USE_SANDBOX,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        worker.stop()
        server.server_close()


if __name__ == "__main__":
    main()
