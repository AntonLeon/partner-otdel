import fs from 'node:fs';
import path from 'node:path';
import { ROOT, loadConfig, loadArticles, loadTopics, loadAffiliateLinks, readJson, formatDateRu } from './lib.mjs';
import { runChecks } from './check.mjs';

const config = loadConfig();
const allArticles = loadArticles({ includeDrafts: true });
const published = allArticles.filter((a) => a.status === 'published');
const topics = loadTopics();
const affiliate = loadAffiliateLinks();
const posted = readJson('data/telegram-posted.json', {});
const checks = runChecks();
const today = new Date().toISOString().slice(0, 10);
const daysAgo = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);

const recent7 = published.filter((a) => a.publishedAt >= daysAgo(7));
const recent30 = published.filter((a) => a.publishedAt >= daysAgo(30));
const stale = published.filter((a) => (a.updatedAt || a.publishedAt) < daysAgo(60));
const queued = (topics.topics || []).filter((t) => t.status === 'queued').sort((a, b) => (a.priority || 99) - (b.priority || 99));
const postedEntries = Object.entries(posted);
const lastPosted = postedEntries.map(([, v]) => v.date).filter(Boolean).sort().pop() || '—';

let metrica = 'Метрика не подключена (нужны metricaId в site.config.json и YANDEX_METRICA_TOKEN в окружении).';
if (process.env.YANDEX_METRICA_TOKEN && config.metricaId) {
  try {
    const url = new URL('https://api-metrika.yandex.net/stat/v1/data');
    url.searchParams.set('id', config.metricaId);
    url.searchParams.set('metrics', 'ym:s:visits,ym:s:pageviews');
    url.searchParams.set('dimensions', 'ym:s:startURLPath');
    url.searchParams.set('date1', daysAgo(7));
    url.searchParams.set('date2', today);
    url.searchParams.set('limit', '15');
    url.searchParams.set('sort', '-ym:s:visits');
    const response = await fetch(url, { headers: { Authorization: 'OAuth ' + process.env.YANDEX_METRICA_TOKEN } });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const data = await response.json();
    const rows = data.data || [];
    metrica = rows.length
      ? '| Страница | Визиты | Просмотры |\n|---|---:|---:|\n' + rows.map((row) => '| ' + row.dimensions[0].name + ' | ' + row.metrics[0] + ' | ' + row.metrics[1] + ' |').join('\n')
      : 'Нет данных за 7 дней.';
  } catch (error) {
    metrica = 'Не удалось получить данные Метрики: ' + error.message;
  }
}

const lines = [];
lines.push('# Отчёт по сайту — ' + formatDateRu(today));
lines.push('');
lines.push('Сайт: ' + config.name + ' (' + config.url + ')');
lines.push('');
lines.push('## Контент');
lines.push('');
lines.push('- Опубликовано статей: ' + published.length);
lines.push('- Черновиков: ' + (allArticles.length - published.length));
lines.push('- За 7 дней: ' + recent7.length);
lines.push('- За 30 дней: ' + recent30.length);
lines.push('- Не обновлялись больше 60 дней: ' + stale.length);
lines.push('');
if (stale.length) {
  lines.push('### Кандидаты на обновление');
  lines.push('');
  for (const article of stale.slice(0, 10)) lines.push('- [' + article.title + '](/articles/' + article.slug + '/) — обновлено ' + formatDateRu(article.updatedAt || article.publishedAt));
  lines.push('');
}
lines.push('## Темы');
lines.push('');
lines.push('- Всего в плане: ' + (topics.topics || []).length);
lines.push('- В очереди: ' + queued.length);
lines.push('- Опубликовано: ' + (topics.topics || []).filter((t) => t.status === 'published').length);
lines.push('');
if (queued.length) {
  lines.push('### Следующие темы');
  lines.push('');
  for (const topic of queued.slice(0, 8)) lines.push('- ' + (topic.priority || '—') + '. ' + topic.title + ' — запрос: «' + (topic.query || '—') + '»');
  lines.push('');
}
lines.push('## Партнёрские ссылки');
lines.push('');
lines.push('- Всего ссылок: ' + Object.keys(affiliate).length);
lines.push('- Заглушек (нужно заменить на реальные): ' + Object.values(affiliate).filter((l) => l.status === 'placeholder').length);
lines.push('');
lines.push('## Telegram');
lines.push('');
lines.push('- Опубликовано постов из статей: ' + postedEntries.length);
lines.push('- Последняя публикация: ' + lastPosted);
lines.push('');
lines.push('## Кабинет');
lines.push('');
lines.push('- URL кабинета: ' + (config.appUrl || 'не задан'));
lines.push('- Проверка здоровья: ' + (config.appUrl ? config.appUrl.replace(/\/$/, '') + '/api/health' : '—'));
lines.push('- Локальный запуск: `pnpm app`, тесты: `pnpm test:app`');
lines.push('');
lines.push('## Метрика (7 дней)');
lines.push('');
lines.push(metrica);
lines.push('');
lines.push('## Проверка');
lines.push('');
lines.push('- Ошибок: ' + checks.errors.length);
lines.push('- Предупреждений: ' + checks.warnings.length);
if (checks.errors.length) {
  lines.push('');
  for (const error of checks.errors) lines.push('- ✗ ' + error);
}
if (checks.warnings.length) {
  lines.push('');
  for (const warning of checks.warnings.slice(0, 20)) lines.push('- ⚠ ' + warning);
}
lines.push('');

const reportDir = path.join(ROOT, 'reports');
fs.mkdirSync(reportDir, { recursive: true });
const reportPath = path.join(reportDir, today + '.md');
fs.writeFileSync(reportPath, lines.join('\n'));
console.log('Report written: ' + reportPath);
console.log('Published: ' + published.length + ', last 7 days: ' + recent7.length + ', stale: ' + stale.length + ', queued topics: ' + queued.length + ', errors: ' + checks.errors.length + ', warnings: ' + checks.warnings.length);
