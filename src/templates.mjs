import {
  escapeHtml, formatDateRu, readingTime, withBase, absoluteUrl,
  resolveImageUrl, resolveImageSrc, categorySlug, tagSlug
} from './lib.mjs';

function jsonLdScript(data) {
  if (!data) return '';
  const payload = Array.isArray(data) ? data : [data];
  return payload.map((item) => '<script type="application/ld+json">' + JSON.stringify(item).replace(/</g, '\\u003c') + '</script>').join('\n  ');
}

function metricaSnippet(id) {
  if (!id) return '';
  return `<script type="text/javascript">
(function(m,e,t,r,i,k,a){m[i]=m[i]||function(){(m[i].a=m[i].a||[]).push(arguments)};
m[i].l=1*new Date();k=e.createElement(t),a=e.getElementsByTagName(t)[0],k.async=1,k.src=r,a.parentNode.insertBefore(k,a)})
(window, document, "script", "https://mc.yandex.ru/metrika/tag.js", "ym");
ym(${Number(id)}, "init", { clickmap:true, trackLinks:true, accurateTrackBounce:true, webvisor:true });
</script>
<noscript><div><img src="https://mc.yandex.ru/watch/${Number(id)}" style="position:absolute; left:-9999px;" alt=""></div></noscript>`;
}

function homeAnchor(config, hash) {
  return withBase(config, '/') + hash;
}

function contactHref(config) {
  if (config.contactTelegram) return config.contactTelegram;
  if (config.contactEmail) return 'mailto:' + config.contactEmail;
  return '#contact';
}

export function layout({
  config, title, description, canonical, image, type = 'website',
  jsonLd = null, body, noindex = false, bodyClass = ''
}) {
  const fullTitle = title.includes(config.name) ? title : title + ' — ' + config.name;
  const ogImage = image || absoluteUrl(config, '/og.png');
  const verification = [
    config.yandexVerification ? '<meta name="yandex-verification" content="' + escapeHtml(config.yandexVerification) + '">' : '',
    config.googleVerification ? '<meta name="google-site-verification" content="' + escapeHtml(config.googleVerification) + '">' : ''
  ].filter(Boolean).join('\n  ');

  return `<!doctype html>
<html lang="${escapeHtml(config.language || 'ru')}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(fullTitle)}</title>
  <meta name="description" content="${escapeHtml(description)}">
  ${noindex ? '<meta name="robots" content="noindex, follow">' : ''}
  <link rel="canonical" href="${escapeHtml(canonical)}">
  <meta property="og:type" content="${escapeHtml(type)}">
  <meta property="og:locale" content="ru_RU">
  <meta property="og:site_name" content="${escapeHtml(config.name)}">
  <meta property="og:title" content="${escapeHtml(fullTitle)}">
  <meta property="og:description" content="${escapeHtml(description)}">
  <meta property="og:url" content="${escapeHtml(canonical)}">
  <meta property="og:image" content="${escapeHtml(ogImage)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="${escapeHtml(fullTitle)}">
  <meta name="twitter:description" content="${escapeHtml(description)}">
  <meta name="twitter:image" content="${escapeHtml(ogImage)}">
  ${verification}
  <link rel="icon" href="${withBase(config, '/favicon.svg')}" type="image/svg+xml">
  <link rel="alternate" type="application/rss+xml" title="${escapeHtml(config.name)}" href="${withBase(config, '/rss.xml')}">
  <link rel="stylesheet" href="${withBase(config, '/styles.css')}">
  ${jsonLdScript(jsonLd)}
  ${metricaSnippet(config.metricaId)}
</head>
<body class="${escapeHtml(bodyClass)}">
  <a class="skip-link" href="#main">К содержанию</a>
  <header class="site-header">
    <div class="wrap header-inner">
      <a class="brand" href="${withBase(config, '/')}"><span class="brand-mark">П</span>${escapeHtml(config.name)}</a>
      <nav class="nav" aria-label="Основная навигация">
        <a href="${homeAnchor(config, '#services')}">Услуги</a>
        <a href="${homeAnchor(config, '#process')}">Как работаем</a>
        <a href="${homeAnchor(config, '#calculator')}">Калькулятор</a>
        <a href="${homeAnchor(config, '#pricing')}">Тарифы</a>
        <a href="${withBase(config, '/articles/')}">Статьи</a>
        <a class="nav-cta" href="${homeAnchor(config, '#contact')}">Бесплатный аудит</a>
      </nav>
    </div>
  </header>
  <main id="main">
    ${body}
  </main>
  <footer class="site-footer">
    <div class="wrap footer-inner">
      <div class="footer-brand">
        <strong>${escapeHtml(config.name)}</strong>
        <p>${escapeHtml(config.description)}</p>
      </div>
      <nav class="footer-nav" aria-label="Навигация в подвале">
        <a href="${homeAnchor(config, '#services')}">Услуги</a>
        <a href="${homeAnchor(config, '#pricing')}">Тарифы</a>
        <a href="${withBase(config, '/articles/')}">Статьи</a>
        <a href="${withBase(config, '/about/')}">О проекте</a>
        <a href="${withBase(config, '/privacy/')}">Конфиденциальность</a>
        <a href="${withBase(config, '/disclosure/')}">Раскрытие</a>
        <a href="${withBase(config, '/rss.xml')}">RSS</a>
      </nav>
    </div>
    <div class="wrap footer-note">
      <p>© ${new Date().getFullYear()} ${escapeHtml(config.name)}. ${escapeHtml(config.adsDisclosure)}</p>
    </div>
  </footer>
</body>
</html>`;
}

