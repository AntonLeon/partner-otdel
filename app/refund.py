#!/usr/bin/env python3
"""Отметка возврата платежа и закрытие подписки (сайт-сторона).

Деньги возвращаются отдельно в кабинете Самозанятые.рф. Скрипт помечает платёж
как refunded и закрывает активную подписку пользователя.

Примеры:
  python3 app/refund.py --email user@example.com --note "по просьбе пользователя"
  python3 app/refund.py --payment 42 --note "ошибочная оплата"
"""

from __future__ import annotations

import argparse
import json

import billing
import db


def main() -> int:
    parser = argparse.ArgumentParser(description="Возврат платежа (сайт-сторона)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--email", help="email пользователя (берём последний успешный платёж)")
    group.add_argument("--payment", type=int, help="id платежа")
    parser.add_argument("--note", default="", help="причина возврата")
    args = parser.parse_args()
    db.init_db()
    with db.db_session() as conn:
        result = billing.refund_payment(
            conn, payment_id=args.payment, email=args.email, note=args.note
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
