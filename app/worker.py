"""Фоновый воркер публикаций в Wildberries (очередь в БД, ретраи, идемпотентность)."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

import config
import db
import health
import wb

logger = logging.getLogger("seller-ai.worker")


class PublicationWorker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="publication-worker")
        self.stop_event = threading.Event()
        self.last_live_publish_at = 0.0

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        logger.info("Publication worker started")
        while not self.stop_event.is_set():
            try:
                processed = self.process_next()
            except Exception:  # noqa: BLE001
                logger.exception("Publication worker error")
                processed = False
            if not processed:
                self.stop_event.wait(config.WORKER_POLL_SECONDS)
        logger.info("Publication worker stopped")

    def process_next(self) -> bool:
        now = config.utcnow()
        with db.db_session() as conn:
            row = conn.execute(
                "SELECT * FROM publications WHERE status IN ('queued','retrying') "
                "AND (next_attempt_at IS NULL OR next_attempt_at <= ?) ORDER BY id ASC LIMIT 1",
                (now,),
            ).fetchone()
            if not row:
                return False
            claimed = conn.execute(
                "UPDATE publications SET status = 'publishing', updated_at = ? "
                "WHERE id = ? AND status IN ('queued','retrying')",
                (now, row["id"]),
            )
            if claimed.rowcount == 0:
                return True
            publication = dict(row)
            product_row = conn.execute("SELECT * FROM products WHERE id = ?", (row["product_id"],)).fetchone()
            version_row = conn.execute("SELECT * FROM product_versions WHERE id = ?", (row["version_id"],)).fetchone()
            connection_row = conn.execute(
                "SELECT * FROM marketplace_connections WHERE id = ?", (row["connection_id"],)
            ).fetchone()
            if not product_row or not version_row or not connection_row:
                conn.execute(
                    "UPDATE publications SET status = 'failed', error = ?, updated_at = ? WHERE id = ?",
                    ("Связанные данные удалены: товар, версия или подключение не найдены.", config.utcnow(), row["id"]),
                )
                return True
            product = dict(product_row)
            version = dict(version_row)
            connection = dict(connection_row)

        if connection.get("mode") != "demo":
            elapsed = time.time() - self.last_live_publish_at
            if self.last_live_publish_at and elapsed < 6:
                time.sleep(6 - elapsed)
            self.last_live_publish_at = time.time()

        try:
            adapter = wb.get_adapter(connection)
            card = json.loads(product["raw_json"] or "{}")
            card["nmID"] = int(product["external_id"]) if str(product["external_id"]).isdigit() else product["external_id"]
            card["vendorCode"] = product["vendor_code"]
            card["title"] = product["title"]
            card["description"] = product["description"]
            result = adapter.update_product(card, version["title"], version["description"])
            self._mark_published(publication, product, version, connection, result)
        except wb.WBError as exc:
            self._mark_failed(publication, version, exc.message, exc.details)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected publication error")
            self._mark_failed(publication, version, f"Внутренняя ошибка публикации: {exc}", "")
        return True

    def _mark_published(self, publication: dict, product: dict, version: dict, connection: dict, result: dict) -> None:
        now = config.utcnow()
        with db.db_session() as conn:
            conn.execute(
                "UPDATE publications SET status = 'published', attempts = attempts + 1, error = NULL, "
                "response_json = ?, updated_at = ?, published_at = ? WHERE id = ?",
                (json.dumps(result, ensure_ascii=False), now, now, publication["id"]),
            )
            conn.execute(
                "UPDATE product_versions SET status = 'published', updated_at = ? WHERE id = ?",
                (now, version["id"]),
            )
            conn.execute(
                "UPDATE product_versions SET status = 'superseded', updated_at = ? "
                "WHERE product_id = ? AND id != ? AND status = 'published'",
                (now, product["id"], version["id"]),
            )
            card = json.loads(product["raw_json"] or "{}")
            card["title"] = version["title"]
            card["description"] = version["description"]
            health_data = health.compute_health(card)
            conn.execute(
                "UPDATE products SET title = ?, description = ?, raw_json = ?, health_score = ?, "
                "health_issues_json = ?, updated_at = ? WHERE id = ?",
                (
                    version["title"],
                    version["description"],
                    json.dumps(card, ensure_ascii=False),
                    health_data["score"],
                    json.dumps(health_data["issues"], ensure_ascii=False),
                    now,
                    product["id"],
                ),
            )
            sub = conn.execute(
                "SELECT current_period_start FROM subscriptions WHERE user_id = ?", (product["user_id"],)
            ).fetchone()
            period_start = sub["current_period_start"] if sub else now
            changes = [
                {
                    "productId": product["id"],
                    "nmID": product["external_id"],
                    "vendorCode": product["vendor_code"],
                    "title": {"before": product["title"], "after": version["title"]},
                    "description": {"before": product["description"], "after": version["description"]},
                }
            ]
            conn.execute(
                "INSERT INTO reports(user_id, period_start, period_end, metrics_json, changes_json, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (
                    product["user_id"],
                    period_start,
                    now,
                    json.dumps(
                        {
                            "publicationId": publication["id"],
                            "status": "published",
                            "mode": connection.get("mode"),
                            "metricsAvailable": False,
                        },
                        ensure_ascii=False,
                    ),
                    json.dumps(changes, ensure_ascii=False),
                    now,
                ),
            )
            db.audit(
                conn,
                product["user_id"],
                "publication.published",
                "publication",
                publication["id"],
                {"productId": product["id"], "nmID": product["external_id"], "mode": connection.get("mode")},
            )

    def _mark_failed(self, publication: dict, version: dict, message: str, details: str) -> None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat(timespec="seconds")
        attempts = int(publication.get("attempts") or 0) + 1
        max_attempts = int(publication.get("max_attempts") or config.PUBLISH_MAX_ATTEMPTS)
        error_text = (message or "Ошибка публикации")[:1000]
        if details:
            error_text += " | " + details[:500]
        with db.db_session() as conn:
            if attempts < max_attempts:
                delay = config.PUBLISH_RETRY_BASE_SECONDS * (2 ** (attempts - 1))
                next_attempt = (now_dt + timedelta(seconds=delay)).isoformat(timespec="seconds")
                conn.execute(
                    "UPDATE publications SET status = 'retrying', attempts = ?, error = ?, "
                    "next_attempt_at = ?, updated_at = ? WHERE id = ?",
                    (attempts, error_text, next_attempt, now, publication["id"]),
                )
                db.audit(
                    conn,
                    publication["user_id"],
                    "publication.retry_scheduled",
                    "publication",
                    publication["id"],
                    {"attempts": attempts, "nextAttemptAt": next_attempt, "error": error_text[:300]},
                )
            else:
                conn.execute(
                    "UPDATE publications SET status = 'failed', attempts = ?, error = ?, "
                    "next_attempt_at = NULL, updated_at = ? WHERE id = ?",
                    (attempts, error_text, now, publication["id"]),
                )
                conn.execute(
                    "UPDATE product_versions SET status = 'failed', updated_at = ? WHERE id = ?",
                    (now, version["id"]),
                )
                db.audit(
                    conn,
                    publication["user_id"],
                    "publication.failed",
                    "publication",
                    publication["id"],
                    {"attempts": attempts, "error": error_text[:300]},
                )