function articleCard(config, article, { large = false } = {}) {
  const href = withBase(config, '/articles/' + article.slug + '/');
  const img = resolveImageSrc(config, article.image);
  return `<article class="card${large ? ' card-large' : ''}">
    ${img ? `<a class="card-media" href="${href}" tabindex="-1" aria-hidden="true"><img src="${escapeHtml(img)}" alt="${escapeHtml(article.imageAlt)}" loading="lazy" decoding="async"></a>` : ''}
    <div class="card-body">
      <div class="card-meta">
        <a class="chip" href="${withBase(config, '/category/' + categorySlug(article.category) + '/')}">${escapeHtml(article.category)}</a>
        <time datetime="${escapeHtml(article.publishedAt)}">${formatDateRu(article.publishedAt)}</time>
      </div>
      <h3><a href="${href}">${escapeHtml(article.title)}</a></h3>
      <p>${escapeHtml(article.description)}</p>
      <span class="card-more">Читать →</span>
    </div>
  </article>`;
}

function auditCta(config) {
  return `<section class="cta">
    <div>
      <h2>Хотите запустить партнёрку?</h2>
      <p>Посчитаем комиссию по вашему товару, подберём 10–15 блогеров и каналов, дадим прогноз. Аудит бесплатный.</p>
    </div>
    <a class="btn" href="${homeAnchor(config, '#contact')}">Получить аудит</a>
  </section>`;
}

