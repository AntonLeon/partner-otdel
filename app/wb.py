"""Адаптер Wildberries Content API и демо-адаптер для MVP."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import config
import crypto


class WBError(Exception):
    def __init__(self, status: int, message: str, details: str = "", retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details
        self.retryable = retryable


def _extract_error(body: str) -> str:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body[:300]
    if isinstance(data, dict):
        for key in ("errorText", "message", "detail", "error"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:300]
        additional = data.get("additionalErrors")
        if additional:
            return str(additional)[:300]
    return body[:300]


class WBAdapter:
    def __init__(self, token: str, base_url: str | None = None, timeout: int | None = None):
        if not token:
            raise WBError(401, "Не передан API-ключ Wildberries.")
        self.token = token
        self.base_url = (base_url or (config.WB_SANDBOX_BASE if config.WB_USE_SANDBOX else config.WB_API_BASE)).rstrip("/")
        self.timeout = timeout or config.WB_REQUEST_TIMEOUT

    def _request(self, path: str, payload: dict | list | None = None, retries: int = 2) -> dict:
        url = self.base_url + path
        headers = {
            "Authorization": self.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        last_error: WBError | None = None
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    if not raw.strip():
                        return {}
                    try:
                        parsed = json.loads(raw)
                    except json.JSONDecodeError:
                        return {"raw": raw}
                    return parsed if isinstance(parsed, dict) else {"data": parsed}
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                message = _extract_error(body)
                if exc.code in (401, 403):
                    raise WBError(
                        exc.code,
                        "Ключ не подошёл или у него нет доступа к категории «Контент». "
                        "Проверьте токен в кабинете WB: Настройки → Доступ к API.",
                        body[:300],
                    ) from exc
                if exc.code == 429:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    last_error = WBError(429, "WB ограничил частоту запросов. Повторим позже.", body[:300], retryable=True)
                    if attempt < retries:
                        time.sleep(min(float(retry_after) if retry_after else 2 ** (attempt + 1), 10))
                        continue
                    raise last_error from exc
                if exc.code >= 500:
                    last_error = WBError(exc.code, "WB временно недоступен. Повторим позже.", body[:300], retryable=True)
                    if attempt < retries:
                        time.sleep(2 ** (attempt + 1))
                        continue
                    raise last_error from exc
                raise WBError(exc.code, message or f"WB вернул ошибку {exc.code}.", body[:300]) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = WBError(0, "Не удалось связаться с WB. Проверьте соединение и повторите.", str(exc)[:300], retryable=True)
                if attempt < retries:
                    time.sleep(2 ** (attempt + 1))
                    continue
                raise last_error from exc
        if last_error:
            raise last_error
        raise WBError(0, "Неизвестная ошибка WB.")

    def validate_key(self) -> dict:
        data = self._request(
            "/content/v2/get/cards/list",
            {"settings": {"cursor": {"limit": 1}, "filter": {"withPhoto": -1}}},
        )
        cursor = data.get("cursor") or {}
        return {"valid": True, "cardsTotal": cursor.get("total", len(data.get("cards") or []))}

    def list_products(self, max_products: int | None = None) -> list[dict]:
        limit_total = max_products or config.MAX_SYNC_PRODUCTS
        cards: list[dict] = []
        cursor: dict = {"limit": min(100, limit_total)}
        while len(cards) < limit_total:
            payload = {
                "settings": {
                    "sort": {"ascending": True},
                    "cursor": cursor,
                    "filter": {"withPhoto": -1},
                }
            }
            data = self._request("/content/v2/get/cards/list", payload)
            page = data.get("cards") or []
            if not page:
                break
            cards.extend(page)
            if len(cards) >= limit_total:
                break
            next_cursor = data.get("cursor") or {}
            total = next_cursor.get("total")
            if total is not None and total < cursor.get("limit", 100):
                break
            updated_at = next_cursor.get("updatedAt")
            nm_id = next_cursor.get("nmID")
            if not updated_at and not nm_id:
                break
            cursor = {"limit": min(100, limit_total - len(cards))}
            if updated_at:
                cursor["updatedAt"] = updated_at
            if nm_id:
                cursor["nmID"] = nm_id
            time.sleep(0.7)
        return cards[:limit_total]

    def get_product(self, nm_id: int) -> dict:
        data = self._request(
            "/content/v2/get/cards/list",
            {
                "settings": {
                    "cursor": {"limit": 10},
                    "filter": {"withPhoto": -1, "textSearch": str(nm_id)},
                }
            },
        )
        for card in data.get("cards") or []:
            if int(card.get("nmID") or 0) == int(nm_id):
                return card
        raise WBError(404, "Карточка не найдена в WB. Возможно, она в корзине или удалена.")

    def update_product(self, card: dict, title: str, description: str) -> dict:
        if len(title) > 60:
            raise WBError(400, "Заголовок длиннее 60 символов — WB не примет карточку.")
        if len(description) < 1000 or len(description) > 5000:
            raise WBError(400, "Описание должно быть от 1000 до 5000 символов.")
        dimensions = card.get("dimensions") or {}
        payload: dict = {
            "nmID": int(card["nmID"]),
            "vendorCode": card.get("vendorCode") or "",
            "kizMarked": bool(card.get("kizMarked", False)),
            "brand": card.get("brand") or "",
            "title": title,
            "description": description,
            "characteristics": [
                {"id": item.get("id"), "value": item.get("value")}
                for item in (card.get("characteristics") or [])
                if item.get("id") is not None
            ],
            "sizes": [],
        }
        dim_payload = {
            key: dimensions[key]
            for key in ("length", "width", "height", "weightBrutto")
            if dimensions.get(key) is not None
        }
        if dim_payload:
            payload["dimensions"] = dim_payload
        for size in card.get("sizes") or []:
            size_payload = {}
            if size.get("chrtID") is not None:
                size_payload["chrtID"] = size["chrtID"]
            if size.get("techSize") is not None:
                size_payload["techSize"] = size["techSize"]
            if size.get("wbSize") is not None:
                size_payload["wbSize"] = size["wbSize"]
            if size.get("skus"):
                size_payload["skus"] = size["skus"]
            payload["sizes"].append(size_payload)
        if card.get("gtin"):
            payload["gtin"] = card["gtin"]
        documents = card.get("documents") or {}
        doc_items = []
        for item in documents.get("items") or []:
            doc = {
                key: item[key]
                for key in (
                    "id",
                    "type",
                    "number",
                    "productNumber",
                    "tradeName",
                    "applicant",
                    "startDate",
                    "endDate",
                    "isEndless",
                )
                if item.get(key) is not None
            }
            if doc:
                doc_items.append(doc)
        if doc_items or documents.get("excludeDocuments") is not None:
            payload["documents"] = {"items": doc_items}
            if documents.get("excludeDocuments") is not None:
                payload["documents"]["excludeDocuments"] = bool(documents["excludeDocuments"])
        response = self._request("/content/v2/cards/update", [payload])
        return {"accepted": True, "response": response}

    def get_metrics(self, nm_id: int) -> dict:
        return {
            "available": False,
            "note": "Метрики продаж подключаются через WB Analytics API — вне MVP.",
        }

    def check_card(self, nm_id: int, expected_title: str, expected_description: str) -> dict:
        card = self.get_product(nm_id)
        actual_title = str(card.get("title") or "").strip()
        actual_description = str(card.get("description") or "").strip()
        matched = (
            actual_title == expected_title.strip()
            and actual_description == expected_description.strip()
        )
        return {
            "matched": matched,
            "actualTitle": actual_title,
            "actualDescription": actual_description,
        }


DEMO_PRODUCTS = [
    {
        "nmID": 100001,
        "imtID": 200001,
        "nmUUID": "demo-100001",
        "subjectID": 7771,
        "subjectName": "Термокружки",
        "vendorCode": "DEMO-TERMO-500",
        "brand": "Demo Home",
        "title": "Термокружка 500 мл",
        "description": "Термокружка 500 мл. Двойные стенки, крышка. Подходит для офиса и прогулок.",
        "needKiz": False,
        "kizMarked": False,
        "photos": [
            {"big": "https://example.com/demo/termo-1.jpg"},
            {"big": "https://example.com/demo/termo-2.jpg"},
        ],
        "dimensions": {"length": 8, "width": 8, "height": 22, "weightBrutto": 0.35},
        "documents": {"items": [], "excludeDocuments": False},
        "characteristics": [
            {"id": 1, "name": "Объём", "value": ["500 мл"]},
            {"id": 2, "name": "Материал", "value": ["нержавеющая сталь"]},
            {"id": 3, "name": "Цвет", "value": ["графит"]},
        ],
        "sizes": [{"chrtID": 300001, "techSize": "0", "wbSize": "", "skus": ["2000000000001"]}],
        "updatedAt": "2026-12-20T10:00:00Z",
    },
    {
        "nmID": 100002,
        "imtID": 200002,
        "nmUUID": "demo-100002",
        "subjectID": 7772,
        "subjectName": "Органайзеры для косметики",
        "vendorCode": "DEMO-ORGANIZER",
        "brand": "Demo Home",
        "title": "Органайзер для косметики настольный с зеркалом и отделениями для кистей",
        "description": (
            "Настольный органайзер для косметики. Несколько отделений для помад, теней и кистей, "
            "откидное зеркало, компактный корпус. Подходит для туалетного столика. "
            "Материал — пластик. Цвет — белый. Легко протирать влажной салфеткой."
        ),
        "needKiz": False,
        "kizMarked": False,
        "photos": [{"big": "https://example.com/demo/organizer-1.jpg"}],
        "dimensions": {"length": 20, "width": 12, "height": 18, "weightBrutto": 0.5},
        "documents": {"items": [], "excludeDocuments": False},
        "characteristics": [
            {"id": 4, "name": "Материал", "value": ["пластик"]},
            {"id": 5, "name": "Цвет", "value": ["белый"]},
        ],
        "sizes": [{"chrtID": 300002, "techSize": "0", "wbSize": "", "skus": ["2000000000002"]}],
        "updatedAt": "2026-12-21T10:00:00Z",
    },
    {
        "nmID": 100003,
        "imtID": 200003,
        "nmUUID": "demo-100003",
        "subjectID": 7773,
        "subjectName": "Настольные лампы",
        "vendorCode": "DEMO-LAMP-USB",
        "brand": "Demo Light",
        "title": "Настольная лампа с USB и регулировкой яркости",
        "description": (
            "Настольная лампа с питанием от USB подходит для рабочего стола, чтения и учёбы. "
            "Регулировка яркости помогает выбрать комфортный уровень света, а гибкая ножка позволяет "
            "направить свет на рабочую зону. Компактное основание занимает немного места рядом с ноутбуком. "
            "Лампа подключается кабелем USB, который входит в комплект. Корпус выполнен из пластика белого цвета. "
            "Перед использованием ознакомьтесь с инструкцией. Протирайте корпус сухой мягкой тканью, "
            "не погружайте лампу в воду и не накрывайте её во время работы. При появлении запаха или дыма "
            "отключите устройство от USB. Лампа предназначена для бытового использования и не является игрушкой. "
            "Перед покупкой проверьте длину кабеля и характеристики, чтобы убедиться, что модель подходит под ваши задачи. "
            "Световой поток достаточен для чтения и работы за столом. Лампа подходит для дома, офиса и общежития. "
            "Яркость регулируется кнопкой на основании. Кабель USB входит в комплект. Установите лампу на ровную "
            "поверхность и не ставьте на неё тяжёлые предметы. Не используйте лампу рядом с открытым огнём и в сырых "
            "помещениях. При повреждении корпуса или кабеля не используйте устройство. Храните лампу в сухом месте. "
            "Перед длительным отсутствием отключайте её от USB. Сохраните инструкцию и соблюдайте правила безопасности. "
            "Лампа подходит для ежедневного использования и легко размещается на рабочем столе."
        ),
        "needKiz": False,
        "kizMarked": False,
        "photos": [
            {"big": "https://example.com/demo/lamp-1.jpg"},
            {"big": "https://example.com/demo/lamp-2.jpg"},
            {"big": "https://example.com/demo/lamp-3.jpg"},
        ],
        "dimensions": {"length": 15, "width": 12, "height": 30, "weightBrutto": 0.4},
        "documents": {"items": [], "excludeDocuments": False},
        "characteristics": [
            {"id": 6, "name": "Питание", "value": ["USB"]},
            {"id": 7, "name": "Регулировка яркости", "value": ["есть"]},
            {"id": 8, "name": "Цвет", "value": ["белый"]},
            {"id": 9, "name": "Материал", "value": ["пластик"]},
            {"id": 10, "name": "Назначение", "value": ["настольная"]},
        ],
        "sizes": [{"chrtID": 300003, "techSize": "0", "wbSize": "", "skus": ["2000000000003"]}],
        "updatedAt": "2026-12-22T10:00:00Z",
    },
]


class DemoWBAdapter:
    def validate_key(self) -> dict:
        return {"valid": True, "cardsTotal": len(DEMO_PRODUCTS), "demo": True}

    def list_products(self, max_products: int | None = None) -> list[dict]:
        limit = max_products or config.MAX_SYNC_PRODUCTS
        return [json.loads(json.dumps(card)) for card in DEMO_PRODUCTS[:limit]]

    def get_product(self, nm_id: int) -> dict:
        for card in DEMO_PRODUCTS:
            if int(card["nmID"]) == int(nm_id):
                return json.loads(json.dumps(card))
        raise WBError(404, "Демо-карточка не найдена.")

    def update_product(self, card: dict, title: str, description: str) -> dict:
        if len(title) > 60:
            raise WBError(400, "Заголовок длиннее 60 символов — WB не примет карточку.")
        if len(description) < 1000 or len(description) > 5000:
            raise WBError(400, "Описание должно быть от 1000 до 5000 символов.")
        return {
            "accepted": True,
            "demo": True,
            "response": {"status": "demo", "nmID": card.get("nmID"), "message": "Демо-публикация: реальная карточка WB не изменялась."},
        }

    def get_metrics(self, nm_id: int) -> dict:
        return {"available": False, "note": "Демо-режим: метрики не запрашиваются."}

    def check_card(self, nm_id: int, expected_title: str, expected_description: str) -> dict:
        return {
            "matched": True,
            "actualTitle": expected_title,
            "actualDescription": expected_description,
            "demo": True,
        }


def get_adapter(connection: dict):
    if connection.get("mode") == "demo":
        return DemoWBAdapter()
    credentials_raw = connection.get("credentials_encrypted") or ""
    if not credentials_raw:
        raise WBError(401, "Не найден API-ключ подключения. Переподключите Wildberries.")
    try:
        credentials = json.loads(crypto.decrypt_secret(credentials_raw))
    except (ValueError, json.JSONDecodeError) as exc:
        raise WBError(500, "Не удалось расшифровать API-ключ. Переподключите Wildberries.") from exc
    token = str(credentials.get("api_key") or "").strip()
    return WBAdapter(token)
