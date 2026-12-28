"""Тарифы, лимиты и биллинг: тестовый провайдер и Сам.Эквайринг (Самозанятые.рф)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import config
import db

logger = logging.getLogger("billing")


class BillingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class LimitError(BillingError):
    pass


class PaymentNotConfigured(BillingError):
    def __init__(self, message: str):
        super().__init__(503, message)


PLANS = {
    "trial": {
        "id": "trial",
        "name": "Пробный",
        "price": 0,
        "days": 14,
        "max_products": 10,
        "max_generations": 20,
        "max_publications": 5,
        "description": "14 дней, чтобы попробовать",
        "features": [
            "До 10 товаров",
            "20 генераций карточек",
            "5 публикаций в WB",
            "Демо-режим без API-ключа",
        ],
    },
    "starter": {
        "id": "starter",
        "name": "Старт",
        "price": 1900,
        "days": 30,
        "max_products": 50,
        "max_generations": 200,
        "max_publications": 100,
        "description": "Для небольшого магазина",
        "features": [
            "До 50 товаров",
            "200 генераций в месяц",
            "100 публикаций в WB",
            "История версий и отчёты",
        ],
    },
    "pro": {
        "id": "pro",
        "name": "Про",
        "price": 2900,
        "days": 30,
        "max_products": 200,
        "max_generations": 1000,
        "max_publications": 500,
        "description": "Для растущего ассортимента",
        "features": [
            "До 200 товаров",
            "1000 генераций в месяц",
            "500 публикаций в WB",
            "Приоритетная поддержка",
        ],
    },
    "expired": {
        "id": "expired",
        "name": "Истёк",
        "price": 0,
        "days": 0,
        "max_products": 0,
        "max_generations": 0,
        "max_publications": 0,
        "description": "Период действия тарифа закончился",
        "features": [],
    },
}


def get_subscription(conn, user_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM subscriptions WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def effective_plan(conn, user_id: int) -> dict:
    db.ensure_trial_subscription(conn, user_id)
    sub = get_subscription(conn, user_id)
    now = config.utcnow()
    plan = PLANS.get(sub["plan"], PLANS["trial"])
    active = sub["status"] in ("trialing", "active", "past_due", "canceled") and sub["current_period_end"] > now
    if not active:
        return {"plan": PLANS["expired"], "subscription": sub, "active": False, "expired": True}
    return {"plan": plan, "subscription": sub, "active": True, "expired": False}


def count_generations(conn, user_id: int, since: str) -> int:
    product_versions = conn.execute(
        "SELECT COUNT(*) FROM product_versions WHERE user_id = ? AND created_at >= ?",
        (user_id, since),
    ).fetchone()[0]
    manual = conn.execute(
        "SELECT COUNT(*) FROM generations WHERE user_id = ? AND created_at >= ?",
        (user_id, since),
    ).fetchone()[0]
    return int(product_versions) + int(manual)


def count_publications(conn, user_id: int, since: str) -> int:
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM publications WHERE user_id = ? AND created_at >= ?",
            (user_id, since),
        ).fetchone()[0]
    )


def count_products(conn, user_id: int) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (user_id,)).fetchone()[0])


def usage_for_user(conn, user_id: int) -> dict:
    effective = effective_plan(conn, user_id)
    plan = effective["plan"]
    sub = effective["subscription"]
    since = sub["current_period_start"]
    return {
        "plan": plan["id"],
        "planName": plan["name"],
        "active": effective["active"],
        "expired": effective["expired"],
        "periodStart": sub["current_period_start"],
        "periodEnd": sub["current_period_end"],
        "generationsUsed": count_generations(conn, user_id, since),
        "generationsLimit": plan["max_generations"],
        "publicationsUsed": count_publications(conn, user_id, since),
        "publicationsLimit": plan["max_publications"],
        "productsUsed": count_products(conn, user_id),
        "productsLimit": plan["max_products"],
    }


def check_limit(conn, user_id: int, kind: str) -> dict:
    effective = effective_plan(conn, user_id)
    if effective["expired"]:
        raise LimitError(402, "Пробный период или подписка закончились. Выберите тариф, чтобы продолжить.")
    plan = effective["plan"]
    sub = effective["subscription"]
    since = sub["current_period_start"]
    if kind == "products":
        used = count_products(conn, user_id)
        limit = plan["max_products"]
        if used >= limit:
            raise LimitError(
                402,
                f"На тарифе «{plan['name']}» доступно {limit} товаров. Обновите тариф, чтобы синхронизировать больше.",
            )
    elif kind == "generations":
        used = count_generations(conn, user_id, since)
        limit = plan["max_generations"]
        if used >= limit:
            raise LimitError(
                402,
                f"Лимит генераций на тарифе «{plan['name']}» исчерпан ({limit}). Обновите тариф или дождитесь нового периода.",
            )
    elif kind == "publications":
        used = count_publications(conn, user_id, since)
        limit = plan["max_publications"]
        if used >= limit:
            raise LimitError(
                402,
                f"Лимит публикаций на тарифе «{plan['name']}» исчерпан ({limit}). Обновите тариф или дождитесь нового периода.",
            )
    return effective


# --------------------------------------------------------------------------- #
# Платёжный слой: mock и Сам.Эквайринг (Самозанятые.рф / selfwork)
# --------------------------------------------------------------------------- #

def get_provider() -> str:
    provider = (config.PAYMENT_PROVIDER or "mock").strip().lower()
    return provider if provider in ("mock", "selfwork") else "mock"


def mock_allowed() -> bool:
    """Тестовые маршруты доступны только при явном mock или локальной разработке.

    Если на сервере забыли задать PAYMENT_PROVIDER, бесплатная подписка не должна
    открываться всем желающим.
    """
    if get_provider() != "mock":
        return False
    explicit = os.environ.get("PAYMENT_PROVIDER", "").strip().lower() == "mock"
    local_dev = config.PUBLIC_APP_URL.startswith(("http://127.0.0.1", "http://localhost"))
    return explicit or local_dev


def _payment_url(payment) -> str:
    token = payment["provider_payment_id"]
    if not token:
        return ""
    if payment["provider"] == "selfwork":
        return f"{config.PUBLIC_APP_URL}/api/billing/selfwork/pay/{token}"
    if payment["provider"] == "mock":
        return f"{config.PUBLIC_APP_URL}/api/billing/mock/pay/{token}"
    return payment["confirmation_url"] or ""


def _payment_public(row) -> dict:
    return {
        "id": row["id"],
        "provider": row["provider"],
        "providerPaymentId": row["provider_payment_id"],
        "amount": row["amount"],
        "currency": row["currency"],
        "status": row["status"],
        "plan": row["plan"],
        "confirmationUrl": row["confirmation_url"],
        "paymentUrl": _payment_url(row),
        "createdAt": row["created_at"],
        "paidAt": row["paid_at"],
    }


def list_payments(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM payments WHERE user_id = ? ORDER BY id DESC LIMIT 50", (user_id,)
    ).fetchall()
    return [_payment_public(row) for row in rows]


def pending_payment_for(conn, user_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM payments WHERE user_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if not row:
        return None
    created = config.parse_iso(row["created_at"])
    if created and datetime.now(timezone.utc) - created > timedelta(days=3):
        return None
    return _payment_public(row)


def activate_subscription(
    conn,
    user_id: int,
    plan_id: str,
    payment_id: int | None = None,
    provider: str = "manual",
    provider_sub_id: str | None = None,
) -> None:
    plan = PLANS.get(plan_id)
    if not plan or plan_id in ("trial", "expired"):
        raise BillingError(400, "Неизвестный тариф.")
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat(timespec="seconds")
    existing = get_subscription(conn, user_id)
    start = now_iso
    end_dt = now + timedelta(days=plan["days"])
    if existing:
        current_end = config.parse_iso(existing["current_period_end"])
        if current_end and current_end > now and existing["status"] in ("active", "trialing", "past_due", "canceled"):
            start = existing["current_period_start"]
            end_dt = current_end + timedelta(days=plan["days"])
        conn.execute(
            "UPDATE subscriptions SET plan = ?, status = 'active', current_period_start = ?, "
            "current_period_end = ?, provider = ?, provider_sub_id = ?, updated_at = ? WHERE user_id = ?",
            (
                plan_id,
                start,
                end_dt.isoformat(timespec="seconds"),
                provider,
                provider_sub_id,
                now_iso,
                user_id,
            ),
        )
    else:
        conn.execute(
            "INSERT INTO subscriptions(user_id, plan, status, current_period_start, current_period_end, "
            "provider, provider_sub_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                user_id,
                plan_id,
                "active",
                start,
                end_dt.isoformat(timespec="seconds"),
                provider,
                provider_sub_id,
                now_iso,
                now_iso,
            ),
        )
    conn.execute(
        "UPDATE users SET plan = ?, generation_limit = ? WHERE id = ?",
        (plan_id, plan["max_generations"], user_id),
    )
    db.audit(
        conn,
        user_id,
        "billing.activated",
        "subscription",
        user_id,
        {"plan": plan_id, "paymentId": payment_id, "provider": provider},
    )


def fulfill_payment(conn, payment, provider: str = "") -> bool:
    """Идемпотентно подтверждает платёж и активирует/продлевает подписку."""
    if payment["status"] != "pending":
        return False
    plan = PLANS.get(payment["plan"])
    if not plan or plan["id"] in ("trial", "expired"):
        return False
    now = config.utcnow()
    claimed = conn.execute(
        "UPDATE payments SET status = 'succeeded', paid_at = ? WHERE id = ? AND status = 'pending'",
        (now, payment["id"]),
    )
    if claimed.rowcount != 1:
        return False
    activate_subscription(
        conn,
        payment["user_id"],
        plan["id"],
        payment["id"],
        provider or payment["provider"],
        payment["provider_payment_id"],
    )
    return True


def _amount_kopecks(raw) -> int | None:
    if raw is None:
        return None
    text = str(raw).strip().replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        if "." in text:
            return int(round(float(text) * 100))
        return int(text)
    except ValueError:
        return None


def _amount_mismatch(payment, amount) -> bool:
    got = _amount_kopecks(amount)
    if got is None:
        return False
    expected = int(round(payment["amount"] * 100))
    return got != expected


def _find_field(data: dict, *keys):
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    for value in data.values():
        if isinstance(value, dict):
            hit = _find_field(value, *keys)
            if hit is not None:
                return hit
    return None


class SelfworkAdapter:
    """Адаптер «Сам.Эквайринг» (Самозанятые.рф / selfwork).

    Документация: https://docs.selfwork.ru/api/acquiring
      * init: POST /merchant/v1/init, form-urlencoded, Origin/Referer,
        order_id, amount (копейки), signature, info[0..5][name|quantity|amount].
        Ответ — HTML-страница «Смарт-оплаты».
      * status: GET /merchant/v1/status?order_id=..., Basic Auth merchant:api_key.
      * webhook: payment.succeeded, поле signature.

    Алгоритм подписи подтверждён тестовым init на одобренном магазине:
      sha256(order_id + amount + info[*]name + info[*]quantity + info[*]amount + api_key)
    Флаг SELFWORK_SIGNATURE_CONFIRMED=1 защищает от запуска с непроверенной
    конфигурацией.
    """

    def _cfg(self):
        api_key = config.SELFWORK_API_KEY
        merchant = config.SELFWORK_MERCHANT_ID
        if not (api_key and merchant):
            raise PaymentNotConfigured(
                "Сам.Эквайринг не настроен: нужны SELFWORK_MERCHANT_ID и SELFWORK_API_KEY. "
                "Пока работает PAYMENT_PROVIDER=mock."
            )
        return api_key, merchant

    def _site_headers(self) -> dict:
        site = (config.SELFWORK_SITE_URL or "").strip().rstrip("/")
        if not site:
            raise PaymentNotConfigured(
                "Нужен SELFWORK_SITE_URL (домен магазина, например https://seller.example.ru) — "
                "его передают в заголовках Origin/Referer."
            )
        return {
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": site + "/",
            "Referer": site.split("://", 1)[-1],
        }

    def ensure_configured(self) -> None:
        self._cfg()
        self._site_headers()
        if config.SELFWORK_SIGNATURE_CONFIRMED != "1":
            raise PaymentNotConfigured(
                "Алгоритм подписи Сам.Эквайринга не подтверждён. Подтвердите его у провайдера "
                "или успешным тестовым init и установите SELFWORK_SIGNATURE_CONFIRMED=1."
            )

    def _signature(self, order_id: str, amount: str, items: list[tuple[str, str, str]], api_key: str) -> str:
        parts = [order_id, amount]
        for name, qty, amt in items:
            parts += [name, qty, amt]
        parts.append(api_key)
        return hashlib.sha256("".join(parts).encode("utf-8")).hexdigest()

    def init_page(self, payment) -> str:
        self.ensure_configured()
        api_key, _merchant = self._cfg()
        plan = PLANS.get(payment["plan"]) or {"name": "Подписка"}
        order_id = str(payment["id"])
        amount = str(int(round(payment["amount"] * 100)))
        items = [(f"Доступ к сервису Селлер-ИИ: тариф «{plan['name']}»", "1", amount)]
        signature = self._signature(order_id, amount, items, api_key)
        form = [
            ("order_id", order_id),
            ("amount", amount),
            ("signature", signature),
            ("info[0][name]", items[0][0]),
            ("info[0][quantity]", items[0][1]),
            ("info[0][amount]", items[0][2]),
        ]
        req = urllib.request.Request(
            config.SELFWORK_API_BASE + "/init",
            data=urllib.parse.urlencode(form).encode(),
            headers=self._site_headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise BillingError(502, f"Сам.Эквайринг вернул HTTP {exc.code}: {body[:300]}") from exc
        except Exception as exc:  # noqa: BLE001
            raise BillingError(502, f"Не удалось связаться с Сам.Эквайрингом: {exc}") from exc

    def status(self, order_id: str) -> dict:
        api_key, merchant = self._cfg()
        creds = base64.b64encode(f"{merchant}:{api_key}".encode()).decode()
        url = f"{config.SELFWORK_API_BASE}/status?order_id={urllib.parse.quote(order_id)}"
        req = urllib.request.Request(url, headers={"Authorization": f"Basic {creds}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 400 and "operation-not-found" in body:
                return {"status": "not_found", "raw": body[:300]}
            raise BillingError(502, f"Сам.Эквайринг status вернул HTTP {exc.code}: {body[:300]}") from exc
        except Exception as exc:  # noqa: BLE001
            raise BillingError(502, f"Не удалось связаться с Сам.Эквайрингом: {exc}") from exc
        try:
            return json.loads(data)
        except ValueError as exc:
            raise BillingError(502, f"Сам.Эквайринг status: не JSON: {data[:300]}") from exc

    def verify_webhook(self, order_id, amount, signature) -> bool:
        api_key, _merchant = self._cfg()
        if not signature:
            return False
        candidate = hashlib.sha256(f"{order_id}{amount}{api_key}".encode("utf-8")).hexdigest()
        return hmac.compare_digest(str(signature).strip().lower(), candidate.lower())


class MockAdapter:
    def create_payment_url(self, payment) -> str:
        return _payment_url(payment)

    def complete(self, conn, payment) -> bool:
        return fulfill_payment(conn, payment, provider="mock")


def provider_adapter():
    if get_provider() == "selfwork":
        return SelfworkAdapter()
    return MockAdapter()


def create_checkout(conn, user, plan_id: str) -> dict:
    plan = PLANS.get(plan_id)
    if not plan or plan_id in ("trial", "expired"):
        raise BillingError(400, "Выберите тариф «Старт» или «Про».")
    provider = get_provider()
    if provider == "selfwork":
        SelfworkAdapter().ensure_configured()
    elif not mock_allowed():
        raise BillingError(503, "Тестовый режим оплаты отключён. Настройте Сам.Эквайринг.")
    now = config.utcnow()
    token = secrets.token_urlsafe(16)
    idempotency_key = f"{provider}:{user['id']}:{plan_id}:{secrets.token_hex(8)}"
    payment_url = (
        f"{config.PUBLIC_APP_URL}/api/billing/selfwork/pay/{token}"
        if provider == "selfwork"
        else f"{config.PUBLIC_APP_URL}/api/billing/mock/pay/{token}"
    )
    cur = conn.execute(
        "INSERT INTO payments(user_id, provider, provider_payment_id, amount, currency, status, plan, "
        "idempotency_key, confirmation_url, created_at, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            user["id"],
            provider,
            token,
            plan["price"],
            "RUB",
            "pending",
            plan_id,
            idempotency_key,
            payment_url,
            now,
            json.dumps({"provider": provider, "paymentUrl": payment_url}, ensure_ascii=False),
        ),
    )
    payment_id = cur.lastrowid
    db.audit(conn, user["id"], "billing.checkout", "payment", payment_id, {"plan": plan_id, "provider": provider})
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    return _payment_public(row)


def complete_mock_payment(conn, user_id: int, payment_id: int) -> dict:
    if not mock_allowed():
        raise BillingError(403, "Тестовый платёж отключён: используется Сам.Эквайринг.")
    row = conn.execute(
        "SELECT * FROM payments WHERE id = ? AND user_id = ?", (payment_id, user_id)
    ).fetchone()
    if not row:
        raise BillingError(404, "Платёж не найден.")
    if row["provider"] != "mock":
        raise BillingError(400, "Этот платёж нельзя подтвердить тестовым способом.")
    fulfill_payment(conn, row, provider="mock")
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    return _payment_public(row)


def complete_mock_payment_by_token(conn, user_id: int, token: str) -> dict:
    if not mock_allowed():
        raise BillingError(403, "Тестовый платёж отключён: используется Сам.Эквайринг.")
    row = conn.execute(
        "SELECT * FROM payments WHERE provider_payment_id = ? AND user_id = ? AND provider = 'mock'",
        (token, user_id),
    ).fetchone()
    if not row:
        raise BillingError(404, "Платёж не найден.")
    fulfill_payment(conn, row, provider="mock")
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (row["id"],)).fetchone()
    return _payment_public(row)


def handle_selfwork_webhook(conn, payload: dict) -> dict:
    if get_provider() != "selfwork":
        raise BillingError(501, "Webhook Сам.Эквайринга не настроен.")
    data = payload if isinstance(payload, dict) else {}
    order_id = _find_field(data, "order_id", "orderId")
    amount = _find_field(data, "amount")
    signature = _find_field(data, "signature")
    status = _find_field(data, "status")
    event = _find_field(data, "event", "type")
    if not order_id:
        raise BillingError(400, "Нет order_id.")
    adapter = SelfworkAdapter()
    try:
        ok_sig = adapter.verify_webhook(order_id, amount, signature)
    except BillingError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.error("Webhook selfwork: ошибка проверки: %s", exc)
        raise BillingError(500, "Ошибка проверки подписи.") from exc
    if not ok_sig:
        logger.warning("Webhook selfwork: неверная подпись order_id=%s amount=%s", order_id, amount)
        raise BillingError(403, "Неверная подпись уведомления.")
    paid = str(status).lower() == "succeeded" or "succeeded" in str(event).lower()
    if not paid:
        return {"ok": True, "ignored": True}
    try:
        payment_id = int(order_id)
    except (TypeError, ValueError):
        return {"ok": True, "ignored": True}
    payment = conn.execute(
        "SELECT * FROM payments WHERE id = ? AND provider = 'selfwork'", (payment_id,)
    ).fetchone()
    if not payment:
        logger.info("Webhook selfwork: платёж %s не найден (игнор)", payment_id)
        return {"ok": True, "ignored": True}
    if _amount_mismatch(payment, amount):
        logger.warning(
            "Webhook selfwork: СУММА НЕ СОВПАЛА, платёж %s: пришло %r (ожидали %s коп.), тариф %s (%s ₽)%s",
            payment_id,
            amount,
            int(round(payment["amount"] * 100)),
            payment["plan"],
            payment["amount"],
            " — оплата отклонена (строгий режим)" if config.SELFWORK_AMOUNT_ENFORCE else " — оплата принята (режим наблюдения)",
        )
        if config.SELFWORK_AMOUNT_ENFORCE:
            raise BillingError(409, "Сумма платежа не совпала с тарифом.")
    fulfill_payment(conn, payment, provider="selfwork")
    logger.info("Webhook selfwork: платёж %s активирован", payment_id)
    return {"ok": True}


def poll_payment_status(conn, user_id: int, payment_id: int) -> dict:
    if get_provider() != "selfwork":
        raise BillingError(400, "Проверка статуса доступна только для Сам.Эквайринга.")
    payment = conn.execute(
        "SELECT * FROM payments WHERE id = ? AND user_id = ?", (payment_id, user_id)
    ).fetchone()
    if not payment:
        raise BillingError(404, "Платёж не найден.")
    data = SelfworkAdapter().status(str(payment["id"]))
    state = str(data.get("status", "unknown"))
    if state == "succeeded":
        fulfill_payment(conn, payment, provider="selfwork")
        payment = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    return {
        "paymentId": payment["id"],
        "providerStatus": state,
        "localStatus": payment["status"],
    }


def reconcile_pending_payments(conn, min_age_minutes: int = 10, dry_run: bool = False) -> dict:
    provider = get_provider()
    if provider != "selfwork":
        return {"provider": provider, "confirmed": [], "abandoned": [], "skipped": "сверка нужна только для selfwork"}
    now = datetime.now(timezone.utc)
    threshold = now - timedelta(minutes=min_age_minutes)
    pending = conn.execute(
        "SELECT * FROM payments WHERE status = 'pending' AND provider = 'selfwork' ORDER BY id"
    ).fetchall()
    adapter = SelfworkAdapter()
    confirmed, abandoned = [], []
    for payment in pending:
        created = config.parse_iso(payment["created_at"])
        if created and created > threshold:
            continue
        try:
            data = adapter.status(str(payment["id"]))
        except BillingError as exc:
            logger.warning("Сверка: платёж #%s — провайдер недоступен: %s", payment["id"], exc.message)
            continue
        state = str(data.get("status", "unknown"))
        age_hours = (now - created).total_seconds() / 3600 if created else 0
        if state == "succeeded":
            if not dry_run:
                fulfill_payment(conn, payment, provider="selfwork")
            confirmed.append({"id": payment["id"], "userId": payment["user_id"], "amount": payment["amount"]})
        elif age_hours >= 24:
            if not dry_run:
                conn.execute("UPDATE payments SET status = 'failed' WHERE id = ?", (payment["id"],))
            abandoned.append({"id": payment["id"], "userId": payment["user_id"], "amount": payment["amount"]})
    return {"provider": provider, "confirmed": confirmed, "abandoned": abandoned}


def refund_payment(conn, payment_id: int | None = None, email: str | None = None, note: str = "") -> dict:
    if payment_id is not None:
        payment = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
        if not payment:
            raise BillingError(404, "Платёж не найден.")
        user = conn.execute("SELECT * FROM users WHERE id = ?", (payment["user_id"],)).fetchone()
    elif email:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
        if not user:
            raise BillingError(404, "Пользователь не найден.")
        payment = conn.execute(
            "SELECT * FROM payments WHERE user_id = ? AND status = 'succeeded' ORDER BY id DESC LIMIT 1",
            (user["id"],),
        ).fetchone()
        if not payment:
            raise BillingError(404, "У пользователя нет успешных платежей.")
    else:
        raise BillingError(400, "Укажите payment_id или email.")
    if payment["status"] != "succeeded":
        raise BillingError(400, f"Платёж #{payment['id']} в статусе «{payment['status']}» — возврат возможен только для succeeded.")
    conn.execute("UPDATE payments SET status = 'refunded' WHERE id = ?", (payment["id"],))
    sub = conn.execute(
        "SELECT * FROM subscriptions WHERE user_id = ? AND status = 'active'", (user["id"],)
    ).fetchone()
    if sub:
        now = config.utcnow()
        conn.execute(
            "UPDATE subscriptions SET status = 'canceled', current_period_end = ?, updated_at = ? WHERE user_id = ?",
            (now, now, user["id"]),
        )
    db.audit(conn, user["id"], "billing.refunded", "payment", payment["id"], {"note": note})
    return {
        "paymentId": payment["id"],
        "userId": user["id"],
        "email": user["email"],
        "amount": payment["amount"],
        "subscriptionClosed": bool(sub),
    }


def billing_payload(conn, user) -> dict:
    effective = effective_plan(conn, user["id"])
    plan = effective["plan"]
    sub = effective["subscription"]
    plans = []
    for plan_id in ("trial", "starter", "pro"):
        item = dict(PLANS[plan_id])
        item["current"] = plan_id == plan["id"]
        item["available"] = plan_id in ("starter", "pro")
        plans.append(item)
    provider = get_provider()
    return {
        "subscription": {
            "plan": sub["plan"],
            "status": sub["status"],
            "currentPeriodStart": sub["current_period_start"],
            "currentPeriodEnd": sub["current_period_end"],
            "active": effective["active"],
            "expired": effective["expired"],
        },
        "plan": plan,
        "usage": usage_for_user(conn, user["id"]),
        "plans": plans,
        "payments": list_payments(conn, user["id"]),
        "pendingPayment": pending_payment_for(conn, user["id"]),
        "provider": provider,
        "mockAllowed": mock_allowed(),
        "selfworkConfigured": bool(
            config.SELFWORK_MERCHANT_ID
            and config.SELFWORK_API_KEY
            and config.SELFWORK_SITE_URL
            and config.SELFWORK_SIGNATURE_CONFIRMED == "1"
        ),
    }