export function homePage({ config, articles, categories }) {
  const canonical = absoluteUrl(config, '/');
  const latest = articles.slice(0, 3);
  const faq = [
    {
      q: 'Вы работаете с Wildberries, Ozon и Яндекс Маркетом?',
      a: 'Да. Запускаем встроенные инструменты площадок (WB Инфлюенс, Ozon Кабинет блогера, Яндекс Маркет) и внешние каналы: блогеров, Telegram-каналы, обзорные сайты. Условия площадок меняются, поэтому перед запуском проверяем доступность и актуальные правила в кабинете.'
    },
    {
      q: 'Сколько стоит запуск партнёрской программы?',
      a: 'Аудит бесплатный. Пилот на 14 дней — 24 900 ₽ + 10% с продаж партнёров. Ведение — 39 900 ₽ в месяц + 10% с продаж. Бюджет на гонорары блогеров и выкупы оплачивается отдельно; можно работать в бартере.'
    },
    {
      q: 'Кто платит блогерам?',
      a: 'Вы оплачиваете гонорары или выкупы товара, мы — подбор, проверку, ТЗ, контроль выходов и отчётность. Встроенные инструменты маркетплейсов платят партнёрам комиссию с продаж, поэтому там отдельный бюджет на гонорары не нужен.'
    },
    {
      q: 'Что если продаж не будет?',
      a: 'Гарантировать продажи нельзя — это было бы нечестно. Пилот на 14 дней показывает реальные цифры: сколько партнёров вышло, сколько просмотров и заказов они дали. Если результата нет, не масштабируем и разбираем, что менять: оффер, комиссию, товар или каналы.'
    },
    {
      q: 'Как считается комиссия партнёров?',
      a: 'По продажам, подтверждённым площадкой, с учётом возвратов. В отчёте видно каждого партнёра, его публикации, переходы и продажи. Комиссия начисляется только за выкупленные заказы, которые не вернули в срок возврата.'
    }
  ];
  const jsonLd = [
    {
      '@context': 'https://schema.org',
      '@type': 'ProfessionalService',
      name: config.name,
      url: canonical,
      description: config.description,
      areaServed: 'RU',
      serviceType: 'Партнёрские программы для селлеров маркетплейсов',
      sameAs: [config.github].filter(Boolean)
    },
    {
      '@context': 'https://schema.org',
      '@type': 'WebSite',
      name: config.name,
      url: canonical,
      description: config.description,
      inLanguage: 'ru-RU'
    },
    {
      '@context': 'https://schema.org',
      '@type': 'FAQPage',
      mainEntity: faq.map((item) => ({
        '@type': 'Question',
        name: item.q,
        acceptedAnswer: { '@type': 'Answer', text: item.a }
      }))
    }
  ];

  const body = `
    <section class="hero">
      <div class="wrap hero-inner">
        <div class="hero-copy">
          <p class="eyebrow">Для селлеров Wildberries, Ozon и Яндекс Маркета</p>
          <h1>Партнёрский отдел для вашего товара</h1>
          <p class="lead">Запускаем и ведём партнёрскую программу: находим блогеров и каналы, которые приводят продажи, считаем комиссию и отчитываемся по каждому заказу.</p>
          <div class="hero-actions">
            <a class="btn" href="#contact">Получить бесплатный аудит</a>
            <a class="btn btn-ghost" href="#calculator">Рассчитать комиссию</a>
          </div>
          <ul class="hero-points">
            <li>WB Инфлюенс</li>
            <li>Ozon Кабинет блогера</li>
            <li>Яндекс Маркет</li>
            <li>Оплата за результат</li>
          </ul>
        </div>
        <div class="hero-card" aria-label="Пример расчёта комиссии">
          <div class="hero-card-head"><span class="pulse"></span> Пример расчёта</div>
          <div class="hero-metric"><span>Цена товара</span><strong>1 500 ₽</strong></div>
          <div class="hero-metric"><span>Прибыль до партнёрки</span><strong>450 ₽</strong></div>
          <div class="hero-metric hero-metric-main"><span>Макс. комиссия партнёра</span><strong>20%</strong></div>
          <div class="hero-metric"><span>Прибыль с продажи</span><strong>150 ₽</strong></div>
          <p class="hero-card-note">Расчёт по вашей марже — в <a href="#calculator">калькуляторе</a>.</p>
        </div>
      </div>
    </section>

    <section class="trust-bar">
      <div class="wrap trust-inner">
        <span>Работаем с инструментами площадок:</span>
        <strong>WB Инфлюенс</strong>
        <strong>Ozon Кабинет блогера</strong>
        <strong>Яндекс Маркет</strong>
        <strong>Внешние каналы</strong>
      </div>
    </section>

    <section class="section" id="problem">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Проблема</p>
          <h2>Партнёрка не работает сама</h2>
          <p>Инструменты на маркетплейсах уже есть, но без расчёта комиссии, подбора партнёров и контроля выходов они не дают продаж.</p>
        </div>
        <div class="grid grid-4">
          <div class="info-card"><h3>Блогеры не идут сами</h3><p>Оффер без креативов, ТЗ и понятной комиссии креаторы пропускают. Нужен поток кандидатов и переговоры.</p></div>
          <div class="info-card"><h3>Комиссия съедает маржу</h3><p>Ставка «на глаз» превращает продажи в убыток. Сначала считаем максимальную комиссию по юнит-экономике.</p></div>
          <div class="info-card"><h3>Нет времени на контроль</h3><p>Проверить блогера, согласовать ТЗ, проследить выход и ссылку — рутина, которая тонет в операционке.</p></div>
          <div class="info-card"><h3>Непонятно, что сработало</h3><p>Без отчёта по партнёрам и продажам бюджет уходит в никуда. Нужны цифры по каждому каналу.</p></div>
        </div>
      </div>
    </section>

    <section class="section section-alt" id="services">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Что делаем</p>
          <h2>Берём партнёрку на себя</h2>
          <p>От расчёта комиссии до отчёта по продажам. Вы занимаетесь товаром, мы — партнёрами.</p>
        </div>
        <div class="grid grid-3">
          <div class="service-card"><span class="service-num">01</span><h3>Аудит и юнит-экономика</h3><p>Считаем максимальную комиссию, которая не убивает маржу. Смотрим категорию, конкурентов и текущие продажи.</p></div>
          <div class="service-card"><span class="service-num">02</span><h3>Упаковка оффера</h3><p>Комиссия, промокод, креативы, ТЗ для блогеров и понятная страница для партнёров.</p></div>
          <div class="service-card"><span class="service-num">03</span><h3>Запуск на площадках</h3><p>WB Инфлюенс, Ozon Кабинет блогера, Яндекс Маркет: проверяем доступность, настраиваем офферы и условия.</p></div>
          <div class="service-card"><span class="service-num">04</span><h3>Подбор партнёров</h3><p>Блогеры, Telegram-каналы, VK/MAX-авторы, обзорные сайты. Проверяем аудиторию и признаки накрутки.</p></div>
          <div class="service-card"><span class="service-num">05</span><h3>Контроль и отчётность</h3><p>Выходы, ссылки, промокоды, продажи, возвраты и выплаты. Отчёт по каждому партнёру и каналу.</p></div>
          <div class="service-card"><span class="service-num">06</span><h3>Масштабирование</h3><p>Оставляем партнёров, которые дают продажи, отключаем слабых, тестируем новые форматы и каналы.</p></div>
        </div>
      </div>
    </section>

    <section class="section" id="process">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Как работаем</p>
          <h2>От заявки до первых продаж — 14 дней</h2>
        </div>
        <ol class="steps">
          <li><span class="step-num">1</span><div><h3>Заявка и аудит</h3><p>1–2 дня. Считаем комиссию по вашей марже, смотрим товар и конкурентов, подбираем 10–15 кандидатов.</p></div></li>
          <li><span class="step-num">2</span><div><h3>Пилот</h3><p>14 дней. Запускаем офферы, согласуем ТЗ, выводим первых партнёров и фиксируем продажи.</p></div></li>
          <li><span class="step-num">3</span><div><h3>Разбор результатов</h3><p>Смотрим, какие партнёры и форматы дали заказы, считаем стоимость продажи и решаем, что масштабировать.</p></div></li>
          <li><span class="step-num">4</span><div><h3>Ведение</h3><p>Постоянный поток партнёров, контроль выходов, отчёт и выплаты. Масштабируем то, что работает.</p></div></li>
        </ol>
      </div>
    </section>

    <section class="section section-alt" id="calculator">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Калькулятор</p>
          <h2>Посчитайте комиссию до запуска</h2>
          <p>Введите цену, себестоимость и расходы — покажем максимальную комиссию партнёра, при которой вы не уходите в минус.</p>
        </div>
        <div class="calculator">
          <div class="calc-inputs">
            <label>Цена товара, ₽<input id="calc-price" type="number" value="1500" min="1" inputmode="numeric"></label>
            <label>Себестоимость, ₽<input id="calc-cost" type="number" value="600" min="0" inputmode="numeric"></label>
            <label>Комиссия маркетплейса, %<input id="calc-mp" type="number" value="20" min="0" max="60" step="0.5" inputmode="decimal"></label>
            <label>Логистика и прочие расходы, ₽<input id="calc-log" type="number" value="150" min="0" inputmode="numeric"></label>
            <label>Желаемая минимальная прибыль, ₽<input id="calc-profit" type="number" value="150" min="0" inputmode="numeric"></label>
          </div>
          <div class="calc-results">
            <div class="calc-result"><span>Прибыль до партнёрской комиссии</span><strong id="calc-before">—</strong></div>
            <div class="calc-result calc-main"><span>Максимальная комиссия партнёра</span><strong id="calc-max">—</strong><small id="calc-max-note"></small></div>
            <div class="calc-result"><span>Прибыль при комиссии 10%</span><strong id="calc-ten">—</strong></div>
            <div class="calc-result"><span>Прибыль при комиссии 15%</span><strong id="calc-fifteen">—</strong></div>
            <p class="calc-warning" id="calc-warning" hidden></p>
          </div>
        </div>
        <p class="calc-disclaimer">Расчёт ориентировочный: не учитывает НДС, налоги, скидки, возвраты и индивидуальные условия площадки. Перед запуском сверьтесь с кабинетом продавца.</p>
      </div>
    </section>

    <section class="section" id="example">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Пример</p>
          <h2>Как это выглядит в цифрах</h2>
          <p>Условный товар за 1 500 ₽. Цифры приведены для примера и не являются гарантией результата.</p>
        </div>
        <div class="example-grid">
          <div class="example-card">
            <h3>Юнит-экономика одной продажи</h3>
            <table class="example-table">
              <tbody>
                <tr><td>Цена товара</td><td>1 500 ₽</td></tr>
                <tr><td>Себестоимость</td><td>−600 ₽</td></tr>
                <tr><td>Комиссия маркетплейса 20%</td><td>−300 ₽</td></tr>
                <tr><td>Логистика и прочие расходы</td><td>−150 ₽</td></tr>
                <tr class="row-strong"><td>Прибыль до партнёрки</td><td>450 ₽</td></tr>
                <tr><td>Комиссия партнёра 10%</td><td>−150 ₽</td></tr>
                <tr class="row-accent"><td>Прибыль с продажи</td><td>300 ₽</td></tr>
              </tbody>
            </table>
          </div>
          <div class="example-card">
            <h3>Если партнёры привели 100 продаж</h3>
            <table class="example-table">
              <tbody>
                <tr><td>Выручка</td><td>150 000 ₽</td></tr>
                <tr><td>Комиссия партнёрам (10%)</td><td>15 000 ₽</td></tr>
                <tr class="row-accent"><td>Прибыль до расходов на рекламу</td><td>30 000 ₽</td></tr>
              </tbody>
            </table>
            <p class="example-note">Комиссия партнёра — переменный расход: вы платите только за подтверждённые продажи. Бюджет на платные интеграции и выкупы считается отдельно.</p>
          </div>
        </div>
      </div>
    </section>

    <section class="section section-alt" id="pricing">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Тарифы</p>
          <h2>Прозрачная оплата</h2>
          <p>Аудит — бесплатно. Дальше выбираете формат: пилот или постоянное ведение.</p>
        </div>
        <div class="pricing-grid">
          <div class="price-card">
            <h3>Аудит</h3>
            <div class="price"><strong>0 ₽</strong></div>
            <p class="price-note">Чтобы понять потенциал партнёрки</p>
            <ul>
              <li>Расчёт максимальной комиссии</li>
              <li>Разбор товара и конкурентов</li>
              <li>10–15 кандидатов в партнёры</li>
              <li>Прогноз по продажам</li>
            </ul>
            <a class="btn btn-ghost" href="#contact">Получить аудит</a>
          </div>
          <div class="price-card price-card-featured">
            <span class="price-badge">Старт</span>
            <h3>Пилот</h3>
            <div class="price"><strong>24 900 ₽</strong><span>+ 10% с продаж</span></div>
            <p class="price-note">14 дней, чтобы проверить формат</p>
            <ul>
              <li>Запуск офферов на площадках</li>
              <li>10–15 партнёров под ключ</li>
              <li>Креативы и ТЗ для блогеров</li>
              <li>Отчёт по выходам и продажам</li>
            </ul>
            <a class="btn" href="#contact">Запустить пилот</a>
          </div>
          <div class="price-card">
            <h3>Ведение</h3>
            <div class="price"><strong>39 900 ₽</strong><span>/ мес + 10% с продаж</span></div>
            <p class="price-note">Постоянный партнёрский поток</p>
            <ul>
              <li>Новые партнёры каждый месяц</li>
              <li>Контроль выходов и ссылок</li>
              <li>Отчёт и выплаты</li>
              <li>Масштабирование лучших каналов</li>
            </ul>
            <a class="btn btn-ghost" href="#contact">Обсудить ведение</a>
          </div>
        </div>
        <p class="pricing-note">Бюджет на гонорары блогеров и выкупы оплачивается отдельно. Можно работать в бартере. Если хотите модель «только процент с продаж» — обсудим индивидуально.</p>
      </div>
    </section>

    <section class="section" id="faq">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Вопросы</p>
          <h2>Частые вопросы</h2>
        </div>
        <div class="faq faq-grid">
          ${faq.map((item) => `<details><summary>${escapeHtml(item.q)}</summary><p>${escapeHtml(item.a)}</p></details>`).join('')}
        </div>
      </div>
    </section>

    ${latest.length ? `
    <section class="section section-alt" id="articles">
      <div class="wrap">
        <div class="section-head section-head-row">
          <div><p class="eyebrow">Полезное</p><h2>Статьи для селлеров</h2></div>
          <a class="link-more" href="${withBase(config, '/articles/')}">Все статьи →</a>
        </div>
        <div class="grid grid-3">${latest.map((a) => articleCard(config, a)).join('')}</div>
      </div>
    </section>` : ''}

    <section class="section contact-section" id="contact">
      <div class="wrap contact-grid">
        <div class="contact-copy">
          <p class="eyebrow">Бесплатный аудит</p>
          <h2>Покажем, сколько можно платить партнёрам</h2>
          <p>Оставьте заявку — посчитаем комиссию по вашему товару, подберём 10–15 блогеров и каналов, дадим прогноз. Без обязательств.</p>
          <ul class="contact-list">
            <li>Ответ в течение рабочего дня</li>
            <li>Расчёт по вашей марже</li>
            <li>Без спама и навязчивых звонков</li>
          </ul>
          <p class="contact-alt">Удобнее написать напрямую? <a href="${escapeHtml(contactHref(config))}"${/^https?:/.test(contactHref(config)) ? ' target="_blank" rel="noopener"' : ''}>Написать нам</a></p>
        </div>
        <form class="lead-form" id="lead-form" data-webhook="${escapeHtml(config.leadWebhook || '')}" data-email="${escapeHtml(config.contactEmail || '')}" data-telegram="${escapeHtml(config.contactTelegram || '')}">
          <label>Имя<input name="name" required placeholder="Как к вам обращаться" autocomplete="name"></label>
          <label>Telegram или телефон<input name="contact" required placeholder="@username или +7..." autocomplete="tel"></label>
          <label>Ссылка на товар или магазин<input name="link" placeholder="https://www.wildberries.ru/..." inputmode="url"></label>
          <label>Оборот в месяц
            <select name="turnover">
              <option>до 300 тыс. ₽</option>
              <option>300 тыс. – 1 млн ₽</option>
              <option>1–5 млн ₽</option>
              <option>больше 5 млн ₽</option>
            </select>
          </label>
          <label>Что продаёте<textarea name="comment" rows="3" placeholder="Категория, товар, маркетплейс"></textarea></label>
          <button class="btn" type="submit">Получить бесплатный аудит</button>
          <p class="form-note" id="form-note">Нажимая кнопку, вы соглашаетесь на обработку данных для ответа на заявку.</p>
        </form>
      </div>
    </section>

    <script>
    (function () {
      var $ = function (id) { return document.getElementById(id); };
      var fmt = function (n) { return new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 }).format(Math.round(n)) + ' ₽'; };
      function calc() {
        var price = +$('calc-price').value || 0;
        var cost = +$('calc-cost').value || 0;
        var mp = +$('calc-mp').value || 0;
        var log = +$('calc-log').value || 0;
        var desired = +$('calc-profit').value || 0;
        var before = price - cost - price * mp / 100 - log;
        var maxCommission = before - desired;
        var maxPercent = price > 0 ? maxCommission / price * 100 : 0;
        $('calc-before').textContent = fmt(before);
        if (maxCommission <= 0) {
          $('calc-max').textContent = '0%';
          $('calc-max-note').textContent = 'При текущих вводных партнёрская комиссия не оставляет прибыли.';
        } else {
          $('calc-max').textContent = Math.max(0, maxPercent).toFixed(1).replace('.', ',') + '%';
          $('calc-max-note').textContent = '≈ ' + fmt(maxCommission) + ' с продажи';
        }
        $('calc-ten').textContent = fmt(before - price * 0.10);
        $('calc-fifteen').textContent = fmt(before - price * 0.15);
        var warn = $('calc-warning');
        if (maxPercent < 6) {
          warn.hidden = false;
          warn.textContent = 'Для WB Инфлюенс минимальная ставка — 6%. При такой марже товар не проходит: поднимите цену, снизьте себестоимость или выберите другой формат продвижения.';
        } else {
          warn.hidden = true;
        }
      }
      ['calc-price', 'calc-cost', 'calc-mp', 'calc-log', 'calc-profit'].forEach(function (id) {
        $(id).addEventListener('input', calc);
      });
      calc();

      var form = $('lead-form');
      if (!form) return;
      var note = $('form-note');
      form.addEventListener('submit', async function (event) {
        event.preventDefault();
        var data = Object.fromEntries(new FormData(form).entries());
        var text = 'Заявка на аудит\\nИмя: ' + data.name + '\\nКонтакт: ' + data.contact + '\\nСсылка: ' + (data.link || '—') + '\\nОборот: ' + data.turnover + '\\nКомментарий: ' + (data.comment || '—');
        var webhook = form.dataset.webhook;
        if (webhook) {
          try {
            var response = await fetch(webhook, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
            if (!response.ok) throw new Error('HTTP ' + response.status);
            note.textContent = 'Заявка отправлена. Свяжемся с вами в течение рабочего дня.';
            form.reset();
            return;
          } catch (error) {
            note.textContent = 'Не удалось отправить автоматически. Скопируйте заявку и отправьте нам в Telegram или на почту.';
          }
        }
        try { await navigator.clipboard.writeText(text); } catch (error) {}
        note.textContent = 'Заявка скопирована. Откройте Telegram или почту и отправьте её нам — ответим в течение рабочего дня.';
        var telegram = form.dataset.telegram;
        var email = form.dataset.email;
        if (telegram) window.open(telegram, '_blank', 'noopener');
        else if (email) window.location.href = 'mailto:' + email + '?subject=' + encodeURIComponent('Заявка на аудит') + '&body=' + encodeURIComponent(text);
      });
    })();
    </script>
  `;

  return layout({
    config,
    title: config.name + ' — ' + config.tagline,
    description: config.description,
    canonical,
    image: absoluteUrl(config, '/og.png'),
    type: 'website',
    jsonLd,
    body
  });
}

