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
      <a class="brand" href="${withBase(config, '/')}"><span class="brand-mark">${escapeHtml(config.name.slice(0, 1))}</span>${escapeHtml(config.name)}</a>
      <nav class="nav" aria-label="Основная навигация">
        <a href="${homeAnchor(config, '#features')}">Возможности</a>
        <a href="${homeAnchor(config, '#how')}">Как работает</a>
        <a href="${homeAnchor(config, '#pricing')}">Тарифы</a>
        <a href="${withBase(config, '/articles/')}">Статьи</a>
        <a class="nav-cta" href="${escapeHtml(config.appUrl || '#')}">Открыть кабинет</a>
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
        <a href="${homeAnchor(config, '#features')}">Возможности</a>
        <a href="${homeAnchor(config, '#how')}">Как работает</a>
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

function appCta(config) {
  const href = config.appUrl || '#';
  return `<section class="cta">
    <div>
      <h2>Готовы попробовать?</h2>
      <p>Зарегистрируйтесь в кабинете и сгенерируйте первую карточку или ответ на отзыв бесплатно.</p>
    </div>
    <a class="btn" href="${escapeHtml(href)}">Открыть кабинет</a>
  </section>`;
}

export function homePage({ config, articles, categories }) {
  const canonical = absoluteUrl(config, '/');
  const latest = articles.slice(0, 3);
  const appUrl = config.appUrl || '#';
  const faq = [
    {
      q: 'Что именно генерирует ИИ?',
      a: 'Карточку товара — заголовок, описание, ключевые слова, преимущества, идеи инфографики и чек-лист — и ответы на отзывы с учётом оценки, тона и цели. Текст можно отредактировать перед публикацией.'
    },
    {
      q: 'Нужны ли API-ключи маркетплейсов?',
      a: 'Для демо-режима не нужны: в кабинете доступны три тестовых товара, а публикация имитируется. Для реальной публикации в Wildberries понадобится токен категории «Контент» из кабинета продавца. Ozon и Яндекс Маркет — в планах.'
    },
    {
      q: 'Что меняется в карточке при публикации?',
      a: 'В MVP публикуются только заголовок и описание. Характеристики, габариты, размеры и документы сохраняются из текущей карточки и отправляются в WB без изменений. Фото, видео и ярлыки через этот метод не обновляются.'
    },
    {
      q: 'Почему изменения не видны сразу?',
      a: 'Wildberries синхронизирует карточку до 30 минут. После публикации нажмите «Проверить, применилось ли» — сервис запросит карточку из WB и сравнит заголовок и описание с отправленными.'
    },
    {
      q: 'Это безопасно?',
      a: 'Пароли хранятся в виде хеша, API-ключи — в зашифрованном виде. Мы не запрашиваем паспортные данные и не передаём ключи третьим лицам, кроме запросов к API маркетплейса.'
    },
    {
      q: 'Сколько стоит?',
      a: 'На время MVP доступен пробный период: 10 товаров, 20 генераций и 5 публикаций. Дальше — «Старт» 1 900 ₽/мес или «Про» 2 900 ₽/мес. Оплата на этапе MVP тестовая: реальные деньги не списываются.'
    }
  ];
  const jsonLd = [
    {
      '@context': 'https://schema.org',
      '@type': 'SoftwareApplication',
      name: config.name,
      url: canonical,
      description: config.description,
      applicationCategory: 'BusinessApplication',
      operatingSystem: 'Web',
      inLanguage: 'ru-RU',
      offers: { '@type': 'Offer', price: '0', priceCurrency: 'RUB', description: 'Пробный доступ на 14 дней' },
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
          <h1>Карточки товаров и ответы на отзывы — за минуты</h1>
          <p class="lead">Селлер-ИИ — личный кабинет, где нейросеть пишет продающие карточки и вежливые ответы на отзывы. Подключите Wildberries по API или попробуйте демо-режим без ключа.</p>
          <div class="hero-actions">
            <a class="btn" href="${escapeHtml(appUrl)}">Открыть кабинет</a>
            <a class="btn btn-ghost" href="#features">Посмотреть возможности</a>
          </div>
          <ul class="hero-points">
            <li>Карточка за 1 минуту</li>
            <li>Ответы на отзывы</li>
            <li>SEO-ключи</li>
            <li>Публикация в WB по API</li>
          </ul>
        </div>
        <div class="hero-card" aria-label="Пример генерации">
          <div class="hero-card-head"><span class="pulse"></span> Пример генерации</div>
          <div class="hero-metric"><span>Товар</span><strong>Термокружка 500 мл</strong></div>
          <div class="hero-metric"><span>Заголовок</span><strong>Термокружка 500 мл с крышкой</strong></div>
          <div class="hero-metric hero-metric-main"><span>Ключевые слова</span><strong>12 фраз</strong></div>
          <div class="hero-metric"><span>Ответ на отзыв</span><strong>готов за 20 сек</strong></div>
          <p class="hero-card-note">Пример результата. <a href="#how">Как это работает →</a></p>
        </div>
      </div>
    </section>

    <section class="trust-bar">
      <div class="wrap trust-inner">
        <span>Работает с площадками:</span>
        <strong>Wildberries</strong>
        <strong>Ozon</strong>
        <strong>Яндекс Маркет</strong>
        <strong>Демо-режим без API-ключа</strong>
        <strong>Данные под защитой</strong>
      </div>
    </section>

    <section class="section" id="problem">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Проблема</p>
          <h2>Рутина съедает время на товар</h2>
          <p>Карточка, ключи, отзывы и инфографика — это часы работы на каждый товар. ИИ берёт черновик на себя, а вы проверяете и принимаете решение.</p>
        </div>
        <div class="grid grid-4">
          <div class="info-card"><h3>Карточка пишется часами</h3><p>Заголовок, описание, ключи, преимущества и идеи инфографики — несколько часов копирайтинга на один товар.</p></div>
          <div class="info-card"><h3>Отзывы копятся</h3><p>Покупатели ждут ответа, а негатив без ответа портит впечатление о карточке и магазине.</p></div>
          <div class="info-card"><h3>SEO-ключи теряются</h3><p>Нужные запросы не вписаны в заголовок и описание, поэтому карточка хуже находит покупателей.</p></div>
          <div class="info-card"><h3>Нет единого тона</h3><p>Каждый текст звучит по-разному, а бренду важно говорить с покупателем одним голосом.</p></div>
        </div>
      </div>
    </section>

    <section class="section section-alt" id="features">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Возможности</p>
          <h2>Что делает Селлер-ИИ</h2>
          <p>Один кабинет для карточек и отзывов. Без найма копирайтера и ручной рутины.</p>
        </div>
        <div class="grid grid-3">
          <div class="service-card"><span class="service-num">01</span><h3>Карточка товара</h3><p>Заголовок до 60 символов, описание 1000–2000 символов, преимущества и структура инфографики под требования WB.</p></div>
          <div class="service-card"><span class="service-num">02</span><h3>SEO-ключи</h3><p>10–15 живых поисковых фраз, которые вписываются в текст без спама и повторов.</p></div>
          <div class="service-card"><span class="service-num">03</span><h3>Ответы на отзывы</h3><p>Вежливый ответ с учётом оценки, тона и цели: поблагодарить, вернуть клиента или уточнить детали.</p></div>
          <div class="service-card"><span class="service-num">04</span><h3>Тон бренда</h3><p>Продающий, экспертный, дружелюбный или премиальный — выбираете под свой бренд.</p></div>
          <div class="service-card"><span class="service-num">05</span><h3>История и экспорт</h3><p>Все версии сохраняются. Копируйте текст или скачивайте .txt.</p></div>
          <div class="service-card"><span class="service-num">06</span><h3>Публикация в WB по API</h3><p>Подключите токен категории «Контент», синхронизируйте товары и отправляйте изменения в WB. В демо-режиме публикация имитируется.</p></div>
        </div>
      </div>
    </section>

    <section class="section" id="how">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Как это работает</p>
          <h2>От подключения до публикации — три шага</h2>
        </div>
        <ol class="steps">
          <li><span class="step-num">1</span><div><h3>Подключите Wildberries</h3><p>Вставьте токен категории «Контент» или включите демо-режим с тремя тестовыми товарами.</p></div></li>
          <li><span class="step-num">2</span><div><h3>Сгенерируйте карточку</h3><p>ИИ перепишет заголовок и описание под требования WB, добавит ключи, преимущества и идеи инфографики.</p></div></li>
          <li><span class="step-num">3</span><div><h3>Проверьте и опубликуйте</h3><p>Сравните «было / стало», поправьте текст и отправьте в WB. Остальные поля карточки сохраняются.</p></div></li>
        </ol>
      </div>
    </section>

    <section class="section section-alt" id="example">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Пример</p>
          <h2>Как выглядит результат</h2>
          <p>Примеры показывают формат. Текст генерируется под ваш товар и характеристики.</p>
        </div>
        <div class="example-grid">
          <div class="example-card">
            <h3>Карточка товара</h3>
            <p class="example-title">Термокружка 500 мл с герметичной крышкой</p>
            <p class="example-text">Термокружка объёмом 500 мл подходит для офиса, прогулок и поездок. Двойные стенки помогают дольше сохранять температуру напитка, а герметичная крышка снижает риск протечек.</p>
            <div class="example-chips">
              <span class="example-chip">термокружка 500 мл</span>
              <span class="example-chip">термокружка с крышкой</span>
              <span class="example-chip">термокружка для офиса</span>
            </div>
            <ul class="example-list">
              <li>Двойные стенки дольше сохраняют температуру</li>
              <li>Герметичная крышка снижает риск протечек</li>
              <li>Корпус из нержавеющей стали</li>
            </ul>
          </div>
          <div class="example-card">
            <h3>Ответ на отзыв</h3>
            <div class="example-review">
              <strong>Отзыв покупателя</strong>
              Кружка хорошая, но крышка немного протекает.
            </div>
            <div class="example-reply">
              Здравствуйте! Спасибо за подробный отзыв. Нам жаль, что крышка не оправдала ожиданий. Пожалуйста, напишите нам в чат на площадке: уточним детали заказа и поможем с заменой или возвратом по правилам маркетплейса.
            </div>
            <p class="example-note">ИИ учитывает оценку, тон и цель ответа. Текст можно отредактировать перед публикацией.</p>
          </div>
        </div>
      </div>
    </section>

    <section class="section" id="pricing">
      <div class="wrap">
        <div class="section-head">
          <p class="eyebrow">Тарифы</p>
          <h2>Сколько стоит</h2>
          <p>Начните с бесплатного пробного периода. Оплата на этапе MVP тестовая.</p>
        </div>
        <div class="pricing-grid">
          <div class="price-card">
            <h3>Пробный</h3>
            <div class="price"><strong>0 ₽</strong><span>14 дней</span></div>
            <p class="price-note">Чтобы попробовать без риска</p>
            <ul>
              <li>До 10 товаров</li>
              <li>20 генераций карточек</li>
              <li>5 публикаций в WB</li>
              <li>Демо-режим без API-ключа</li>
            </ul>
            <a class="btn btn-ghost" href="${escapeHtml(appUrl)}">Начать бесплатно</a>
          </div>
          <div class="price-card price-card-featured">
            <span class="price-badge">Популярный</span>
            <h3>Старт</h3>
            <div class="price"><strong>1 900 ₽</strong><span>/ мес</span></div>
            <p class="price-note">Для небольшого магазина</p>
            <ul>
              <li>До 50 товаров</li>
              <li>200 генераций в месяц</li>
              <li>100 публикаций в WB</li>
              <li>История версий и отчёты</li>
            </ul>
            <a class="btn" href="${escapeHtml(appUrl)}">Открыть кабинет</a>
          </div>
          <div class="price-card">
            <h3>Про</h3>
            <div class="price"><strong>2 900 ₽</strong><span>/ мес</span></div>
            <p class="price-note">Для растущего ассортимента</p>
            <ul>
              <li>До 200 товаров</li>
              <li>1000 генераций в месяц</li>
              <li>500 публикаций в WB</li>
              <li>Приоритетная поддержка</li>
            </ul>
            <a class="btn btn-ghost" href="${escapeHtml(appUrl)}">Открыть кабинет</a>
          </div>
        </div>
        <p class="pricing-note">На этапе MVP оплата тестовая: реальные деньги не списываются. Реальная оплата подключается через Сам.Эквайринг (Самозанятые.рф). Цены и лимиты могут измениться — сообщим заранее.</p>
      </div>
    </section>

    <section class="section section-alt" id="faq">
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
    <section class="section" id="articles">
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
          <p class="eyebrow">Начните бесплатно</p>
          <h2>Сгенерируйте первую карточку за минуту</h2>
          <p>Зарегистрируйтесь в кабинете, включите демо-режим и посмотрите, как ИИ переписывает карточку и отвечает на отзыв. Без API-ключа и без оплаты.</p>
          <ul class="contact-list">
            <li>Пробный доступ на 14 дней</li>
            <li>Демо-режим без ключа WB</li>
            <li>Оплата на этапе MVP тестовая</li>
          </ul>
          <p class="contact-alt">Есть вопрос? <a href="${escapeHtml(config.github)}/issues" target="_blank" rel="noopener">Напишите в GitHub Issues</a></p>
        </div>
        <div class="lead-form contact-card">
          <h3>Что внутри кабинета</h3>
          <ul>
            <li>Синхронизация товаров Wildberries</li>
            <li>Оценка здоровья карточек и причины</li>
            <li>Генерация заголовка и описания под WB</li>
            <li>Diff «было / стало» и ручная правка</li>
            <li>Публикация по API, ретраи и проверка</li>
            <li>Ответы на отзывы и история версий</li>
          </ul>
          <a class="btn" href="${escapeHtml(appUrl)}">Открыть кабинет</a>
          <p class="form-note">Регистрация по email. Пароль — от 8 символов. На время MVP доступен пробный период.</p>
        </div>
      </div>
    </section>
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
        <p>Практические разборы для селлеров Wildberries, Ozon и Яндекс Маркета: карточки товаров, SEO-ключи, ответы на отзывы и автоматизация с ИИ.</p>
      </header>
      <div class="grid grid-3">${articles.map((a) => articleCard(config, a)).join('')}</div>
    </div>
  `;
  return layout({
    config,
    title: 'Статьи для селлеров',
    description: 'Практические разборы для селлеров Wildberries, Ozon и Яндекс Маркета: карточки товаров, SEO-ключи, ответы на отзывы и автоматизация с ИИ.',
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
      ${appCta(config)}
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
