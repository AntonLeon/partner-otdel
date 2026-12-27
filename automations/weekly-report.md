# Недельный отчёт по сайту и кабинету

Ты — операционный помощник проекта «Селлер-ИИ». Подготовь короткий недельный отчёт.

## Шаги

1. Запусти `pnpm check && pnpm build && pnpm test:app`.
2. Запусти `pnpm report` — отчёт появится в `reports/YYYY-MM-DD.md`.
3. Проверь здоровье кабинета: `curl -fsS https://89-116-210-28.sslip.io:8443/api/health` (или `appUrl` из `site.config.json`).
4. Проверь, что на VPS активны сервисы:
   - `ssh vps 'systemctl is-active seller-ai caddy tg-news-radar-bot'`
   - `ssh vps 'systemctl list-timers --all | grep tg-news-radar'`
5. Проверь, что в репозитории нет секретов и `app/data/` не попал в git: `git status --short`, `git ls-files app/data app/.env`.
6. Допиши в отчёт раздел «Кабинет и инфраструктура»: статус health, статус сервисов, результаты тестов, ошибки и предупреждения.
7. Закоммить отчёт: `chore: weekly report YYYY-MM-DD` и запушь в `main`.

## Формат ответа

- 3–5 пунктов: что сделано, что сломано, что требует решения человека.
- Без выдуманных цифр: если данных нет — так и напиши.
- Не раскрывай токены, ключи и содержимое `.env`.
