"""Оценка «здоровья» карточки WB и преобразование данных карточки."""

from __future__ import annotations

import json


def compute_health(card: dict) -> dict:
    title = str(card.get("title") or "").strip()
    description = str(card.get("description") or "").strip()
    characteristics = card.get("characteristics") or []
    dimensions = card.get("dimensions") or {}
    photos = card.get("photos") or []
    issues: list[dict] = []
    score = 100

    if not title:
        score -= 30
        issues.append({"severity": "error", "message": "Заголовок не заполнен."})
    else:
        if len(title) < 30:
            score -= 10
            issues.append({"severity": "warning", "message": f"Короткий заголовок: {len(title)} символов (рекомендуем 30–60)."})
        if len(title) > 60:
            score -= 25
            issues.append({"severity": "error", "message": f"Заголовок длиннее 60 символов: {len(title)}."})

    if not description:
        score -= 30
        issues.append({"severity": "error", "message": "Описание не заполнено."})
    else:
        if len(description) < 1000:
            score -= 25
            issues.append({"severity": "error", "message": f"Описание короче 1000 символов: {len(description)}."})
        if len(description) > 2000:
            score -= 10
            issues.append({"severity": "warning", "message": f"Описание длиннее 2000 символов: {len(description)}."})
        if len(description) > 5000:
            score -= 25
            issues.append({"severity": "error", "message": f"Описание длиннее 5000 символов: {len(description)}."})

    if len(characteristics) < 3:
        score -= 10
        issues.append({"severity": "warning", "message": f"Мало заполненных характеристик: {len(characteristics)}."})

    dim_values = [dimensions.get(key) for key in ("length", "width", "height", "weightBrutto")]
    if not dimensions or any(value in (None, 0, "") for value in dim_values):
        score -= 10
        issues.append({"severity": "warning", "message": "Не заполнены габариты или вес."})

    if len(photos) < 3:
        score -= 10
        issues.append({"severity": "warning", "message": f"Мало фото: {len(photos)} (рекомендуем 3 и больше)."})

    return {"score": max(0, min(100, score)), "issues": issues}


def product_fields_from_card(card: dict) -> dict:
    health = compute_health(card)
    return {
        "external_id": str(card.get("nmID") or ""),
        "vendor_code": str(card.get("vendorCode") or ""),
        "title": str(card.get("title") or ""),
        "description": str(card.get("description") or ""),
        "brand": str(card.get("brand") or ""),
        "subject_id": card.get("subjectID"),
        "subject_name": str(card.get("subjectName") or ""),
        "raw_json": json.dumps(card, ensure_ascii=False),
        "health_score": health["score"],
        "health_issues_json": json.dumps(health["issues"], ensure_ascii=False),
        "photos_json": json.dumps(card.get("photos") or [], ensure_ascii=False),
    }


def card_from_product_row(row) -> dict:
    try:
        card = json.loads(row["raw_json"] or "{}")
    except json.JSONDecodeError:
        card = {}
    card["nmID"] = int(row["external_id"]) if str(row["external_id"]).isdigit() else row["external_id"]
    card["vendorCode"] = row["vendor_code"]
    card["title"] = row["title"]
    card["description"] = row["description"]
    card["brand"] = row["brand"]
    card["subjectName"] = row["subject_name"]
    if row["subject_id"] is not None:
        card["subjectID"] = row["subject_id"]
    return card
