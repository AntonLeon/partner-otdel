#!/usr/bin/env python3
"""Сверка зависших платежей Сам.Эквайринга.

Запуск:
  python3 app/reconcile_payments.py --min-age 10
  python3 app/reconcile_payments.py --dry-run
"""

from __future__ import annotations

import argparse
import json

import billing
import db


def main() -> int:
    parser = argparse.ArgumentParser(description="Сверка платежей с Сам.Эквайрингом")
    parser.add_argument("--dry-run", action="store_true", help="ничего не менять")
    parser.add_argument("--min-age", type=int, default=10, help="не проверять платежи младше N минут")
    args = parser.parse_args()
    db.init_db()
    with db.db_session() as conn:
        result = billing.reconcile_pending_payments(
            conn, min_age_minutes=args.min_age, dry_run=args.dry_run
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
