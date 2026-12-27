"""Интеграционные и unit-тесты MVP Селлер-ИИ.

Запуск: python3 -m unittest discover -s app -p 'test_*.py' -v
"""

from __future__ import annotations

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
        status, paid = self.client.request("POST", "/api/billing/mock/complete", {"paymentId": payment["id"]})
        self.assertEqual(status, 200, paid)
        self.assertEqual(paid["payment"]["status"], "succeeded")
        self.assertEqual(paid["billing"]["plan"]["id"], "starter")
        self.assertEqual(paid["billing"]["usage"]["generationsLimit"], 200)
        status, me = self.client.request("GET", "/api/me")
        self.assertEqual(me["plan"]["id"], "starter")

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


if __name__ == "__main__":
    unittest.main()
