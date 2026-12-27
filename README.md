# Партнёрский отдел — сайт и конвейер агентства

Сайт и рабочие материалы агентства, которое запускает и ведёт партнёрские программы для селлеров **Wildberries, Ozon и Яндекс Маркета**.

- Репозиторий сайта: https://github.com/AntonLeon/partner-otdel
- Приватная CRM: https://github.com/AntonLeon/partner-otdel-crm
- Демо-сайт: https://antonleon.github.io/partner-otdel/

## Что уже есть

- **Лендинг**: оффер, услуги, процесс, калькулятор комиссии, тарифы, FAQ, форма заявки.
- **Калькулятор**: считает прибыль до партнёрки, максимальную комиссию партнёра и прибыль при 10% и 15%.
- **SEO-статьи**: WB Инфлюенс, Ozon Кабинет блогера, Яндекс Маркет, расчёт оплаты блогерам.
- **Контент-конвейер**: Markdown + frontmatter, проверка, обложки, sitemap, RSS, JSON-LD, IndexNow.
- **CRM-шаблоны**: лиды, клиенты, партнёры, офферы — в приватном репозитории.
- **Шаблоны работы**: аудит, КП, сообщения селлеру и блогеру, отчёт.
- **Автоматизации**: промпты в `automations/`.
- **Деплой**: GitHub Actions → GitHub Pages при пуше в `main`.

## Быстрый старт

```bash
pnpm install
pnpm check
pnpm build
pnpm report
```

Локальный просмотр:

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
| `pnpm report` | Пишет отчёт в `reports/YYYY-MM-DD.md` (контент + CRM) |
| `pnpm cover -- --slug <slug>` | Генерирует обложку статьи |
| `pnpm cover -- --og` | Генерирует `public/og.png` |
| `pnpm telegram -- --article <slug> [--dry-run]` | Публикует статью в Telegram |
| `pnpm indexnow [--dry-run]` | Отправляет новые URL в IndexNow |

## Контакты и заявки

В `site.config.json`:

- `contactTelegram` — ссылка на ваш Telegram (например, `https://t.me/username`). Пока пусто.
- `contactEmail` — почта для заявок. Сейчас `hello@partner-otdel.ru` (домен ещё не куплен).
- `leadWebhook` — опциональный URL, куда форма отправит JSON заявки (например, вебхук вашего бота или serverless-функции). Если пусто, форма копирует заявку и открывает Telegram/почту.

Чтобы заявки приходили автоматически, нужен вебхук (Telegram-бот, Cloudflare Worker или сервер на VPS). Это следующий шаг после настройки контактов.

## CRM

Реальные лиды и клиенты — в приватном репозитории `AntonLeon/partner-otdel-crm`. Клонируйте его рядом:

```bash
gh repo clone AntonLeon/partner-otdel-crm ../partner-otdel-crm
```

`pnpm report` подхватит CRM из `../partner-otdel-crm` (или из `CRM_DIR`). В публичный репозиторий контакты клиентов не коммитим.

## Автоматизации Capy

Промпты в `automations/`:

| Автоматизация | Расписание (Europe/Moscow) | Промпт |
|---|---|---|
| Ежедневная статья для селлеров | `0 10 * * *` | `automations/daily-content.md` |
| Недельный разбор CRM | `0 11 * * 1` | `automations/weekly-pipeline.md` |
| Подбор партнёров под клиента | по запросу / `0 12 * * 2` | `automations/partner-sourcing.md` |
| Месячная стратегия | `0 12 1 * *` | `automations/monthly-strategy.md` |

Для работы автоматизаций создайте проект Capy и подключите репозитории `partner-otdel` и `partner-otdel-crm`.

## Деплой и домен

Сейчас сайт настроен на GitHub Pages: `url: https://antonleon.github.io`, `basePath: /partner-otdel`.

После покупки домена `partner-otdel.ru` (свободен на 27.12.2026):

1. Добавьте домен в Settings → Pages → Custom domain.
2. Пропишите DNS-записи, которые покажет GitHub.
3. В `site.config.json`: `url: "https://partner-otdel.ru"`, `basePath: ""`.
4. Включите Enforce HTTPS.

## Правовые заметки

- На сайте есть политика конфиденциальности и раскрытие.
- Не обещайте гарантированный доход и не публикуйте выдуманные кейсы.
- Для договоров с клиентами нужен статус: самозанятость, ИП или ООО.
- Реклама и партнёрские материалы в Telegram требуют маркировки (ERID).
- Холодные массовые рассылки регулируются законом о рекламе — используйте тёплые каналы и адресные сообщения.