export function articlesIndexPage({ config, articles }) {
  const canonical = absoluteUrl(config, '/articles/');
  const body = `
    <div class="wrap page-wrap">
      <nav class="breadcrumbs" aria-label="Хлебные крошки"><a href="${withBase(config, '/')}">Главная</a><span>/</span><span>Статьи</span></nav>
      <header class="page-head">
        <h1>Статьи для селлеров</h1>
        <p>Разборы партнёрских программ WB, Ozon и Яндекс Маркета: комиссии, блогеры, юнит-экономика и запуск без убытков.</p>
      </header>
      <div class="grid grid-3">${articles.map((a) => articleCard(config, a)).join('')}</div>
    </div>
  `;
  return layout({
    config,
    title: 'Статьи для селлеров',
    description: 'Разборы партнёрских программ WB, Ozon и Яндекс Маркета: комиссии, блогеры, юнит-экономика и запуск без убытков.',
    canonical,
    image: absoluteUrl(config, '/og.png'),
    type: 'website',
    jsonLd: {
      '@context': 'https://schema.org',
      '@type': 'CollectionPage',
      name: 'Статьи для селлеров — ' + config.name,
      url: canonical,
      inLanguage: 'ru-RU'
    },
    body
  });
}

export function listingPage({ config, title, description, path, articles, intro = '', noindex = false }) {
  const canonical = absoluteUrl(config, path);
  const body = `
    <div class="wrap page-wrap">
      <nav class="breadcrumbs" aria-label="Хлебные крошки"><a href="${withBase(config, '/')}">Главная</a><span>/</span><span>${escapeHtml(title)}</span></nav>
      <header class="page-head">
        <h1>${escapeHtml(title)}</h1>
        ${intro ? `<p>${escapeHtml(intro)}</p>` : ''}
      </header>
      <div class="grid grid-3">${articles.map((a) => articleCard(config, a)).join('')}</div>
    </div>
  `;
  return layout({
    config,
    title,
    description,
    canonical,
    image: absoluteUrl(config, '/og.png'),
    type: 'website',
    noindex,
    jsonLd: {
      '@context': 'https://schema.org',
      '@type': 'CollectionPage',
      name: title + ' — ' + config.name,
      description,
      url: canonical,
      inLanguage: 'ru-RU'
    },
    body
  });
}

