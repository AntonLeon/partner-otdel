# Селлер-ИИ — сайт и ИИ-кабинет для селлеров

Публичный сайт и рабочий MVP личного кабинета, где нейросеть генерирует карточки товаров и ответы на отзывы для селлеров **Wildberries, Ozon и Яндекс Маркета**.

- Репозиторий: https://github.com/AntonLeon/partner-otdel
- Сайт: https://antonleon.github.io/partner-otdel/
- Кабинет: https://89-116-210-28.sslip.io:8443/

## Что уже есть

- **Лендинг**: оффер, возможности, примеры, тарифы, FAQ, кнопки в кабинет.
- **Кабинет (`app/`)**: регистрация по email, подключение Wildberries по API или демо-режим, синхронизация товаров, оценка здоровья карточек, генерация карточки, редактор и diff «было / стало», публикация через WB Content API, история версий и публикаций, генератор ответов на отзывы, тарифы и тестовая оплата, поддержка (FAQ и тикеты), админ-панель.
- **Бэкенд**: Python stdlib HTTP-сервер, SQLite (WAL), очередь публикаций с ретраями, шифрование API-ключей, интеграция с OpenRouter.
- **Фронтенд**: лёгкое SPA без сборки в `app/static/`.
- **SEO-статьи**: про ИИ для карточек WB, ответы на отзывы и SEO-ключи.
- **Контент-конвейер**: Markdown + frontmatter, проверка, обложки, sitemap, RSS, JSON-LD, IndexNow.
- **Автоматизации**: промпты в `automations/`.
- **Деплой сайта**: GitHub Actions → GitHub Pages при пуше в `main`.

## Быстрый старт

```bash
pnpm install
pnpm check
pnpm build
pnpm test:app
```

Запуск кабинета локально:

```bash
cp app/.env.example app/.env   # если файла ещё нет — создайте по примеру ниже
MOCK_LLM=1 pnpm app
# открыть http://127.0.0.1:3100/
```

Для реальной генерации нужен `OPENROUTER_API_KEY` в `app/.env` или окружении. Без него включите `MOCK_LLM=1`.

Локальный просмотр сайта:

```bash
mkdir -p /tmp/serve && ln -sfn "$PWD/dist" /tmp/serve/partner-otdel
python3 -m http.server 4174 --bind 127.0.0.1 --directory /tmp/serve
# открыть http://127.0.0.1:4174/partner-otdel/
```

## Команды

| Команда | Что делает |
|---|---|
| `pnpm check` | Проверяет frontmatter, ссылки, изображения, темы |
| `pnpm build` | Собирает сайт в `dist/` |
| `pnpm report` | Пишет отчёт в `reports/YYYY-MM-DD.md` |
| `pnpm cover -- --slug <slug>` | Генерирует обложку статьи |
| `pnpm cover -- --og` | Генерирует `public/og.png` |
| `pnpm telegram -- --article <slug> [--dry-run]` | Публикует статью в Telegram |
| `pnpm indexnow [--dry-run]` | Отправляет новые URL в IndexNow |
| `pnpm app` | Запускает кабинет на `127.0.0.1:3100` |
| `pnpm test:app` | Запускает тесты бэкенда |
| `pnpm app:reconcile` | Сверяет зависшие платежи Сам.Эквайринга |
| `pnpm app:refund -- --email <email>` | Помечает возврат и закрывает подписку |
| `pnpm app:check-selfwork` | Проверяет создание страницы оплаты у провайдера |

Перед коммитом: `pnpm check && pnpm build && pnpm test:app`.

## Переменные окружения кабинета

Файл `app/.env` (не коммитится, права `600` на сервере):

