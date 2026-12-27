"""AI-пайплайн: генерация карточек товаров и ответов на отзывы через OpenRouter."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

import config


class LLMError(Exception):
    pass


CARD_SYSTEM_PROMPT = """Ты — опытный контент-маркетолог и SEO-редактор для селлеров Wildberries, Ozon и Яндекс Маркета. Ты собираешь честную продающую карточку товара на русском языке.

Правила:
- Используй только факты из вводных. Не выдумывай состав, размеры, материалы, сертификаты, сроки, скидки и результаты.
- Без кликбейта, CAPS, спама ключевыми словами, обещаний дохода и медицинских обещаний.
- Пиши конкретно и понятно, без канцелярита.
- Заголовок — до 60 символов, без названия маркетплейса.
- Описание — 900–1500 символов, обычным текстом, абзацами; без markdown-разметки.
- Ключевые слова — 10–15 живых поисковых фраз, без повторов.
- Если данных не хватает, не придумывай: сформулируй нейтрально и добавь пункт в checklist.

Верни строго один JSON-объект без markdown и пояснений:
{
  "title": "заголовок до 60 символов",
  "titleAlternatives": ["3 альтернативных заголовка"],
  "shortDescription": "короткое описание до 200 символов",
  "description": "подробное описание 900–1500 символов",
  "keywords": ["10–15 ключевых фраз"],
  "benefits": ["5–7 преимуществ"],
  "infographic": ["5–7 идей для инфографики"],
  "seoTitle": "SEO-заголовок до 70 символов",
  "checklist": ["5 пунктов, что проверить перед публикацией"]
}"""

WB_CARD_SYSTEM_PROMPT = """Ты — опытный контент-маркетолог и SEO-редактор для карточек Wildberries. Ты переписываешь заголовок и описание товара на русском языке, чтобы карточка лучше проходила по SEO и понятнее объясняла покупателю ценность товара.

Требования Wildberries:
- title: до 60 символов, без CAPS, без названия маркетплейса, без спама и повторов.
- description: от 1000 до 2000 символов (минимум WB — 1000, максимум — 5000), обычным текстом, абзацами, без markdown-разметки.
- Используй только факты из ввода: текущее описание, характеристики, габариты, бренд, категорию. Не выдумывай состав, материалы, сертификаты, сроки, скидки и результаты.
- Без кликбейта, обещаний дохода, медицинских обещаний и сравнений с конкурентами.
- Ключевые слова — 10–15 живых поисковых фраз; они должны органично входить в заголовок и описание, без переспама.
- Если данных не хватает, не придумывай: сформулируй нейтрально и добавь пункт в checklist.

Верни строго один JSON-объект без markdown и пояснений:
{
  "title": "заголовок до 60 символов",
  "titleAlternatives": ["3 альтернативных заголовка"],
  "shortDescription": "короткое описание до 200 символов",
  "description": "подробное описание 1000–2000 символов",
  "keywords": ["10–15 ключевых фраз"],
  "benefits": ["5–7 преимуществ"],
  "infographic": ["5–7 идей для инфографики"],
  "seoTitle": "SEO-заголовок до 70 символов",
  "checklist": ["5 пунктов, что проверить перед публикацией"]
}"""

REVIEW_SYSTEM_PROMPT = """Ты — специалист по работе с отзывами на маркетплейсах. Ты пишешь ответы от имени продавца на русском языке.

Правила:
- Вежливо и по делу, без споров, обвинений и давления.
- Не обещай того, что продавец не может гарантировать.
- Если отзыв негативный: признай проблему, предложи решение — уточнить детали в чате, заменить или вернуть товар по правилам площадки.
- Не раскрывай личные данные, не проси паспорт, карту или другие чувствительные сведения.
- Не используй шаблонные фразы без конкретики и не упоминай, что ответ написан ИИ.
- Учитывай оценку, тон и цель ответа.
- Ответ — 40–120 слов; короткий вариант — до 30 слов.

