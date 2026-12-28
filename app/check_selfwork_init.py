#!/usr/bin/env python3
"""Живая проверка создания платёжной страницы (init) у Сам.Эквайринга.

Создаёт неоплаченный заказ и печатает, что вернул провайдер: страницу оплаты
или текст ошибки. Деньги не списывает.

Запуск:
  python3 app/check_selfwork_init.py [order_id] [сумма_в_копейках]
"""

from __future__ import annotations

import sys

import billing
import config


def main() -> int:
    order_id = sys.argv[1] if len(sys.argv) > 1 else "900001"
    amount_kopecks = sys.argv[2] if len(sys.argv) > 2 else "190000"
    try:
        amount_rub = int(amount_kopecks) / 100
    except ValueError:
        print("Сумма должна быть целым числом копеек.")
        return 1
    print(f"site={config.SELFWORK_SITE_URL or '(не задан)'} order_id={order_id} amount={amount_kopecks} коп.")
    payment = {"id": order_id, "amount": amount_rub, "plan": "starter"}
    try:
        html = billing.SelfworkAdapter().init_page(payment)
    except billing.BillingError as exc:
        print(f"Ошибка: {exc.message}")
        return 1
    low = html.lower()
    markers = ["некорректн", "ошибк", "error", "заблокирован", "отклонен", "подпис"]
    hits = [marker for marker in markers if marker in low]
    print(f"Длина ответа: {len(html)} символов")
    print("Подозрительные слова:", hits or "нет")
    print("--- первые 700 символов ---")
    print(html[:700])
    print("--- признаки формы оплаты ---")
    for pattern in ("<form", "<button", "pay", "input", "script", "карт"):
        print(f"  {pattern!r}: {low.count(pattern)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
