# Сам.Эквайринг (Самозанятые.рф) — подключение оплаты

Провайдер: **Сам.Эквайринг** (Самозанятые.рф / selfwork), сценарий «Смарт-оплата».
Пока у магазина нет ключей, кабинет работает в тестовом режиме `PAYMENT_PROVIDER=mock`.

## 1. Что взять в кабинете Самозанятые.рф

| Что | Где взять | Переменная |
|---|---|---|
| ID магазина | кабинет → реквизиты магазина | `SELFWORK_MERCHANT_ID` |
| API-ключ | кабинет → API | `SELFWORK_API_KEY` |
| Домен магазина | кабинет → параметры магазина | `SELFWORK_SITE_URL` |
| Подтверждение подписи | после проверки алгоритма | `SELFWORK_SIGNATURE_CONFIRMED=1` |

`SELFWORK_SITE_URL` — публичный адрес кабинета, например
`https://89-116-210-28.sslip.io:8443`. Он уходит в заголовках `Origin` и `Referer`
при создании платежа.

## 2. Что прописать в кабинете провайдера

- Сайт магазина: `https://89-116-210-28.sslip.io:8443`
- Успешная оплата: `https://89-116-210-28.sslip.io:8443/payment/success`
- Неудачная оплата: `https://89-116-210-28.sslip.io:8443/payment/cancel`
- Возврат с оплаты: `https://89-116-210-28.sslip.io:8443/payment/return`
- Callback-уведомления: `https://89-116-210-28.sslip.io:8443/api/billing/webhook/selfwork`

## 3. Переменные окружения

Добавить в `/opt/seller-ai/.env` (права `600`, не коммитить):

```env
PAYMENT_PROVIDER=selfwork
SELFWORK_MERCHANT_ID=
SELFWORK_API_KEY=
SELFWORK_SITE_URL=https://89-116-210-28.sslip.io:8443
SELFWORK_SIGNATURE_CONFIRMED=0
SELFWORK_AMOUNT_ENFORCE=0
```

После получения ключей и подтверждения алгоритма подписи:

```env
SELFWORK_SIGNATURE_CONFIRMED=1
```

Затем перезапустить сервис:

```bash
systemctl restart seller-ai
systemctl is-active seller-ai
```

## 4. Как устроен платёж

1. Пользователь выбирает тариф в кабинете.
2. `POST /api/billing/checkout` создаёт запись `payments` в статусе `pending`.
3. Браузер открывает `/api/billing/selfwork/pay/<token>`.
4. Сервер вызывает `POST https://pro.selfwork.ru/merchant/v1/init` и отдаёт
   HTML-страницу «Смарт-оплаты» как есть.
5. После оплаты провайдер возвращает пользователя на `/payment/success` или
   `/payment/return`; страница опрашивает `/api/billing/status`.
6. Подтверждение приходит двумя путями:
   - webhook `POST /api/billing/webhook/selfwork` (событие `payment.succeeded`);
   - опрос `GET /api/billing/poll/<payment_id>` (статус у провайдера).
7. Подтверждение идемпотентно: `UPDATE payments SET status='succeeded' WHERE id=? AND status='pending'`.
   Повторный webhook или опрос не продлевает подписку дважды.
8. Активная подписка продлевается от текущей даты окончания, а не создаётся заново.

## 5. Подпись запросов и webhook

По публичной документации известен список полей подписи, но не сам алгоритм.
В адаптере используется вариант, подтверждённый тестовым `init` на одобренном
магазине:

```
sha256(order_id + amount + info[0][name] + info[0][quantity] + info[0][amount] + api_key)
```

Для webhook:

```
sha256(order_id + amount + api_key)
```

Пока алгоритм не подтверждён у провайдера, `SELFWORK_SIGNATURE_CONFIRMED` должен
оставаться `0` — адаптер вернёт понятную ошибку и не создаст платёж.

## 6. Тестовый режим (mock)

`PAYMENT_PROVIDER=mock` — реальные деньги не списываются. Пользователь попадает
на внутреннюю страницу `/api/billing/mock/pay/<token>`, нажимает «Подтвердить
оплату (тест)» и возвращается на `/payment/success`. Весь остальной сценарий
(запись платежа, активация подписки, история) работает так же, как с провайдером.

Тестовые маршруты доступны только при явном `PAYMENT_PROVIDER=mock` или при
локальном `PUBLIC_APP_URL` на `127.0.0.1`/`localhost`.

## 7. Сверка и возвраты

Сверка зависших платежей (для `selfwork`):

```bash
python3 app/reconcile_payments.py --min-age 10
python3 app/reconcile_payments.py --dry-run
```

Скрипт спрашивает статус у провайдера, подтверждает оплаченные платежи и
помечает брошенные попытки старше 24 часов как `failed`.

Возврат (деньги возвращаются отдельно в кабинете Самозанятые.рф):

```bash
python3 app/refund.py --email user@example.com --note "по просьбе пользователя"
python3 app/refund.py --payment 42 --note "ошибочная оплата"
```

Скрипт помечает платёж `refunded` и закрывает активную подписку.

## 8. Безопасность

- Не коммитить `.env`, ключи и `app/data/`.
- Не печатать значения ключей в логи и чат.
- Проверять подпись webhook и сумму платежа.
- После подключения реальных платежей включить `SELFWORK_AMOUNT_ENFORCE=1`.
