"""Слой данных: SQLite (WAL) для MVP. Схема совместима с переездом на PostgreSQL."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import config

FAQ_SEED = [
    (
        "Как подключить Wildberries?",
        "В кабинете продавца WB откройте «Настройки → Доступ к API» и создайте токен с категорией «Контент». "
        "Скопируйте токен и вставьте его в разделе «Товары WB → Подключить Wildberries». Ключ хранится в зашифрованном виде.",
    ),
    (
        "Что именно меняется в карточке при публикации?",
        "В MVP публикуются только заголовок и описание. Остальные поля — характеристики, габариты, размеры, документы — "
        "сохраняются из текущей карточки и отправляются в WB без изменений. Фото, видео и ярлыки через этот метод не обновляются.",
    ),
    (
        "Почему изменения не видны сразу?",
        "WB синхронизирует карточку до 30 минут. После публикации нажмите «Проверить, применилось ли» — мы запросим карточку "
        "из WB и сравним заголовок и описание с отправленными.",
    ),
    (
        "Что такое оценка здоровья карточки?",
        "Это эвристика по требованиям WB: длина заголовка (до 60 символов), длина описания (от 1000 до 2000 символов), "
        "заполненность характеристик, наличие габаритов и фото. Оценка не заменяет проверку в кабинете WB.",
    ),
    (
        "Сколько стоит?",
        "На время MVP доступен пробный период: 10 товаров, 20 генераций и 5 публикаций. Дальше — тариф «Старт» 1 900 ₽/мес "
        "или «Про» 2 900 ₽/мес. На этапе MVP оплата тестовая; реальная оплата подключается через Сам.Эквайринг (Самозанятые.рф).",
    ),
    (
        "Можно ли отредактировать текст перед публикацией?",
        "Да. После генерации заголовок и описание можно поправить вручную. Публикация отправит в WB именно то, что вы сохранили и подтвердили.",
    ),
    (
        "Работает ли Ozon и Яндекс Маркет?",
        "В MVP подключён Wildberries. Адаптер спроектирован так, чтобы добавить Ozon и Яндекс Маркет без изменения интерфейса кабинета.",
    ),
    (
        "Что с безопасностью?",
        "Пароли хранятся в виде хеша, API-ключи — в зашифрованном виде. Мы не запрашиваем паспортные данные и не передаём ключи "
        "третьим лицам, кроме запросов к API маркетплейса.",
    ),
]


def utcnow() -> str:
    return config.utcnow()


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db_session():
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                plan TEXT NOT NULL DEFAULT 'trial',
                generations_used INTEGER NOT NULL DEFAULT 0,
                generation_limit INTEGER NOT NULL DEFAULT 20,
                default_tone TEXT NOT NULL DEFAULT 'Продающий',
                signature TEXT NOT NULL DEFAULT '',
                telegram_id INTEGER,
                telegram_username TEXT
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                type TEXT NOT NULL,
                marketplace TEXT NOT NULL DEFAULT '',
                product_name TEXT NOT NULL DEFAULT '',
                input_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_generations_user
                ON generations(user_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_usage_created ON usage_log(created_at);

            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
                plan TEXT NOT NULL DEFAULT 'trial',
                status TEXT NOT NULL DEFAULT 'trialing',
                current_period_start TEXT NOT NULL,
                current_period_end TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                provider TEXT NOT NULL,
                provider_payment_id TEXT,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'RUB',
                status TEXT NOT NULL DEFAULT 'pending',
                plan TEXT NOT NULL,
                idempotency_key TEXT NOT NULL UNIQUE,
                confirmation_url TEXT,
                created_at TEXT NOT NULL,
                paid_at TEXT,
                raw_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS marketplace_connections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                marketplace TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'live',
                title TEXT NOT NULL DEFAULT '',
                credentials_encrypted TEXT NOT NULL DEFAULT '',
                key_hint TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                last_sync_at TEXT,
                last_error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, marketplace)
            );

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                connection_id INTEGER NOT NULL REFERENCES marketplace_connections(id) ON DELETE CASCADE,
                marketplace TEXT NOT NULL,
                external_id TEXT NOT NULL,
                vendor_code TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                brand TEXT NOT NULL DEFAULT '',
                subject_id INTEGER,
                subject_name TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                health_score INTEGER NOT NULL DEFAULT 0,
                health_issues_json TEXT NOT NULL DEFAULT '[]',
                photos_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(connection_id, external_id)
            );
            CREATE INDEX IF NOT EXISTS idx_products_user ON products(user_id, updated_at DESC);

            CREATE TABLE IF NOT EXISTS product_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                version_no INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                keywords_json TEXT NOT NULL DEFAULT '[]',
                benefits_json TEXT NOT NULL DEFAULT '[]',
                infographic_json TEXT NOT NULL DEFAULT '[]',
                seo_title TEXT NOT NULL DEFAULT '',
                checklist_json TEXT NOT NULL DEFAULT '[]',
                result_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_versions_product
                ON product_versions(product_id, version_no DESC);

            CREATE TABLE IF NOT EXISTS publications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                version_id INTEGER NOT NULL REFERENCES product_versions(id) ON DELETE CASCADE,
                connection_id INTEGER NOT NULL REFERENCES marketplace_connections(id) ON DELETE CASCADE,
                idempotency_key TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'queued',
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                next_attempt_at TEXT,
                error TEXT,
                request_json TEXT,
                response_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                published_at TEXT,
                verified_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_publications_product
                ON publications(product_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_publications_queue
                ON publications(status, next_attempt_at);

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                metrics_json TEXT NOT NULL DEFAULT '{}',
                changes_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS support_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL DEFAULT 'user',
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_support_messages_ticket
                ON support_messages(ticket_id, created_at);

            CREATE TABLE IF NOT EXISTS faq (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                published INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                action TEXT NOT NULL,
                entity_type TEXT,
                entity_id TEXT,
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);
            """
        )
        ensure_column(conn, "users", "telegram_id", "INTEGER")
        ensure_column(conn, "users", "telegram_username", "TEXT")
        ensure_column(conn, "users", "default_tone", "TEXT NOT NULL DEFAULT 'Продающий'")
        ensure_column(conn, "users", "signature", "TEXT NOT NULL DEFAULT ''")
        ensure_column(conn, "users", "plan", "TEXT NOT NULL DEFAULT 'trial'")
        ensure_column(conn, "users", "generation_limit", "INTEGER NOT NULL DEFAULT 20")
        ensure_column(conn, "subscriptions", "provider", "TEXT NOT NULL DEFAULT 'manual'")
        ensure_column(conn, "subscriptions", "provider_sub_id", "TEXT")
        conn.execute(
            "UPDATE faq SET answer = ? WHERE question = ? AND answer LIKE '%ЮKassa%'",
            (
                "На время MVP доступен пробный период: 10 товаров, 20 генераций и 5 публикаций. Дальше — тариф «Старт» 1 900 ₽/мес "
                "или «Про» 2 900 ₽/мес. На этапе MVP оплата тестовая; реальная оплата подключается через Сам.Эквайринг (Самозанятые.рф).",
                "Сколько стоит?",
            ),
        )
        count = conn.execute("SELECT COUNT(*) FROM faq").fetchone()[0]
        if count == 0:
            for index, (question, answer) in enumerate(FAQ_SEED, start=1):
                conn.execute(
                    "INSERT INTO faq(question, answer, sort_order, published) VALUES (?,?,?,1)",
                    (question, answer, index),
                )


def audit(
    conn: sqlite3.Connection,
    user_id: int | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    meta: dict | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit_log(user_id, action, entity_type, entity_id, meta_json, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            user_id,
            action,
            entity_type,
            str(entity_id) if entity_id is not None else None,
            json.dumps(meta or {}, ensure_ascii=False),
            utcnow(),
        ),
    )


def ensure_trial_subscription(conn: sqlite3.Connection, user_id: int) -> None:
    existing = conn.execute(
        "SELECT id FROM subscriptions WHERE user_id = ?", (user_id,)
    ).fetchone()
    if existing:
        return
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO subscriptions(user_id, plan, status, current_period_start, current_period_end, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            user_id,
            "trial",
            "trialing",
            now.isoformat(timespec="seconds"),
            (now + timedelta(days=14)).isoformat(timespec="seconds"),
            now.isoformat(timespec="seconds"),
            now.isoformat(timespec="seconds"),
        ),
    )


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
