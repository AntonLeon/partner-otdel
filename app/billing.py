"""Тарифы, лимиты и биллинг: тестовый провайдер и ЮKassa."""

from __future__ import annotations

import base64
import json
import secrets
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import config
import db


class BillingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class LimitError(BillingError):
    pass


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


def _yookassa_auth() -> str:
    raw = f"{config.YOOKASSA_SHOP_ID}:{config.YOOKASSA_SECRET_KEY}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _yookassa_request(method: str, path: str, payload: dict | None = None, idempotence_key: str | None = None) -> dict:
    if not config.YOOKASSA_SHOP_ID or not config.YOOKASSA_SECRET_KEY:
        raise BillingError(503, "ЮKassa не настроена: добавьте YOOKASSA_SHOP_ID и YOOKASSA_SECRET_KEY.")
    url = config.YOOKASSA_API_URL + path
    headers = {
        "Authorization": _yookassa_auth(),
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if idempotence_key:
        headers["Idempotence-Key"] = idempotence_key
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise BillingError(502, f"ЮKassa вернула ошибку {exc.code}: {body[:200]}") from exc
    except Exception as exc:  # noqa: BLE001
        raise BillingError(502, f"Не удалось связаться с ЮKassa: {exc}") from exc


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
        "createdAt": row["created_at"],
        "paidAt": row["paid_at"],
    }


def list_payments(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM payments WHERE user_id = ? ORDER BY id DESC LIMIT 50", (user_id,)
    ).fetchall()
    return [_payment_public(row) for row in rows]


def activate_subscription(conn, user_id: int, plan_id: str, payment_id: int | None = None) -> None:
    plan = PLANS.get(plan_id)
    if not plan or plan_id == "expired":
        raise BillingError(400, "Неизвестный тариф.")
    now = datetime.now(timezone.utc)
    start = now.isoformat(timespec="seconds")
    end = (now + timedelta(days=plan["days"])).isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO subscriptions(user_id, plan, status, current_period_start, current_period_end, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET plan = excluded.plan, status = 'active', "
        "current_period_start = excluded.current_period_start, current_period_end = excluded.current_period_end, "
        "updated_at = excluded.updated_at",
        (user_id, plan_id, "active", start, end, start, start),
    )
    conn.execute(
        "UPDATE users SET plan = ?, generation_limit = ? WHERE id = ?",
        (plan_id, plan["max_generations"], user_id),
    )
    db.audit(conn, user_id, "billing.activated", "subscription", user_id, {"plan": plan_id, "paymentId": payment_id})


def create_checkout(conn, user, plan_id: str) -> dict:
    plan = PLANS.get(plan_id)
    if not plan or plan_id in ("trial", "expired"):
        raise BillingError(400, "Выберите тариф «Старт» или «Про».")
    provider = config.PAYMENT_PROVIDER
    if provider == "yookassa" and not (config.YOOKASSA_SHOP_ID and config.YOOKASSA_SECRET_KEY):
        provider = "mock"
    if provider not in ("mock", "yookassa"):
        raise BillingError(503, "Платёжный провайдер не настроен.")
    now = config.utcnow()
    idempotency_key = f"{provider}:{user['id']}:{plan_id}:{secrets.token_hex(8)}"
    cur = conn.execute(
        "INSERT INTO payments(user_id, provider, amount, currency, status, plan, idempotency_key, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (user["id"], provider, plan["price"], "RUB", "pending", plan_id, idempotency_key, now),
    )
    payment_id = cur.lastrowid
    if provider == "mock":
        provider_payment_id = f"mock_{secrets.token_hex(8)}"
        confirmation_url = f"{config.PUBLIC_APP_URL}/?mock_payment={payment_id}"
        conn.execute(
            "UPDATE payments SET provider_payment_id = ?, confirmation_url = ?, raw_json = ? WHERE id = ?",
            (
                provider_payment_id,
                confirmation_url,
                json.dumps({"provider": "mock", "note": "Тестовый платёж, деньги не списываются."}, ensure_ascii=False),
                payment_id,
            ),
        )
    else:
        response = _yookassa_request(
            "POST",
            "/payments",
            {
                "amount": {"value": f"{plan['price']}.00", "currency": "RUB"},
                "capture": True,
                "confirmation": {
                    "type": "redirect",
                    "return_url": f"{config.PUBLIC_APP_URL}/?billing=success",
                },
                "description": f"Селлер-ИИ: тариф «{plan['name']}» на 30 дней",
                "metadata": {"user_id": str(user["id"]), "plan": plan_id, "payment_id": str(payment_id)},
            },
            idempotence_key=idempotency_key,
        )
        provider_payment_id = response.get("id")
        confirmation_url = (response.get("confirmation") or {}).get("confirmation_url")
        conn.execute(
            "UPDATE payments SET provider_payment_id = ?, confirmation_url = ?, raw_json = ? WHERE id = ?",
            (
                provider_payment_id,
                confirmation_url,
                json.dumps(response, ensure_ascii=False),
                payment_id,
            ),
        )
    db.audit(conn, user["id"], "billing.checkout", "payment", payment_id, {"plan": plan_id, "provider": provider})
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    return _payment_public(row)