Верни строго один JSON-объект без markdown и пояснений:
{
  "sentiment": "positive | neutral | negative",
  "reply": "ответ 40–120 слов",
  "shortReply": "короткий ответ до 30 слов",
  "tags": ["2–4 тега"],
  "action": "что сделать продавцу после ответа"
}"""

MOCK_WB_DESCRIPTION = (
    "Термокружка объёмом 500 мл создана для офиса, прогулок и поездок. Двойные стенки помогают дольше сохранять "
    "температуру напитка: утром можно налить горячий кофе или чай, а в дороге — холодный напиток. Герметичная крышка "
    "с уплотнителем снижает риск протечек, поэтому кружку удобно носить в сумке или рюкзаке. Корпус выполнен из "
    "нержавеющей стали, крышка — из пластика без резкого запаха. Кружка не требует сложного ухода: её достаточно "
    "промыть тёплой водой с мягким моющим средством после использования. Перед первым применением рекомендуется "
    "промыть изделие и проверить, плотно ли закрывается крышка. Не используйте абразивные губки и не мойте кружку "
    "в посудомоечной машине, если это не указано в инструкции производителя. Объём 500 мл подходит для стандартной "
    "чашки кофе или чая. Компактные размеры позволяют хранить кружку в ящике стола или в боковом кармане рюкзака. "
    "Термокружка подойдёт тем, кто ценит удобство и не хочет каждый раз покупать напиток навынос. В комплект входит "
    "кружка и съёмная крышка. Перед покупкой проверьте габариты и убедитесь, что объём подходит под ваши задачи. "
    "Изделие легко мыть вручную, а широкое горлышко упрощает уход. Если вы ищете практичный подарок коллеге, "
    "другу или близкому человеку, термокружка станет полезным повседневным аксессуаром. Она подходит для дома, "
    "дачи, автомобиля и рабочих поездок. Сочетание простого дизайна и понятных функций делает её универсальным "
    "выбором для разных сценариев использования. Перед использованием ознакомьтесь с инструкцией и соблюдайте "
    "рекомендации по уходу, чтобы сохранить внешний вид изделия на долгое время."
)


def call_openrouter(messages: list[dict], max_tokens: int, temperature: float) -> str:
    if config.MOCK_LLM:
        return mock_llm(messages)
    if not config.OPENROUTER_API_KEY:
        raise LLMError("OPENROUTER_API_KEY не настроен")
    payload = {
        "model": config.OPENROUTER_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": config.SITE_URL,
        "X-Title": "Seller AI Cabinet",
    }

    def request(payload_data: dict) -> dict:
        req = urllib.request.Request(
            config.OPENROUTER_URL,
            data=json.dumps(payload_data).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        data = request(payload)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if exc.code == 400 and "response_format" in body:
            payload.pop("response_format", None)
            try:
                data = request(payload)
            except Exception as retry_exc:  # noqa: BLE001
                raise LLMError(f"OpenRouter retry failed: {retry_exc}") from retry_exc
        else:
            raise LLMError(f"OpenRouter HTTP {exc.code}: {body[:300]}") from exc
    except Exception as exc:  # noqa: BLE001
        raise LLMError(f"OpenRouter request failed: {exc}") from exc

    if isinstance(data, dict) and data.get("error"):
        raise LLMError(f"OpenRouter error: {str(data['error'])[:300]}")

    for attempt in range(2):
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices:
            raise LLMError("OpenRouter returned unexpected response")
        choice = choices[0] or {}
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content
        finish_reason = choice.get("finish_reason")
        usage = data.get("usage") or {}
        if attempt == 0:
            if finish_reason == "length":
                payload["max_tokens"] = min(int(payload.get("max_tokens", max_tokens)) * 2, 8192)
            elif "response_format" in payload:
                payload.pop("response_format", None)
            try:
                data = request(payload)
                continue
            except Exception as retry_exc:  # noqa: BLE001
                raise LLMError(f"OpenRouter retry failed: {retry_exc}") from retry_exc
        raise LLMError(
            f"OpenRouter returned empty content (finish_reason={finish_reason}, usage={usage})"
        )
    raise LLMError("OpenRouter returned empty content")


def parse_json_response(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise LLMError("Модель вернула не JSON")
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError("Не удалось разобрать JSON модели") from exc
    if not isinstance(data, dict):
        raise LLMError("Модель вернула не объект")
    return data


def string_list(value, max_items: int, max_len: int) -> list[str]:
    if isinstance(value, str):
        value = [line.strip() for line in value.splitlines() if line.strip()]
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        text = str(item).strip()
        if text:
            result.append(text[:max_len])
        if len(result) >= max_items:
            break
    return result


def normalize_card(data: dict) -> dict:
    title = str(data.get("title") or "").strip()[:120]
    description = str(data.get("description") or "").strip()[:6000]
    if not title or not description:
        raise LLMError("Модель вернула неполную карточку")
    return {
        "title": title,
        "titleAlternatives": string_list(data.get("titleAlternatives"), 5, 120),
        "shortDescription": str(data.get("shortDescription") or "").strip()[:400],
        "description": description,
        "keywords": string_list(data.get("keywords"), 20, 120),
        "benefits": string_list(data.get("benefits"), 12, 300),
        "infographic": string_list(data.get("infographic"), 12, 300),
        "seoTitle": str(data.get("seoTitle") or "").strip()[:160],
        "checklist": string_list(data.get("checklist"), 10, 300),
    }


def normalize_review(data: dict) -> dict:
    reply = str(data.get("reply") or "").strip()[:4000]
    if not reply:
        raise LLMError("Модель вернула пустой ответ на отзыв")
    sentiment = str(data.get("sentiment") or "neutral").strip().lower()
    if sentiment not in ("positive", "neutral", "negative"):
        sentiment = "neutral"
    return {
        "sentiment": sentiment,
        "reply": reply,
        "shortReply": str(data.get("shortReply") or "").strip()[:500],
        "tags": string_list(data.get("tags"), 6, 60),
        "action": str(data.get("action") or "").strip()[:500],
    }


def fit_title(title: str, max_len: int = 60) -> str:
    text = re.sub(r"\s+", " ", title).strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.;:—-")[:max_len]


def validate_wb_card(title: str, description: str) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    title = (title or "").strip()
    description = (description or "").strip()
    if not title:
        errors.append("Заголовок не заполнен.")
    elif len(title) > 60:
        errors.append(f"Заголовок длиннее 60 символов ({len(title)}). WB не примет карточку.")
    if not description:
        errors.append("Описание не заполнено.")
    else:
        if len(description) < 1000:
            errors.append(f"Описание короче 1000 символов ({len(description)}). WB требует минимум 1000.")
        if len(description) > 5000:
            errors.append(f"Описание длиннее 5000 символов ({len(description)}). WB не примет карточку.")
        elif len(description) > 2000:
            warnings.append(f"Описание длиннее 2000 символов ({len(description)}). Стандартный лимит WB — 2000.")
    return {"errors": errors, "warnings": warnings}


def build_card_prompt(data: dict) -> str:
    return "\n".join(
        [
            f"Маркетплейс: {data['marketplace']}",
            f"Товар: {data['productName']}",
            f"Категория: {data['category'] or 'не указана'}",
            f"Бренд: {data['brand'] or 'не указан'}",
            f"Цена: {data['price'] or 'не указана'}",
            f"Характеристики и особенности: {data['features']}",
            f"Целевая аудитория: {data['audience'] or 'не указана'}",
            f"Тон: {data['tone']}",
            f"Ключевые запросы: {data['keywords'] or 'не заданы'}",
        ]
    )


def build_review_prompt(data: dict) -> str:
    return "\n".join(
        [
            f"Маркетплейс: {data['marketplace']}",
            f"Товар: {data['productName']}",
            f"Оценка: {data['rating']} из 5",
            f"Текст отзыва: {data['reviewText']}",
            f"Тон ответа: {data['tone']}",
            f"Цель: {data['goal']}",
            f"Подпись: {data['signature'] or 'без подписи'}",
        ]
    )


def build_wb_prompt(product: dict, tone: str) -> str:
    characteristics = product.get("characteristics") or []
    char_lines = []
    for item in characteristics[:40]:
        name = str(item.get("name") or "").strip()
        value = item.get("value")
        if isinstance(value, list):
            value_text = ", ".join(str(v) for v in value if str(v).strip())
        else:
            value_text = str(value or "").strip()
        if name and value_text:
            char_lines.append(f"- {name}: {value_text}")
    dimensions = product.get("dimensions") or {}
    dim_text = ", ".join(
        f"{key}: {dimensions.get(key)}"
        for key in ("length", "width", "height", "weightBrutto")
        if dimensions.get(key) is not None
    )
    return "\n".join(
        [
            "Маркетплейс: Wildberries",
            f"Товар: {product.get('title') or ''}",
            f"Артикул продавца: {product.get('vendorCode') or ''}",
            f"Бренд: {product.get('brand') or 'не указан'}",
            f"Категория: {product.get('subjectName') or 'не указана'}",
            f"Текущее описание: {product.get('description') or 'не заполнено'}",
            "Характеристики:\n" + ("\n".join(char_lines) if char_lines else "- не заполнены"),
            f"Габариты: {dim_text or 'не заполнены'}",
            f"Количество фото: {len(product.get('photos') or [])}",
            f"Тон: {tone}",
        ]
    )


def mock_llm(messages: list[dict]) -> str:
    system_text = messages[0]["content"] if messages else ""
    user_text = messages[-1]["content"] if messages else ""
    if "Текст отзыва:" in user_text:
        negative = any(word in user_text.lower() for word in ("плох", "брак", "сломал", "разочаров"))
        return json.dumps(
            {
                "sentiment": "negative" if negative else "positive",
                "reply": (
                    "Здравствуйте! Спасибо за подробный отзыв. Нам жаль, что товар не оправдал ожиданий. "
                    "Пожалуйста, напишите нам в чат на площадке: уточним детали заказа и поможем с заменой "
                    "или возвратом по правилам маркетплейса."
                    if negative
                    else "Здравствуйте! Спасибо за отзыв и высокую оценку. Рады, что товар вам подошёл. "
                    "Если появятся вопросы по использованию, напишите нам в чат на площадке — подскажем."
                ),
                "shortReply": "Спасибо за отзыв! Напишите нам в чат — поможем решить вопрос.",
                "tags": ["качество", "возврат"] if negative else ["качество", "доставка"],
                "action": "Уточнить детали заказа в чате и проверить партию товара."
                if negative
                else "Поблагодарить покупателя и сохранить отзыв как социальное доказательство.",
            },
            ensure_ascii=False,
        )
    if "Требования Wildberries" in system_text:
        return json.dumps(
            {
                "title": "Термокружка 500 мл с герметичной крышкой",
                "titleAlternatives": [
                    "Термокружка 500 мл: держит тепло и не протекает",
                    "Термокружка для офиса и прогулок, 500 мл",
                    "Термокружка из нержавеющей стали с крышкой",
                ],
                "shortDescription": "Термокружка 500 мл с двойными стенками и герметичной крышкой — удобно брать с собой.",
                "description": MOCK_WB_DESCRIPTION,
                "keywords": [
                    "термокружка 500 мл",
                    "термокружка с крышкой",
                    "термокружка для офиса",
                    "термокружка в дорогу",
                    "термокружка нержавеющая сталь",
                    "кружка с крышкой",
                    "термокружка для чая",
                    "термокружка для кофе",
                    "термокружка в машину",
                    "термокружка в подарок",
                ],
                "benefits": [
                    "Двойные стенки дольше сохраняют температуру",
                    "Герметичная крышка снижает риск протечек",
                    "Объём 500 мл для офиса и прогулок",
                    "Корпус из нержавеющей стали",
                    "Удобно мыть вручную",
                ],
                "infographic": [
                    "Крупный план крышки и уплотнителя",
                    "Сравнение температуры через 2 и 4 часа",
                    "Термокружка в руке и в сумке",
                    "Схема двойных стенок",
                    "Блок «что внутри комплекта»",
                ],
                "seoTitle": "Термокружка 500 мл с герметичной крышкой — купить",
                "checklist": [
                    "Проверить, что все характеристики подтверждены",
                    "Сверить объём и материал с этикеткой",
                    "Добавить фото комплекта",
                    "Проверить ключевые слова на повторы",
                    "Убедиться, что нет обещаний, которых нет в инструкции",
                ],
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "title": "Термокружка 500 мл с герметичной крышкой",
            "titleAlternatives": [
                "Термокружка 500 мл: держит тепло и не протекает",
                "Термокружка для офиса и прогулок, 500 мл",
                "Термокружка из нержавеющей стали с крышкой",
            ],
            "shortDescription": "Термокружка 500 мл с двойными стенками и герметичной крышкой — удобно брать с собой.",
            "description": MOCK_WB_DESCRIPTION,
            "keywords": [
                "термокружка 500 мл",
                "термокружка с крышкой",
                "термокружка для офиса",
                "термокружка в дорогу",
                "термокружка нержавеющая сталь",
            ],
            "benefits": [
                "Двойные стенки дольше сохраняют температуру",
                "Герметичная крышка снижает риск протечек",
                "Объём 500 мл для офиса и прогулок",
                "Корпус из нержавеющей стали",
                "Удобно мыть вручную",
            ],
            "infographic": [
                "Крупный план крышки и уплотнителя",
                "Сравнение температуры через 2 и 4 часа",
                "Термокружка в руке и в сумке",
                "Схема двойных стенок",
                "Блок «что внутри комплекта»",
            ],
            "seoTitle": "Термокружка 500 мл с герметичной крышкой — купить",
            "checklist": [
                "Проверить, что все характеристики подтверждены",
                "Сверить объём и материал с этикеткой",
                "Добавить фото комплекта",
                "Проверить ключевые слова на повторы",
                "Убедиться, что нет обещаний, которых нет в инструкции",
            ],
        },
        ensure_ascii=False,
    )


def generate_card(input_data: dict) -> dict:
    messages = [
        {"role": "system", "content": CARD_SYSTEM_PROMPT},
        {"role": "user", "content": build_card_prompt(input_data)},
    ]
    raw = call_openrouter(messages, max_tokens=3000, temperature=0.7)
    return normalize_card(parse_json_response(raw))


def generate_review(input_data: dict) -> dict:
    messages = [
        {"role": "system", "content": REVIEW_SYSTEM_PROMPT},
        {"role": "user", "content": build_review_prompt(input_data)},
    ]
    raw = call_openrouter(messages, max_tokens=1600, temperature=0.6)
    return normalize_review(parse_json_response(raw))


def generate_wb_card(product: dict, tone: str) -> dict:
    messages = [
        {"role": "system", "content": WB_CARD_SYSTEM_PROMPT},
        {"role": "user", "content": build_wb_prompt(product, tone)},
    ]
    raw = call_openrouter(messages, max_tokens=4000, temperature=0.7)
    result = normalize_card(parse_json_response(raw))
    result["title"] = fit_title(result["title"], 60)
    result["description"] = result["description"][:5000]
    if len(result["description"]) < 1000:
        messages.append({"role": "assistant", "content": raw})
        messages.append(
            {
                "role": "user",
                "content": "Описание получилось короче 1000 символов. Расширь его до 1000–2000 символов, "
                "используя только подтверждённые характеристики из ввода. Не выдумывай новые факты. "
                "Верни тот же JSON-объект.",
            }
        )
        try:
            raw_retry = call_openrouter(messages, max_tokens=4000, temperature=0.6)
            retry = normalize_card(parse_json_response(raw_retry))
            retry["title"] = fit_title(retry["title"], 60)
            retry["description"] = retry["description"][:5000]
            if len(retry["description"]) > len(result["description"]):
                result = retry
        except LLMError:
            pass
    return result