export function articlePage({ config, article, html, toc, related }) {
  const canonical = absoluteUrl(config, '/articles/' + article.slug + '/');
  const image = resolveImageUrl(config, article.image);
  const categoryHref = withBase(config, '/category/' + categorySlug(article.category) + '/');
  const hasAffiliate = article.affiliate || html.includes('data-aff=');
  const jsonLd = [
    {
      '@context': 'https://schema.org',
      '@type': 'Article',
      headline: article.title,
      description: article.description,
      image: [image],
      datePublished: article.publishedAt,
      dateModified: article.updatedAt || article.publishedAt,
      inLanguage: 'ru-RU',
      author: { '@type': 'Organization', name: article.author || config.author },
      publisher: { '@type': 'Organization', name: config.name, url: absoluteUrl(config, '/') },
      mainEntityOfPage: { '@type': 'WebPage', '@id': canonical },
      keywords: article.keywords.join(', ')
    },
    {
      '@context': 'https://schema.org',
      '@type': 'BreadcrumbList',
      itemListElement: [
        { '@type': 'ListItem', position: 1, name: 'Главная', item: absoluteUrl(config, '/') },
        { '@type': 'ListItem', position: 2, name: article.category, item: absoluteUrl(config, '/category/' + categorySlug(article.category) + '/') },
        { '@type': 'ListItem', position: 3, name: article.title, item: canonical }
      ]
    }
  ];
  if (article.faq.length) {
    jsonLd.push({
      '@context': 'https://schema.org',
      '@type': 'FAQPage',
      mainEntity: article.faq.map((item) => ({
        '@type': 'Question',
        name: item.q,
        acceptedAnswer: { '@type': 'Answer', text: item.a }
      }))
    });
  }

  const tocHtml = toc.length ? `
    <aside class="article-aside">
      <nav class="toc" aria-label="Содержание">
        <strong>Содержание</strong>
        <ul>${toc.map((item) => `<li class="toc-${item.level}"><a href="#${item.id}">${escapeHtml(item.text)}</a></li>`).join('')}</ul>
      </nav>
    </aside>` : '';

  const faqHtml = article.faq.length ? `
    <section class="faq">
      <h2>Частые вопросы</h2>
      ${article.faq.map((item) => `<details><summary>${escapeHtml(item.q)}</summary><p>${escapeHtml(item.a)}</p></details>`).join('')}
    </section>` : '';

  const relatedHtml = related.length ? `
    <section class="section related">
      <div class="section-head"><h2>Читайте также</h2></div>
      <div class="grid grid-3">${related.map((a) => articleCard(config, a)).join('')}</div>
    </section>` : '';

  const body = `
    <div class="wrap page-wrap">
      <nav class="breadcrumbs" aria-label="Хлебные крошки">
        <a href="${withBase(config, '/')}">Главная</a><span>/</span>
        <a href="${categoryHref}">${escapeHtml(article.category)}</a><span>/</span>
        <span>${escapeHtml(article.title)}</span>
      </nav>
      <article class="article">
        <header class="article-head">
          <a class="chip" href="${categoryHref}">${escapeHtml(article.category)}</a>
          <h1>${escapeHtml(article.title)}</h1>
          <p class="article-lead">${escapeHtml(article.description)}</p>
          <div class="article-meta">
            <span>${escapeHtml(article.author)}</span>
            <time datetime="${escapeHtml(article.publishedAt)}">${formatDateRu(article.publishedAt)}</time>
            <span>${readingTime(article.content)} мин чтения</span>
            ${article.updatedAt && article.updatedAt !== article.publishedAt ? `<span>Обновлено ${formatDateRu(article.updatedAt)}</span>` : ''}
          </div>
        </header>
        ${article.image ? `<figure class="article-cover"><img src="${escapeHtml(resolveImageSrc(config, article.image))}" alt="${escapeHtml(article.imageAlt)}" width="1200" height="630"></figure>` : ''}
        ${hasAffiliate ? `<div class="disclosure"><strong>Партнёрское раскрытие.</strong> ${escapeHtml(config.affiliateDisclosure)}</div>` : ''}
        <div class="article-layout">
          <div class="article-content">${html}${faqHtml}</div>
          ${tocHtml}
        </div>
        ${article.tags.length ? `<footer class="article-tags">${article.tags.map((tag) => `<a class="chip" href="${withBase(config, '/tag/' + tagSlug(tag) + '/')}">#${escapeHtml(tag)}</a>`).join('')}</footer>` : ''}
      </article>
      ${relatedHtml}
      ${auditCta(config)}
    </div>
  `;

  return layout({
    config,
    title: article.title,
    description: article.description,
    canonical,
    image,
    type: 'article',
    jsonLd,
    body,
    bodyClass: 'page-article'
  });
}