def complete_mock_payment(conn, user_id: int, payment_id: int) -> dict:
    if config.PAYMENT_PROVIDER != "mock":
        raise BillingError(403, "Тестовый платёж отключён: используется ЮKassa.")
    row = conn.execute(
        "SELECT * FROM payments WHERE id = ? AND user_id = ?", (payment_id, user_id)
    ).fetchone()
    if not row:
        raise BillingError(404, "Платёж не найден.")
    if row["provider"] != "mock":
        raise BillingError(400, "Этот платёж нельзя подтвердить тестовым способом.")
    if row["status"] == "succeeded":
        return _payment_public(row)
    now = config.utcnow()
    conn.execute(
        "UPDATE payments SET status = 'succeeded', paid_at = ? WHERE id = ?", (now, payment_id)
    )
    activate_subscription(conn, user_id, row["plan"], payment_id)
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    return _payment_public(row)


def handle_yookassa_webhook(conn, payload: dict) -> dict:
    obj = payload.get("object") if isinstance(payload, dict) else None
    if not isinstance(obj, dict) or not obj.get("id"):
        raise BillingError(400, "Некорректное уведомление ЮKassa.")
    provider_payment_id = str(obj["id"])
    remote = _yookassa_request("GET", f"/payments/{provider_payment_id}")
    status = remote.get("status")
    local = conn.execute(
        "SELECT * FROM payments WHERE provider_payment_id = ?", (provider_payment_id,)
    ).fetchone()
    if not local:
        raise BillingError(404, "Платёж не найден в системе.")
    if local["status"] == "succeeded":
        return _payment_public(local)
    if status == "succeeded":
        metadata = remote.get("metadata") or {}
        plan_id = metadata.get("plan") or local["plan"]
        user_id = int(metadata.get("user_id") or local["user_id"])
        now = config.utcnow()
        conn.execute(
            "UPDATE payments SET status = 'succeeded', paid_at = ?, raw_json = ? WHERE id = ?",
            (now, json.dumps(remote, ensure_ascii=False), local["id"]),
        )
        activate_subscription(conn, user_id, plan_id, local["id"])
    elif status == "canceled":
        conn.execute(
            "UPDATE payments SET status = 'canceled', raw_json = ? WHERE id = ?",
            (json.dumps(remote, ensure_ascii=False), local["id"]),
        )
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (local["id"],)).fetchone()
    return _payment_public(row)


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
        "provider": config.PAYMENT_PROVIDER if config.PAYMENT_PROVIDER in ("mock", "yookassa") else "mock",
        "yookassaConfigured": bool(config.YOOKASSA_SHOP_ID and config.YOOKASSA_SECRET_KEY),
    }