| Переменная | Назначение |
|---|---|
| `OPENROUTER_API_KEY` | Ключ OpenRouter для генерации |
| `OPENROUTER_MODEL` | Модель, по умолчанию `deepseek/deepseek-v4.1-flash-1214` |
| `MOCK_LLM=1` | Тестовая генерация без внешнего API |
| `APP_ENCRYPTION_KEY` | Ключ шифрования API-ключей маркетплейсов (или файл `ENCRYPTION_KEY_FILE`) |
| `ADMIN_EMAILS` | Email администраторов через запятую |
| `INVITE_CODE` | Необязательный код приглашения при регистрации |
| `PAYMENT_PROVIDER` | `mock` (по умолчанию) или `selfwork` |
| `SELFWORK_MERCHANT_ID`, `SELFWORK_API_KEY` | Реквизиты магазина Сам.Эквайринг (Самозанятые.рф) |
| `SELFWORK_SITE_URL` | Домен магазина для заголовков Origin/Referer |
| `SELFWORK_SIGNATURE_CONFIRMED` | `1` после подтверждения алгоритма подписи у провайдера |
| `SELFWORK_AMOUNT_ENFORCE` | `1` — отклонять webhook с несовпавшей суммой |
| `PUBLIC_APP_URL` | Публичный URL кабинета |
| `SITE_URL` | URL сайта для ссылок из кабинета |
| `WB_USE_SANDBOX=1` | Использовать песочницу WB Content API |
| `GLOBAL_DAILY_LIMIT` | Общий дневной лимит генераций |
| `TELEGRAM_BOT_USERNAME`, `TELEGRAM_BOT_TOKEN` | Для будущего входа через Telegram |

## Структура

- `site.config.json` — название, домен, basePath, `appUrl`, ключ IndexNow, ID Метрики.
- `content/articles/*.md` — статьи для селлеров.
- `content/pages/*.md` — статические страницы.
- `data/topics.json` — план тем и статусы.
- `data/affiliate-links.json`, `data/products.json` — партнёрские ссылки и карточки (пока пустые).
- `public/` — стили, обложки, favicon, og.png.
- `src/` — сборка сайта, проверка, отчёты, обложки, Telegram, IndexNow.
- `app/` — бэкенд и SPA кабинета.
- `automations/` — промпты для автоматизаций Capy.
- `reports/` — отчёты (коммитятся).

## Кабинет: что важно знать

- **MVP-сценарий**: Wildberries, генерация карточки и публикация заголовка и описания через Content API. Остальные поля карточки сохраняются из текущей версии.
- **Демо-режим**: три тестовых товара, генерация работает по-настоящему, публикация имитируется.
- **Оплата**: по умолчанию `mock` — реальные деньги не списываются. Реальный провайдер — Сам.Эквайринг (Самозанятые.рф): адаптер готов по публичной документации, но требует ключей магазина и подтверждения алгоритма подписи. Подробности — в `docs/SELFWORK.md`.
- **Отзывы**: ИИ готовит ответ, продавец копирует его в кабинет площадки. Автопубликации ответов в MVP нет.
- **Ozon и Яндекс Маркет**: адаптеры не реализованы, площадки указаны в планах.
- **Админка**: доступна пользователям из `ADMIN_EMAILS`.

Подробнее — в `docs/architecture.md`.

## Автоматизации Capy

| Автоматизация | Расписание (Europe/Moscow) | Промпт |
|---|---|---|
| Ежедневная статья для селлеров | `0 10 * * *` | `automations/daily-content.md` |
| Недельный отчёт по сайту и кабинету | `0 11 * * 1` | `automations/weekly-report.md` |
| Месячный план тем | `0 12 1 * *` | `automations/monthly-strategy.md` |

## Деплой

Сайт — GitHub Pages: `url: https://antonleon.github.io`, `basePath: /partner-otdel`.

Кабинет — VPS: systemd-сервис `seller-ai.service` на `127.0.0.1:3100`, reverse proxy Caddy с HTTPS. При обновлении бэкенда:

```bash
# локально
COPYFILE_DISABLE=1 tar -czf /tmp/seller-ai.tgz -C app --exclude='data' --exclude='.env' --exclude='__pycache__' --exclude='._*' .
scp /tmp/seller-ai.tgz vps:/tmp/
ssh vps 'tar -xzf /tmp/seller-ai.tgz -C /opt/seller-ai && systemctl restart seller-ai && systemctl is-active seller-ai'
```

Не коммитьте `.env`, `app/data/`, ключи и токены.

## Правовые заметки

- На сайте есть политика конфиденциальности и раскрытие.
- Не обещайте гарантированный доход и не публикуйте выдуманные кейсы.
- Для реальной оплаты и договоров нужны реквизиты продавца и оферта.
- Реклама и партнёрские материалы в Telegram требуют маркировки (ERID).