export function staticPage({ config, page, html }) {
  const canonical = absoluteUrl(config, '/' + page.slug + '/');
  const body = `
    <div class="wrap page-wrap">
      <nav class="breadcrumbs" aria-label="Хлебные крошки"><a href="${withBase(config, '/')}">Главная</a><span>/</span><span>${escapeHtml(page.title)}</span></nav>
      <article class="article article-static">
        <header class="article-head"><h1>${escapeHtml(page.title)}</h1>${page.description ? `<p class="article-lead">${escapeHtml(page.description)}</p>` : ''}</header>
        <div class="article-content">${html}</div>
      </article>
    </div>
  `;
  return layout({
    config,
    title: page.title,
    description: page.description || config.description,
    canonical,
    image: absoluteUrl(config, '/og.png'),
    type: 'website',
    jsonLd: {
      '@context': 'https://schema.org',
      '@type': 'WebPage',
      name: page.title,
      url: canonical,
      inLanguage: 'ru-RU'
    },
    body
  });
}

export function notFoundPage({ config }) {
  const body = `
    <section class="hero hero-404">
      <div class="wrap">
        <p class="eyebrow">404</p>
        <h1>Страница не найдена</h1>
        <p class="lead">Возможно, ссылка устарела или в адресе опечатка.</p>
        <div class="hero-actions"><a class="btn" href="${withBase(config, '/')}">На главную</a></div>
      </div>
    </section>
  `;
  return layout({
    config,
    title: 'Страница не найдена',
    description: 'Страница не найдена.',
    canonical: absoluteUrl(config, '/404.html'),
    image: absoluteUrl(config, '/og.png'),
    noindex: true,
    body
  });
}
