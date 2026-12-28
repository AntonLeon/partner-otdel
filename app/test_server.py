"""Интеграционные и unit-тесты MVP Селлер-ИИ.

Запуск: python3 -m unittest discover -s app -p 'test_*.py' -v
"""

from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from cryptography.fernet import Fernet

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Client:
    def __init__(self, base: str):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, method: str, path: str, data: dict | None = None):
        body = json.dumps(data).encode("utf-8") if data is not None else None
        req = urllib.request.Request(
            self.base + path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json"} if body is not None else {},
        )
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            exc.close()
            try:
                return exc.code, json.loads(raw)
            except json.JSONDecodeError:
                return exc.code, {"raw": raw}

    def get_text(self, path: str):
        url = path if path.startswith(("http://", "https://")) else self.base + path
        req = urllib.request.Request(url, method="GET")
        try:
            with self.opener.open(req, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8"), resp.geturl()
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            exc.close()
            return exc.code, raw, path

    def post_form(self, path: str, data: dict | None = None):
        body = urllib.parse.urlencode(data or {}).encode("utf-8")
        req = urllib.request.Request(
            self.base + path,
            data=body,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with self.opener.open(req, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8"), resp.geturl()
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            exc.close()
            return exc.code, raw, path


class ServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = os.environ.copy()
        env.update(
            {
                "MOCK_LLM": "1",
                "HOST": "127.0.0.1",
                "PORT": str(cls.port),
                "DB_PATH": str(Path(cls.tmp.name) / "test.db"),
                "PAYMENT_PROVIDER": "mock",
                "ADMIN_EMAILS": "admin@example.com",
                "PUBLIC_APP_URL": cls.base,
                "APP_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                "WORKER_POLL_SECONDS": "0.2",
                "GLOBAL_DAILY_LIMIT": "1000",
            }
        )
        cls.proc = subprocess.Popen(
            [sys.executable, str(APP_DIR / "server.py")],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(cls.base + "/api/health", timeout=2) as resp:
                    if resp.status == 200:
                        return
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        out, err = cls.proc.communicate(timeout=2)
        raise RuntimeError(f"Server did not start: {out!r} {err!r}")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
        cls.tmp.cleanup()

    def setUp(self):
        self.client = Client(self.base)

    def register(self, email: str, name: str = "Тест", password: str = "password123"):
        status, data = self.client.request(
            "POST", "/api/register", {"email": email, "password": password, "name": name}
        )
        self.assertEqual(status, 201, data)
        return data

    def test_01_public_endpoints(self):
        status, data = self.client.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        status, data = self.client.request("GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(data["paymentProvider"], "mock")
        status, data = self.client.request("GET", "/api/plans")
        self.assertEqual(status, 200)
        self.assertEqual([p["id"] for p in data["plans"]], ["trial", "starter", "pro"])
        status, data = self.client.request("GET", "/api/session")
        self.assertEqual(status, 200)
        self.assertFalse(data["authenticated"])

    def test_02_auth_and_security(self):
        status, data = self.client.request("GET", "/api/me")
        self.assertEqual(status, 401)
        status, data = self.client.request(
            "POST", "/api/login", {"email": "nobody@example.com", "password": "wrongpass"}
        )
        self.assertEqual(status, 401)
        data = self.register("user@example.com", "Пользователь")
        self.assertEqual(data["user"]["email"], "user@example.com")
        self.assertEqual(data["usage"]["plan"], "trial")
        self.assertEqual(data["usage"]["generationsLimit"], 20)
        self.assertEqual(data["usage"]["publicationsLimit"], 5)
        status, session = self.client.request("GET", "/api/session")
        self.assertEqual(status, 200)
        self.assertTrue(session["authenticated"])
        status, data = self.client.request("GET", "/api/admin/overview")
        self.assertEqual(status, 403)

    def test_03_wb_demo_flow(self):
        self.register("seller@example.com", "Селлер")
        status, data = self.client.request("POST", "/api/marketplace/wb/connect", {"mode": "demo"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["connection"]["mode"], "demo")
        self.assertNotIn("credentials", json.dumps(data))
        status, data = self.client.request("POST", "/api/marketplace/wb/sync", {})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["synced"], 3)
        status, data = self.client.request("GET", "/api/products")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["counts"]["all"], 3)
        product_id = data["items"][0]["id"]
        status, detail = self.client.request("GET", f"/api/products/{product_id}")
        self.assertEqual(status, 200)
        self.assertIn("card", detail["product"])
        status, generated = self.client.request(
            "POST", f"/api/products/{product_id}/generate", {"tone": "Продающий"}
        )
        self.assertEqual(status, 200, generated)
        version = generated["version"]
        self.assertEqual(version["status"], "draft")
        self.assertEqual(version["validation"]["errors"], [])
        self.assertLessEqual(len(version["title"]), 60)
        self.assertGreaterEqual(len(version["description"]), 1000)
        status, patched = self.client.request(
            "PATCH",
            f"/api/versions/{version['id']}",
            {"title": "Короткий заголовок", "description": version["description"]},
        )
        self.assertEqual(status, 200, patched)
        self.assertEqual(patched["version"]["title"], "Короткий заголовок")
        status, published = self.client.request("POST", f"/api/versions/{version['id']}/publish", {})
        self.assertEqual(status, 200, published)
        publication_id = published["publication"]["id"]
        deadline = time.time() + 10
        final = None
        while time.time() < deadline:
            status, data = self.client.request("GET", f"/api/publications/{publication_id}")
            final = data["publication"]
            if final["status"] in ("published", "failed", "verified", "mismatch"):
                break
            time.sleep(0.3)
        self.assertEqual(final["status"], "published", final)
        status, verified = self.client.request("POST", f"/api/publications/{publication_id}/verify", {})
        self.assertEqual(status, 200, verified)
        self.assertEqual(verified["publication"]["status"], "verified")
        status, reports = self.client.request("GET", "/api/reports/summary")
        self.assertEqual(status, 200)
        self.assertEqual(reports["summary"]["products"], 3)
        self.assertIn("verified", reports["summary"]["publicationsByStatus"])

    def test_04_manual_generation_and_history(self):
        self.register("manual@example.com", "Ручной")
        status, data = self.client.request(
            "POST",
            "/api/generate/card",
            {
                "marketplace": "Wildberries",
                "productName": "Термокружка 500 мл",
                "features": "Нержавеющая сталь, двойные стенки, герметичная крышка.",
                "tone": "Продающий",
            },
        )
        self.assertEqual(status, 200, data)
        self.assertIn("title", data["generation"]["result"])
        status, data = self.client.request(
            "POST",
            "/api/generate/review",
            {
                "marketplace": "Wildberries",
                "productName": "Термокружка 500 мл",
                "rating": 2,
                "reviewText": "Крышка протекает, товар разочаровал.",
                "tone": "Официальный",
                "goal": "Вернуть клиента",
            },
        )
        self.assertEqual(status, 200, data)
        self.assertEqual(data["generation"]["result"]["sentiment"], "negative")
        status, history = self.client.request("GET", "/api/history")
        self.assertEqual(status, 200)
        self.assertEqual(len(history["items"]), 2)
        gen_id = history["items"][0]["id"]
        status, detail = self.client.request("GET", f"/api/history/{gen_id}")
        self.assertEqual(status, 200)
        self.assertIn("generation", detail)
        status, deleted = self.client.request("DELETE", f"/api/history/{gen_id}")
        self.assertEqual(status, 200)
        status, history = self.client.request("GET", "/api/history")
        self.assertEqual(len(history["items"]), 1)

    def test_05_billing_mock(self):
        self.register("billing@example.com", "Биллинг")
        status, data = self.client.request("GET", "/api/billing")
        self.assertEqual(status, 200)
        self.assertEqual(data["plan"]["id"], "trial")
        status, checkout = self.client.request("POST", "/api/billing/checkout", {"planId": "starter"})
        self.assertEqual(status, 200, checkout)
        payment = checkout["payment"]
        self.assertEqual(payment["status"], "pending")
        self.assertEqual(payment["provider"], "mock")
        self.assertIn("/api/billing/mock/pay/", payment["paymentUrl"])
        self.assertEqual(data["pendingPayment"], None)
        status, paid = self.client.request("POST", "/api/billing/mock/complete", {"paymentId": payment["id"]})
        self.assertEqual(status, 200, paid)
        self.assertEqual(paid["payment"]["status"], "succeeded")
        self.assertEqual(paid["billing"]["plan"]["id"], "starter")
        self.assertEqual(paid["billing"]["usage"]["generationsLimit"], 200)
        period_end = paid["billing"]["subscription"]["currentPeriodEnd"]
        status, paid_again = self.client.request("POST", "/api/billing/mock/complete", {"paymentId": payment["id"]})
        self.assertEqual(status, 200, paid_again)
        self.assertEqual(paid_again["billing"]["subscription"]["currentPeriodEnd"], period_end)
        status, me = self.client.request("GET", "/api/me")
        self.assertEqual(me["plan"]["id"], "starter")
        status, billing_status = self.client.request("GET", "/api/billing/status")
        self.assertEqual(status, 200)
        self.assertTrue(billing_status["active"])
        self.assertEqual(billing_status["plan"], "starter")

    def test_05b_billing_mock_page(self):
        status, data = self.client.request(
            "POST", "/api/login", {"email": "billing@example.com", "password": "password123"}
        )
        self.assertEqual(status, 200, data)
        status, checkout = self.client.request("POST", "/api/billing/checkout", {"planId": "pro"})
        self.assertEqual(status, 200, checkout)
        payment = checkout["payment"]
        status, page, _ = self.client.get_text(payment["paymentUrl"])
        self.assertEqual(status, 200)
        self.assertIn("Тестовая оплата", page)
        self.assertIn("Подтвердить оплату", page)
        token = payment["providerPaymentId"]
        status, result_page, final_url = self.client.post_form(f"/api/billing/mock/complete/{token}")
        self.assertEqual(status, 200)
        self.assertIn("/payment/success", final_url)
        self.assertIn("Проверяем оплату", result_page)
        status, billing_status = self.client.request("GET", "/api/billing/status")
        self.assertEqual(status, 200)
        self.assertTrue(billing_status["active"])
        self.assertEqual(billing_status["plan"], "pro")
        status, success_page, _ = self.client.get_text("/payment/success")
        self.assertEqual(status, 200)
        self.assertIn("Селлер-ИИ", success_page)

    def test_06_support_and_admin(self):
        self.register("admin@example.com", "Админ")
        status, faq = self.client.request("GET", "/api/support/faq")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(faq["items"]), 5)
        status, ticket = self.client.request(
            "POST", "/api/support/tickets", {"subject": "Не подключается ключ", "message": "Помогите, пожалуйста."}
        )
        self.assertEqual(status, 201, ticket)
        ticket_id = ticket["ticket"]["id"]
        status, reply = self.client.request(
            "POST", f"/api/support/tickets/{ticket_id}/messages", {"message": "Вот подробности."}
        )
        self.assertEqual(status, 200, reply)
        self.assertEqual(len(reply["messages"]), 2)
        status, overview = self.client.request("GET", "/api/admin/overview")
        self.assertEqual(status, 200, overview)
        self.assertGreaterEqual(overview["stats"]["users"], 1)
        status, admin_ticket = self.client.request("GET", f"/api/admin/tickets/{ticket_id}")
        self.assertEqual(status, 200)
        status, admin_reply = self.client.request(
            "POST", f"/api/admin/tickets/{ticket_id}/messages", {"message": "Проверьте категорию «Контент»."}
        )
        self.assertEqual(status, 200, admin_reply)
        self.assertEqual(admin_reply["ticket"]["status"], "pending")
        status, closed = self.client.request("PATCH", f"/api/admin/tickets/{ticket_id}", {"status": "closed"})
        self.assertEqual(status, 200)
        self.assertEqual(closed["ticket"]["status"], "closed")


class UnitTestCase(unittest.TestCase):
    def test_wb_update_payload_preserves_fields(self):
        os.environ.setdefault("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
        sys.path.insert(0, str(APP_DIR))
        import wb  # noqa: PLC0415

        adapter = wb.WBAdapter("test-token")
        captured = {}

        def fake_request(path, payload=None, retries=2):
            captured["path"] = path
            captured["payload"] = payload
            return {"ok": True}

        adapter._request = fake_request
        card = {
            "nmID": 123456,
            "vendorCode": "ART-1",
            "brand": "Brand",
            "kizMarked": False,
            "dimensions": {"length": 10, "width": 5, "height": 3, "weightBrutto": 0.2, "isValid": True},
            "characteristics": [{"id": 1, "name": "Цвет", "value": ["чёрный"]}],
            "sizes": [{"chrtID": 999, "techSize": "0", "wbSize": "", "skus": ["123"]}],
            "documents": {
                "items": [
                    {
                        "id": "doc-1",
                        "type": 1,
                        "number": "N-1",
                        "verdict": {"verified": True},
                        "createdAt": "2026-01-01T00:00:00Z",
                    }
                ],
                "excludeDocuments": False,
            },
        }
        description = "Описание " * 200
        result = adapter.update_product(card, "Новый заголовок", description)
        self.assertTrue(result["accepted"])
        self.assertEqual(captured["path"], "/content/v2/cards/update")
        payload = captured["payload"][0]
        self.assertEqual(payload["nmID"], 123456)
        self.assertEqual(payload["title"], "Новый заголовок")
        self.assertEqual(payload["description"], description)
        self.assertEqual(payload["sizes"][0]["chrtID"], 999)
        self.assertNotIn("isValid", payload["dimensions"])
        self.assertEqual(payload["characteristics"], [{"id": 1, "value": ["чёрный"]}])
        self.assertEqual(payload["documents"]["items"][0]["id"], "doc-1")
        self.assertNotIn("verdict", payload["documents"]["items"][0])

    def test_validate_wb_card(self):
        os.environ.setdefault("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
        sys.path.insert(0, str(APP_DIR))
        import ai  # noqa: PLC0415

        short = ai.validate_wb_card("Коротко", "мало текста")
        self.assertTrue(short["errors"])
        good = ai.validate_wb_card("Нормальный заголовок", "а" * 1500)
        self.assertEqual(good["errors"], [])
        long_title = ai.validate_wb_card("а" * 61, "а" * 1500)
        self.assertTrue(any("60" in e for e in long_title["errors"]))

    def test_health_score(self):
        os.environ.setdefault("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
        sys.path.insert(0, str(APP_DIR))
        import health  # noqa: PLC0415

        good = health.compute_health(
            {
                "title": "Нормальный заголовок товара для WB",
                "description": "а" * 1500,
                "characteristics": [{"id": 1}, {"id": 2}, {"id": 3}],
                "dimensions": {"length": 1, "width": 1, "height": 1, "weightBrutto": 1},
                "photos": [1, 2, 3],
            }
        )
        self.assertEqual(good["score"], 100)
        bad = health.compute_health({"title": "x", "description": "y", "characteristics": [], "photos": []})
        self.assertLess(bad["score"], 50)
        self.assertTrue(bad["issues"])

    def test_selfwork_signature_and_helpers(self):
        os.environ.setdefault("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
        sys.path.insert(0, str(APP_DIR))
        import billing  # noqa: PLC0415

        adapter = billing.SelfworkAdapter()
        items = [("Доступ к сервису Селлер-ИИ: тариф «Старт»", "1", "190000")]
        expected = hashlib.sha256(
            ("42" + "190000" + items[0][0] + "1" + "190000" + "test-key").encode("utf-8")
        ).hexdigest()
        self.assertEqual(adapter._signature("42", "190000", items, "test-key"), expected)
        self.assertEqual(billing._amount_kopecks("190000"), 190000)
        self.assertEqual(billing._amount_kopecks("1900.00"), 190000)
        self.assertIsNone(billing._amount_kopecks(None))
        self.assertEqual(billing._find_field({"data": {"order_id": "42"}}, "order_id"), "42")
        old_key = billing.config.SELFWORK_API_KEY
        old_merchant = billing.config.SELFWORK_MERCHANT_ID
        billing.config.SELFWORK_API_KEY = "test-key"
        billing.config.SELFWORK_MERCHANT_ID = "test-merchant"
        try:
            webhook_sig = hashlib.sha256(b"42190000test-key").hexdigest()
            self.assertTrue(adapter.verify_webhook("42", "190000", webhook_sig))
            self.assertFalse(adapter.verify_webhook("42", "190000", "bad"))
        finally:
            billing.config.SELFWORK_API_KEY = old_key
            billing.config.SELFWORK_MERCHANT_ID = old_merchant

    def test_selfwork_webhook_fulfillment(self):
        os.environ.setdefault("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
        sys.path.insert(0, str(APP_DIR))
        import billing  # noqa: PLC0415
        import config  # noqa: PLC0415
        import db  # noqa: PLC0415

        saved = {
            "DB_PATH": config.DB_PATH,
            "PAYMENT_PROVIDER": config.PAYMENT_PROVIDER,
            "PUBLIC_APP_URL": config.PUBLIC_APP_URL,
            "SELFWORK_API_KEY": config.SELFWORK_API_KEY,
            "SELFWORK_MERCHANT_ID": config.SELFWORK_MERCHANT_ID,
            "SELFWORK_SITE_URL": config.SELFWORK_SITE_URL,
            "SELFWORK_SIGNATURE_CONFIRMED": config.SELFWORK_SIGNATURE_CONFIRMED,
            "SELFWORK_AMOUNT_ENFORCE": config.SELFWORK_AMOUNT_ENFORCE,
        }
        with tempfile.TemporaryDirectory() as tmp:
            try:
                config.DB_PATH = Path(tmp) / "selfwork.db"
                config.PAYMENT_PROVIDER = "selfwork"
                config.PUBLIC_APP_URL = "http://127.0.0.1:9999"
                config.SELFWORK_API_KEY = "test-key"
                config.SELFWORK_MERCHANT_ID = "test-merchant"
                config.SELFWORK_SITE_URL = "http://127.0.0.1:9999"
                config.SELFWORK_SIGNATURE_CONFIRMED = "1"
                config.SELFWORK_AMOUNT_ENFORCE = False
                db.init_db()
                with db.db_session() as conn:
                    conn.execute(
                        "INSERT INTO users(email, name, password_hash, created_at, plan, generation_limit) "
                        "VALUES (?,?,?,?,?,?)",
                        ("selfwork@example.com", "Тест", "x", config.utcnow(), "trial", 20),
                    )
                    user_id = conn.execute(
                        "SELECT id FROM users WHERE email = ?", ("selfwork@example.com",)
                    ).fetchone()["id"]
                    db.ensure_trial_subscription(conn, user_id)
                    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                    payment = billing.create_checkout(conn, user, "starter")
                    self.assertEqual(payment["provider"], "selfwork")
                    self.assertIn("/api/billing/selfwork/pay/", payment["paymentUrl"])
                    payment_id = payment["id"]
                    signature = hashlib.sha256(
                        f"{payment_id}190000test-key".encode("utf-8")
                    ).hexdigest()
                    result = billing.handle_selfwork_webhook(
                        conn,
                        {
                            "order_id": str(payment_id),
                            "amount": "190000",
                            "status": "succeeded",
                            "signature": signature,
                        },
                    )
                    self.assertTrue(result["ok"])
                    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
                    self.assertEqual(row["status"], "succeeded")
                    sub = billing.get_subscription(conn, user_id)
                    self.assertEqual(sub["plan"], "starter")
                    self.assertEqual(sub["status"], "active")
                    period_end = sub["current_period_end"]
                    billing.handle_selfwork_webhook(
                        conn,
                        {
                            "order_id": str(payment_id),
                            "amount": "190000",
                            "status": "succeeded",
                            "signature": signature,
                        },
                    )
                    sub_again = billing.get_subscription(conn, user_id)
                    self.assertEqual(sub_again["current_period_end"], period_end)
                    with self.assertRaises(billing.BillingError) as ctx:
                        billing.handle_selfwork_webhook(
                            conn,
                            {
                                "order_id": str(payment_id),
                                "amount": "190000",
                                "status": "succeeded",
                                "signature": "bad",
                            },
                        )
                    self.assertEqual(ctx.exception.status, 403)
                    refund = billing.refund_payment(conn, payment_id=payment_id, note="test")
                    self.assertEqual(refund["paymentId"], payment_id)
                    self.assertTrue(refund["subscriptionClosed"])
                    refunded = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
                    self.assertEqual(refunded["status"], "refunded")
                    self.assertTrue(billing.effective_plan(conn, user_id)["expired"])
            finally:
                for key, value in saved.items():
                    setattr(config, key, value)


if __name__ == "__main__":
    unittest.main()
