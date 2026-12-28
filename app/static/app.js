/* Селлер-ИИ: SPA-кабинет. Без сборки, без внешних зависимостей. */

const state = {
  config: { paymentProvider: 'mock', inviteRequired: false, demoEnabled: true, telegramBotUsername: '' },
  user: null,
  usage: null,
  subscription: null,
  plan: null,
  connection: null,
  isAdmin: false,
  view: 'products',
  authMode: 'login',
  products: [],
  productCounts: { all: 0, problems: 0, good: 0 },
  productFilter: 'all',
  productQuery: '',
  currentProduct: null,
  selectedVersionId: null,
  versionDraft: null,
  generating: false,
  history: [],
  historyFilter: 'all',
  billing: null,
  faq: [],
  tickets: [],
  currentTicket: null,
  admin: null,
  modalResult: null,
  manualCardResult: null,
  manualReviewResult: null,
  pollTimer: null,
  pendingMockPayment: null,
  pendingBillingSuccess: false,
  pendingBillingView: false,
  searchTimer: null,
};

const VIEW_META = {
  products: { eyebrow: 'Wildberries', title: 'Товары WB', sub: 'Синхронизация, здоровье карточек, генерация и публикация по API' },
  cards: { eyebrow: 'Генерация', title: 'Карточка вручную', sub: 'Для товаров без API: заголовок, описание, ключи и идеи инфографики' },
  reviews: { eyebrow: 'Отзывы', title: 'Ответы на отзывы', sub: 'Вежливый ответ с учётом оценки, тона и цели' },
  history: { eyebrow: 'Архив', title: 'История генераций', sub: 'Ручные карточки и ответы на отзывы' },
  billing: { eyebrow: 'Тарифы', title: 'Биллинг', sub: 'План, лимиты и платежи' },
  support: { eyebrow: 'Помощь', title: 'Поддержка', sub: 'FAQ и обращения' },
  settings: { eyebrow: 'Аккаунт', title: 'Настройки', sub: 'Профиль, пароль и подключение WB' },
  admin: { eyebrow: 'Админ', title: 'Админ-панель', sub: 'Пользователи, подписки, ошибки публикаций и обращения' },
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

function fmtDate(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

function fmtDateOnly(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' });
}

function fmtMoney(value) {
  return new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 }).format(Number(value) || 0) + ' ₽';
}

let toastTimer = null;
function toast(message, type = 'info') {
  const el = $('#toast');
  el.textContent = message;
  el.className = 'toast' + (type === 'error' ? ' error' : type === 'success' ? ' success' : '');
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4200);
}

async function api(path, options = {}) {
  const opts = { credentials: 'same-origin', ...options };
  opts.headers = { ...(options.headers || {}) };
  if (opts.body && typeof opts.body !== 'string') {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, opts);
  const text = await res.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = { raw: text }; }
  }
  if (!res.ok) {
    const message = (data && data.error) || `Ошибка ${res.status}`;
    const error = new Error(message);
    error.status = res.status;
    if (res.status === 401 && !path.startsWith('/api/login') && !path.startsWith('/api/register')) {
      showAuth();
    }
    throw error;
  }
  return data;
}

function applyMe(data) {
  state.user = data.user;
  state.usage = data.usage;
  state.subscription = data.subscription;
  state.plan = data.plan;
  state.connection = data.connection;
  state.isAdmin = Boolean(data.isAdmin);
  updateSidebar();
}

async function loadMe() {
  const data = await api('/api/me');
  applyMe(data);
  return data;
}

function updateSidebar() {
  if (!state.user) return;
  const u = state.user;
  $('#user-name').textContent = u.name || 'Пользователь';
  $('#user-email').textContent = u.email || '';
  $('#user-avatar').textContent = (u.name || u.email || 'А').trim().charAt(0).toUpperCase();
  const usage = state.usage || {};
  $('#sidebar-plan').textContent = usage.planName || state.plan?.name || 'Пробный';
  const used = usage.generationsUsed ?? 0;
  const limit = usage.generationsLimit ?? 0;
  $('#usage-generations').textContent = `${used} / ${limit}`;
  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  $('#usage-bar-fill').style.width = pct + '%';
  $('#usage-publications').textContent = `${usage.publicationsUsed ?? 0} / ${usage.publicationsLimit ?? 0}`;
  $('#usage-products').textContent = `${usage.productsUsed ?? 0} / ${usage.productsLimit ?? 0}`;
  $('#usage-note').textContent = usage.expired ? 'Период закончился — выберите тариф' : 'Генерации за период';
  $('#nav-admin').hidden = !state.isAdmin;
}

function showAuth() {
  stopPolling();
  $('#cabinet').hidden = true;
  $('#auth-screen').hidden = false;
  setAuthMode(state.authMode);
}

function showCabinet() {
  $('#auth-screen').hidden = true;
  $('#cabinet').hidden = false;
  updateSidebar();
}

function setAuthMode(mode) {
  state.authMode = mode;
  $$('.auth-tab').forEach((tab) => tab.classList.toggle('active', tab.dataset.authTab === mode));
  const register = mode === 'register';
  $('#auth-title').textContent = register ? 'Регистрация' : 'Вход в кабинет';
  $('#auth-lead').textContent = register
    ? 'Создайте кабинет и подключите Wildberries за пару минут.'
    : 'Карточки товаров и публикация в Wildberries по API.';
  $('#auth-submit').textContent = register ? 'Создать аккаунт' : 'Войти';
  $('#auth-name-field').hidden = !register;
  $('#auth-invite-field').hidden = !(register && state.config.inviteRequired);
  $('#auth-password').autocomplete = register ? 'new-password' : 'current-password';
  $('#auth-error').hidden = true;
}

function setView(view) {
  if (view === 'admin' && !state.isAdmin) return;
  stopPolling();
  state.view = view;
  $$('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.view === view));
  $$('.view').forEach((section) => { section.hidden = section.id !== `view-${view}`; });
  const meta = VIEW_META[view] || VIEW_META.products;
  $('#view-eyebrow').textContent = meta.eyebrow;
  $('#view-title').textContent = meta.title;
  $('#view-sub').textContent = meta.sub;
  if (view === 'products') {
    if (state.currentProduct) renderProducts();
    else if (state.connection) loadProducts();
    else renderProducts();
  } else if (view === 'cards') {
    renderCards();
  } else if (view === 'reviews') {
    renderReviews();
  } else if (view === 'history') {
    loadHistory();
  } else if (view === 'billing') {
    loadBilling();
  } else if (view === 'support') {
    loadSupport();
  } else if (view === 'settings') {
    renderSettings();
  } else if (view === 'admin') {
    loadAdmin();
  }
}

/* ---------- Products ---------- */

function healthClass(score) {
  if (score >= 70) return 'health-good';
  if (score >= 50) return 'health-warn';
  return 'health-bad';
}

function pubLabel(status) {
  return ({
    queued: 'В очереди',
    publishing: 'Публикуется',
    retrying: 'Повтор',
    published: 'Опубликовано',
    verified: 'Проверено',
    failed: 'Ошибка',
    mismatch: 'Не применилось',
  })[status] || status || '—';
}

function pubBadge(status) {
  if (!status) return '';
  return `<span class="pub-badge pub-${esc(status)}">${esc(pubLabel(status))}</span>`;
}

function versionStatusLabel(status) {
  return ({ draft: 'черновик', published: 'опубликована', failed: 'ошибка', superseded: 'заменена' })[status] || status || '—';
}

function ticketStatusLabel(status) {
  return ({ open: 'открыто', pending: 'ждём ответа', closed: 'закрыто' })[status] || status || '—';
}

function paymentStatusLabel(status) {
  return ({ succeeded: 'оплачен', pending: 'ожидает', canceled: 'отменён', failed: 'ошибка' })[status] || status || '—';
}

function planName(id) {
  return ({ trial: 'Пробный', starter: 'Старт', pro: 'Про', expired: 'Истёк' })[id] || id || '—';
}

function subStatusLabel(status) {
  return ({ trialing: 'пробный', active: 'активен', past_due: 'просрочен', canceled: 'отменён' })[status] || status || '—';
}

function renderOnboarding() {
  const demo = state.config.demoEnabled
    ? `<div class="demo-box">
        <h3>Нет API-ключа под рукой?</h3>
        <p>Включите демо-режим: 3 тестовых товара, генерация работает по-настоящему, публикация имитируется и не меняет реальные карточки WB.</p>
        <button class="btn btn-ghost btn-block" type="button" data-action="wb-connect-demo">Попробовать в демо-режиме</button>
      </div>`
    : '';
  return `
    <div class="onboarding">
      <div class="onboarding-hero">
        <h2>Подключите Wildberries и наведите порядок в карточках</h2>
        <p>Селлер-ИИ сам синхронизирует товары, оценит здоровье карточек, перепишет заголовок и описание и отправит изменения в WB Content API. Вы только проверяете и подтверждаете.</p>
        <div class="steps-grid">
          <div class="step-card"><span class="step-num">1</span><h3>Подключите API-ключ</h3><p>Токен с категорией «Контент» из кабинета WB. Хранится в зашифрованном виде.</p></div>
          <div class="step-card"><span class="step-num">2</span><h3>Синхронизируйте товары</h3><p>Подтянем карточки, описания, характеристики и оценки здоровья.</p></div>
          <div class="step-card"><span class="step-num">3</span><h3>Сгенерируйте и опубликуйте</h3><p>Проверьте diff «было / стало» и отправьте изменения в WB.</p></div>
        </div>
      </div>
      <div class="connect-grid">
        <div class="panel connect-box">
          <div class="panel-head"><div><h2>Подключить Wildberries</h2><p>Нужен токен категории «Контент».</p></div></div>
          <label class="field">API-ключ WB
            <input id="wb-api-key" type="password" autocomplete="off" placeholder="Вставьте токен из кабинета WB">
          </label>
          <p class="form-error" id="wb-connect-error" hidden></p>
          <button class="btn btn-primary btn-block" type="button" data-action="wb-connect-live">Проверить и подключить</button>
          <p class="connect-note">Где взять: <a href="https://seller.wildberries.ru/" target="_blank" rel="noopener">кабинет продавца WB</a> → Настройки → Доступ к API → создать токен с категорией «Контент». Ключ не показывается в интерфейсе после сохранения.</p>
          <div class="security-note">Ключ шифруется на сервере и используется только для запросов к WB Content API. Мы не запрашиваем паспортные данные и не передаём ключ третьим лицам.</div>
        </div>
        <div class="panel connect-box">
          ${demo}
          <div class="panel-head"><div><h2>Что будет в кабинете</h2><p>После синхронизации появятся:</p></div></div>
          <ul class="result-list">
            <li>список товаров с оценкой здоровья и причинами;</li>
            <li>генерация заголовка и описания под требования WB;</li>
            <li>diff «было / стало» и ручная правка перед публикацией;</li>
            <li>очередь публикаций с ретраями и проверкой применения;</li>
            <li>история версий, отчёты и лимиты тарифа.</li>
          </ul>
        </div>
      </div>
    </div>`;
}

function renderConnectionBar() {
  const c = state.connection;
  if (!c) return '';
  const demo = c.mode === 'demo';
  const dotClass = c.status === 'error' ? 'error' : demo ? 'demo' : '';
  return `
    <div class="connection-bar">
      <div class="connection-info">
        <span class="connection-dot ${dotClass}"></span>
        <strong>${esc(c.title || 'Wildberries')}</strong>
        <span class="muted">${demo ? 'Демо-режим: публикация имитируется' : `Ключ ${esc(c.keyHint || '')}`}</span>
        <span class="muted">Синхронизация: ${c.lastSyncAt ? fmtDate(c.lastSyncAt) : 'ещё не было'}</span>
        ${c.lastError ? `<span class="issue issue-error">${esc(c.lastError)}</span>` : ''}
      </div>
      <div class="connection-actions">
        <button class="btn btn-sm btn-primary" type="button" data-action="wb-sync">Синхронизировать</button>
        <button class="btn btn-sm btn-ghost" type="button" data-action="wb-disconnect">Отключить</button>
      </div>
    </div>`;
}

function renderProductsList() {
  const items = state.products || [];
  const counts = state.productCounts || { all: 0, problems: 0, good: 0 };
  const avg = items.length ? Math.round(items.reduce((sum, p) => sum + (p.healthScore || 0), 0) / items.length) : 0;
  const usage = state.usage || {};
  const filters = [
    ['all', `Все (${counts.all})`],
    ['problems', `Проблемные (${counts.problems})`],
    ['good', `Хорошие (${counts.good})`],
  ];
  const list = items.length
    ? items.map((p) => {
        const issues = (p.healthIssues || []).slice(0, 2).map((issue) => `<span class="issue issue-${esc(issue.severity)}">${esc(issue.message)}</span>`).join('');
        const latestPub = p.latestPublication ? pubBadge(p.latestPublication.status) : '';
        return `
          <div class="product-row">
            <div class="product-main">
              <p class="product-title">${esc(p.title || 'Без названия')}</p>
              <div class="product-meta">
                <span>Артикул: ${esc(p.vendorCode || '—')}</span>
                <span>nmID: ${esc(p.externalId)}</span>
                <span>${esc(p.subjectName || 'Категория не указана')}</span>
                <span>Фото: ${p.photosCount ?? 0}</span>
              </div>
              ${issues ? `<div class="issue-list">${issues}</div>` : ''}
            </div>
            <div class="product-side">
              ${latestPub}
              <span class="health-badge ${healthClass(p.healthScore)}">${p.healthScore} / 100</span>
              <button class="btn btn-sm btn-primary" type="button" data-action="product-open" data-id="${p.id}">Открыть</button>
            </div>
          </div>`;
      }).join('')
    : `<div class="empty-state">
        <div class="empty-icon">▦</div>
        <h2>Товаров пока нет</h2>
        <p>Нажмите «Синхронизировать», чтобы подтянуть карточки из Wildberries. В демо-режиме появятся 3 тестовых товара.</p>
        <button class="btn btn-primary" type="button" data-action="wb-sync">Синхронизировать товары</button>
      </div>`;
  return `
    ${renderConnectionBar()}
    <div class="stats-grid">
      <div class="stat-card"><span class="stat-label">Товаров в кабинете</span><span class="stat-value">${items.length}</span></div>
      <div class="stat-card"><span class="stat-label">Среднее здоровье</span><span class="stat-value ${avg >= 70 ? 'good' : avg >= 50 ? 'warn' : 'bad'}">${avg}</span></div>
      <div class="stat-card"><span class="stat-label">Проблемных карточек</span><span class="stat-value ${counts.problems ? 'warn' : 'good'}">${counts.problems}</span></div>
      <div class="stat-card"><span class="stat-label">Публикации за период</span><span class="stat-value">${usage.publicationsUsed ?? 0} / ${usage.publicationsLimit ?? 0}</span></div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <input class="search-input" id="products-search" type="search" placeholder="Поиск по названию, артикулу, nmID" value="${esc(state.productQuery)}">
        <div class="filter-tabs">
          ${filters.map(([key, label]) => `<button type="button" class="filter-tab ${state.productFilter === key ? 'active' : ''}" data-filter="${key}">${esc(label)}</button>`).join('')}
        </div>
      </div>
    </div>
    <div class="product-list">${list}</div>`;
}

function renderProducts() {
  const el = $('#products-content');
  if (!state.connection) {
    el.innerHTML = renderOnboarding();
    return;
  }
  if (state.currentProduct) {
    el.innerHTML = renderProductDetail();
    attachProductInputs();
    return;
  }
  el.innerHTML = renderProductsList();
}

async function loadProducts() {
  try {
    const params = new URLSearchParams();
    if (state.productFilter !== 'all') params.set('filter', state.productFilter);
    if (state.productQuery) params.set('q', state.productQuery);
    const data = await api('/api/products?' + params.toString());
    state.products = data.items || [];
    state.productCounts = data.counts || { all: 0, problems: 0, good: 0 };
    if (data.connection) state.connection = data.connection;
    if (state.view === 'products' && !state.currentProduct) renderProducts();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function connectWB(mode) {
  const errorEl = $('#wb-connect-error');
  if (errorEl) errorEl.hidden = true;
  const body = { mode };
  if (mode === 'live') {
    const key = ($('#wb-api-key')?.value || '').trim();
    if (key.length < 10) {
      if (errorEl) { errorEl.textContent = 'Вставьте API-ключ WB (токен категории «Контент»).'; errorEl.hidden = false; }
      return;
    }
    body.apiKey = key;
  }
  try {
    const data = await api('/api/marketplace/wb/connect', { method: 'POST', body });
    state.connection = data.connection;
    toast(mode === 'demo' ? 'Демо-режим включён. Синхронизируем товары…' : 'Ключ проверен. Синхронизируем товары…', 'success');
    await syncWB();
  } catch (error) {
    if (errorEl) { errorEl.textContent = error.message; errorEl.hidden = false; }
    else toast(error.message, 'error');
  }
}

async function syncWB() {
  try {
    const data = await api('/api/marketplace/wb/sync', { method: 'POST', body: {} });
    if (data.connection) state.connection = data.connection;
    state.currentProduct = null;
    state.versionDraft = null;
    await loadMe();
    await loadProducts();
    toast(`Синхронизировано товаров: ${data.synced}${data.truncated ? ` (лимит тарифа — ${data.maxProducts})` : ''}`, 'success');
  } catch (error) {
    toast(error.message, 'error');
    if (state.view === 'products') renderProducts();
  }
}

async function disconnectWB() {
  if (!confirm('Отключить Wildberries? Товары, версии и публикации в кабинете будут удалены.')) return;
  try {
    await api('/api/marketplace/wb/connection', { method: 'DELETE' });
    state.connection = null;
    state.products = [];
    state.currentProduct = null;
    state.versionDraft = null;
    await loadMe();
    renderProducts();
    toast('Подключение удалено.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function openProduct(id) {
  try {
    const data = await api(`/api/products/${id}`);
    state.currentProduct = data.product;
    state.selectedVersionId = data.product.versions?.[0]?.id || null;
    state.versionDraft = null;
    renderProducts();
    startPollingIfNeeded();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function selectedVersion() {
  const versions = state.currentProduct?.versions || [];
  return versions.find((v) => v.id === state.selectedVersionId) || versions[0] || null;
}

function validateWb(title, description) {
  const errors = [];
  const warnings = [];
  const t = (title || '').trim();
  const d = (description || '').trim();
  if (!t) errors.push('Заголовок не заполнен.');
  else if (t.length > 60) errors.push(`Заголовок длиннее 60 символов (${t.length}). WB не примет карточку.`);
  if (!d) errors.push('Описание не заполнено.');
  else {
    if (d.length < 1000) errors.push(`Описание короче 1000 символов (${d.length}). WB требует минимум 1000.`);
    if (d.length > 5000) errors.push(`Описание длиннее 5000 символов (${d.length}). WB не примет карточку.`);
    else if (d.length > 2000) warnings.push(`Описание длиннее 2000 символов (${d.length}). Стандартный лимит WB — 2000.`);
  }
  return { errors, warnings };
}

function renderPublicationStatus(pub) {
  if (!pub) return '';
  const active = ['queued', 'publishing', 'retrying'].includes(pub.status);
  const canVerify = ['published', 'verified', 'mismatch'].includes(pub.status);
  const canRetry = ['failed', 'mismatch'].includes(pub.status);
  return `
    <div class="pub-status">
      <div class="pub-status-head">
        ${pubBadge(pub.status)}
        <span class="pub-meta">Попытка ${pub.attempts || 0} из ${pub.maxAttempts || 3}</span>
        ${active ? '<span class="spinner"></span><span class="pub-meta">Публикация в очереди…</span>' : ''}
      </div>
      ${pub.error ? `<p class="pub-error">${esc(pub.error)}</p>` : ''}
      <div class="pub-meta">
        Создана: ${fmtDate(pub.createdAt)}
        ${pub.publishedAt ? ` · Принята WB: ${fmtDate(pub.publishedAt)}` : ''}
        ${pub.verifiedAt ? ` · Проверена: ${fmtDate(pub.verifiedAt)}` : ''}
      </div>
      ${(canVerify || canRetry) ? `<div class="pub-actions">
        ${canVerify ? `<button class="btn btn-sm btn-ghost" type="button" data-action="verify-publication" data-id="${pub.id}">Проверить, применилось ли</button>` : ''}
        ${canRetry ? `<button class="btn btn-sm btn-primary" type="button" data-action="retry-publication" data-id="${pub.id}">Повторить публикацию</button>` : ''}
      </div>` : ''}
    </div>`;
}

function renderProductDetail() {
  const p = state.currentProduct;
  if (!p) return '';
  const versions = p.versions || [];
  const pubs = p.publications || [];
  const selected = selectedVersion();
  const selectedPub = selected ? pubs.find((pub) => pub.versionId === selected.id) : null;
  const draftTitle = state.versionDraft?.title ?? selected?.title ?? '';
  const draftDescription = state.versionDraft?.description ?? selected?.description ?? '';
  const validation = selected ? validateWb(draftTitle, draftDescription) : { errors: [], warnings: [] };
  const issues = (p.healthIssues || []).map((issue) => `<span class="issue issue-${esc(issue.severity)}">${esc(issue.message)}</span>`).join('');
  const characteristics = (p.characteristics || []).map((item) => {
    const value = Array.isArray(item.value) ? item.value.join(', ') : item.value;
    return `<li><span>${esc(item.name || 'Характеристика')}:</span> ${esc(value || '—')}</li>`;
  }).join('');
  const dimensions = p.dimensions || {};
  const dims = ['length', 'width', 'height', 'weightBrutto']
    .filter((key) => dimensions[key] !== undefined && dimensions[key] !== null)
    .map((key) => `<span>${({ length: 'Длина', width: 'Ширина', height: 'Высота', weightBrutto: 'Вес' })[key]}: ${esc(dimensions[key])}</span>`)
    .join('');
  const activePub = selectedPub && ['queued', 'publishing', 'retrying'].includes(selectedPub.status);
  const publishDisabled = validation.errors.length > 0 || selected?.status === 'published' || activePub;
  const editor = selected ? `
    <div class="editor-panel">
      <div class="editor-head">
        <div>
          <span class="badge badge-${esc(selected.status)}">Версия ${selected.versionNo} · ${esc(versionStatusLabel(selected.status))}</span>
          <p class="panel-sub" style="margin-top:6px">Проверьте текст. Публикация отправит в WB именно то, что вы сохранили.</p>
        </div>
        <div class="editor-actions">
          <button class="btn btn-sm btn-ghost" type="button" data-action="save-version">Сохранить черновик</button>
          <button class="btn btn-sm btn-primary" id="publish-version-btn" type="button" data-action="publish-version" ${publishDisabled ? 'disabled' : ''}>Опубликовать в WB</button>
        </div>
      </div>
      <label class="field">Заголовок WB (до 60 символов)
        <input id="version-title" type="text" value="${esc(draftTitle)}" maxlength="200">
        <span class="char-counter ${draftTitle.length > 60 ? 'over' : ''}" id="title-counter">${draftTitle.length} / 60</span>
      </label>
      <label class="field">Описание WB (1000–2000 символов, максимум 5000)
        <textarea id="version-description" rows="12">${esc(draftDescription)}</textarea>
        <span class="char-counter ${draftDescription.length < 1000 || draftDescription.length > 2000 ? 'over' : ''}" id="desc-counter">${draftDescription.length} символов</span>
      </label>
      <div class="validation" id="version-validation">
        ${validation.errors.map((message) => `<div class="validation-error">${esc(message)}</div>`).join('')}
        ${validation.warnings.map((message) => `<div class="validation-warning">${esc(message)}</div>`).join('')}
      </div>
      <div class="diff-grid">
        <div class="diff-block"><span class="diff-label">Заголовок: было</span><div class="diff-before">${esc(p.title || '—')}</div></div>
        <div class="diff-block"><span class="diff-label">Заголовок: станет</span><div class="diff-after">${esc(draftTitle || '—')}</div></div>
        <div class="diff-block"><span class="diff-label">Описание: было</span><div class="diff-before">${esc((p.description || '—').slice(0, 700))}${(p.description || '').length > 700 ? '…' : ''}</div></div>
        <div class="diff-block"><span class="diff-label">Описание: станет</span><div class="diff-after">${esc((draftDescription || '—').slice(0, 700))}${(draftDescription || '').length > 700 ? '…' : ''}</div></div>
      </div>
      ${selected.keywords?.length ? `<div class="result-block"><h3>Ключевые слова</h3><div class="chips">${selected.keywords.map((k) => `<span class="chip">${esc(k)}</span>`).join('')}</div></div>` : ''}
      ${selected.benefits?.length ? `<div class="result-block"><h3>Преимущества</h3><ul class="result-list">${selected.benefits.map((b) => `<li>${esc(b)}</li>`).join('')}</ul></div>` : ''}
      ${selected.infographic?.length ? `<div class="result-block"><h3>Идеи для инфографики</h3><ul class="result-list">${selected.infographic.map((b) => `<li>${esc(b)}</li>`).join('')}</ul></div>` : ''}
      ${selected.seoTitle ? `<div class="result-block"><h3>SEO-заголовок</h3><p>${esc(selected.seoTitle)}</p></div>` : ''}
      ${selected.checklist?.length ? `<div class="result-block"><h3>Чек-лист перед публикацией</h3><ul class="result-list">${selected.checklist.map((b) => `<li>${esc(b)}</li>`).join('')}</ul></div>` : ''}
      ${selectedPub ? renderPublicationStatus(selectedPub) : ''}
    </div>` : `
    <div class="empty-state">
      <div class="empty-icon">✦</div>
      <h2>Сгенерируйте первую версию</h2>
      <p>ИИ перепишет заголовок и описание под требования WB. Затем вы проверите diff и опубликуете.</p>
    </div>`;

  const versionRows = versions.map((v) => `
    <div class="version-row ${v.id === selected?.id ? 'selected' : ''}">
      <div class="version-main">
        <p class="version-title">Версия ${v.versionNo}: ${esc(v.title)}</p>
        <div class="version-meta"><span class="badge badge-${esc(v.status)}">${esc(versionStatusLabel(v.status))}</span><span>${fmtDate(v.createdAt)}</span><span>${v.description.length} символов</span></div>
      </div>
      <div class="version-actions">
        <button class="btn btn-sm btn-ghost" type="button" data-action="select-version" data-id="${v.id}">${v.id === selected?.id ? 'Выбрана' : 'Открыть'}</button>
      </div>
    </div>`).join('');

  const pubRows = pubs.map((pub) => `
    <div class="publication-row">
      <div class="publication-main">
        <p class="publication-title">Публикация #${pub.id} · версия ${versions.find((v) => v.id === pub.versionId)?.versionNo || pub.versionId}</p>
        <div class="publication-meta">
          ${pubBadge(pub.status)}
          <span>Попытка ${pub.attempts}/${pub.maxAttempts}</span>
          <span>${fmtDate(pub.createdAt)}</span>
          ${pub.error ? `<span class="issue issue-error">${esc(pub.error)}</span>` : ''}
        </div>
      </div>
      <div class="publication-actions">
        ${['published', 'verified', 'mismatch'].includes(pub.status) ? `<button class="btn btn-sm btn-ghost" type="button" data-action="verify-publication" data-id="${pub.id}">Проверить</button>` : ''}
        ${['failed', 'mismatch'].includes(pub.status) ? `<button class="btn btn-sm btn-primary" type="button" data-action="retry-publication" data-id="${pub.id}">Повторить</button>` : ''}
      </div>
    </div>`).join('');

  return `
    <div class="detail-head">
      <div>
        <button class="btn btn-sm btn-ghost back-btn" type="button" data-action="products-back">← К списку товаров</button>
        <h2 class="detail-title">${esc(p.title || 'Без названия')}</h2>
        <div class="detail-meta">
          <span>Артикул: ${esc(p.vendorCode || '—')}</span>
          <span>nmID: ${esc(p.externalId)}</span>
          <span>${esc(p.subjectName || 'Категория не указана')}</span>
          <span>Бренд: ${esc(p.brand || '—')}</span>
          <span class="health-badge ${healthClass(p.healthScore)}">${p.healthScore} / 100</span>
        </div>
      </div>
    </div>
    <div class="detail-grid">
      <div class="panel card-panel">
        <div class="panel-head"><div><h2>Текущая карточка WB</h2><p>Данные из последней синхронизации</p></div></div>
        <div class="card-block"><h3>Заголовок</h3><p>${esc(p.title || '—')}</p></div>
        <div class="card-block"><h3>Описание</h3><div class="scroll-box"><p class="pre-line">${esc(p.description || '—')}</p></div></div>
        <div class="card-block"><h3>Характеристики</h3>${characteristics ? `<ul class="char-list">${characteristics}</ul>` : '<p>Не заполнены.</p>'}</div>
        <div class="card-block"><h3>Габариты и вес</h3>${dims ? `<div class="dim-list">${dims}</div>` : '<p>Не заполнены.</p>'}</div>
        <div class="card-block"><h3>Фото</h3><p>${p.photosCount ?? 0} шт. (фото через MVP не обновляются)</p></div>
        <div class="card-block"><h3>Здоровье карточки</h3>${issues ? `<div class="issue-list">${issues}</div>` : '<p>Критичных замечаний нет.</p>'}</div>
      </div>
      <div class="panel editor-panel">
        <div class="panel-head">
          <div><h2>Генерация и публикация</h2><p>ИИ перепишет заголовок и описание, остальные поля сохранятся.</p></div>
        </div>
        <div class="form-row">
          <label class="field">Тон
            <select id="gen-tone">
              ${['Продающий', 'Экспертный', 'Дружелюбный', 'Премиальный'].map((tone) => `<option ${tone === (state.user?.defaultTone || 'Продающий') ? 'selected' : ''}>${tone}</option>`).join('')}
            </select>
          </label>
          <div style="display:flex;align-items:flex-end">
            <button class="btn btn-primary btn-block" type="button" data-action="generate-version" ${state.generating ? 'disabled' : ''}>${state.generating ? '<span class="spinner"></span> Генерируем…' : 'Сгенерировать карточку'}</button>
          </div>
        </div>
        ${editor}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><div><h2>Версии карточки</h2><p>Все генерации сохраняются в истории</p></div></div>
      <div class="versions-list">${versionRows || '<p class="panel-sub">Версий пока нет.</p>'}</div>
    </div>
    <div class="panel">
      <div class="panel-head"><div><h2>История публикаций</h2><p>Статусы, ошибки и проверка применения</p></div></div>
      <div class="publications-list">${pubRows || '<p class="panel-sub">Публикаций пока нет.</p>'}</div>
    </div>`;
}

function attachProductInputs() {
  const titleEl = $('#version-title');
  const descEl = $('#version-description');
  if (!titleEl || !descEl) return;
  const handler = () => {
    state.versionDraft = { title: titleEl.value, description: descEl.value };
    updateVersionEditorState();
  };
  titleEl.addEventListener('input', handler);
  descEl.addEventListener('input', handler);
}

function updateVersionEditorState() {
  const titleEl = $('#version-title');
  const descEl = $('#version-description');
  if (!titleEl || !descEl) return;
  const title = titleEl.value;
  const description = descEl.value;
  const validation = validateWb(title, description);
  const titleCounter = $('#title-counter');
  const descCounter = $('#desc-counter');
  if (titleCounter) {
    titleCounter.textContent = `${title.length} / 60`;
    titleCounter.classList.toggle('over', title.length > 60);
  }
  if (descCounter) {
    descCounter.textContent = `${description.length} символов`;
    descCounter.classList.toggle('over', description.length < 1000 || description.length > 2000);
  }
  const validationEl = $('#version-validation');
  if (validationEl) {
    validationEl.innerHTML = [
      ...validation.errors.map((message) => `<div class="validation-error">${esc(message)}</div>`),
      ...validation.warnings.map((message) => `<div class="validation-warning">${esc(message)}</div>`),
    ].join('');
  }
  const publishBtn = $('#publish-version-btn');
  if (publishBtn) {
    const version = selectedVersion();
    const pubs = state.currentProduct?.publications || [];
    const activePub = pubs.some((pub) => pub.versionId === version?.id && ['queued', 'publishing', 'retrying'].includes(pub.status));
    publishBtn.disabled = validation.errors.length > 0 || version?.status === 'published' || activePub;
  }
}

function replaceVersion(version) {
  if (!state.currentProduct) return;
  const versions = state.currentProduct.versions || [];
  const index = versions.findIndex((v) => v.id === version.id);
  if (index >= 0) versions[index] = version;
  else versions.unshift(version);
  state.currentProduct.versions = versions;
}

function upsertPublication(publication) {
  if (!state.currentProduct) return;
  const pubs = state.currentProduct.publications || [];
  const index = pubs.findIndex((p) => p.id === publication.id);
  if (index >= 0) pubs[index] = publication;
  else pubs.unshift(publication);
  state.currentProduct.publications = pubs;
}

async function generateVersion() {
  if (!state.currentProduct || state.generating) return;
  const tone = $('#gen-tone')?.value || 'Продающий';
  state.generating = true;
  renderProducts();
  try {
    const data = await api(`/api/products/${state.currentProduct.id}/generate`, { method: 'POST', body: { tone } });
    state.currentProduct.versions = state.currentProduct.versions || [];
    state.currentProduct.versions.unshift(data.version);
    state.selectedVersionId = data.version.id;
    state.versionDraft = null;
    state.usage = data.usage;
    updateSidebar();
    toast('Карточка сгенерирована. Проверьте текст и опубликуйте.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    state.generating = false;
    renderProducts();
  }
}

async function saveVersion() {
  const version = selectedVersion();
  if (!version) return;
  const title = $('#version-title')?.value || '';
  const description = $('#version-description')?.value || '';
  try {
    const data = await api(`/api/versions/${version.id}`, { method: 'PATCH', body: { title, description } });
    replaceVersion(data.version);
    state.versionDraft = null;
    toast('Черновик сохранён.', 'success');
    renderProducts();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function publishVersion() {
  const version = selectedVersion();
  if (!version) return;
  const title = $('#version-title')?.value ?? version.title;
  const description = $('#version-description')?.value ?? version.description;
  try {
    if (title !== version.title || description !== version.description) {
      const saved = await api(`/api/versions/${version.id}`, { method: 'PATCH', body: { title, description } });
      replaceVersion(saved.version);
    }
    const data = await api(`/api/versions/${version.id}/publish`, { method: 'POST', body: {} });
    replaceVersion(data.version);
    upsertPublication(data.publication);
    state.versionDraft = null;
    state.usage = data.usage;
    updateSidebar();
    toast('Публикация поставлена в очередь.', 'success');
    renderProducts();
    startPollingIfNeeded();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function retryPublication(id) {
  try {
    const data = await api(`/api/publications/${id}/retry`, { method: 'POST', body: {} });
    upsertPublication(data.publication);
    toast('Публикация поставлена в очередь повторно.', 'success');
    renderProducts();
    startPollingIfNeeded();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function verifyPublication(id) {
  try {
    const data = await api(`/api/publications/${id}/verify`, { method: 'POST', body: {} });
    upsertPublication(data.publication);
    toast(data.check?.matched ? 'Изменения применились в WB.' : 'WB пока не применил изменения. Синхронизация может занимать до 30 минут.', data.check?.matched ? 'success' : 'info');
    renderProducts();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function stopPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function startPollingIfNeeded() {
  stopPolling();
  const p = state.currentProduct;
  if (!p) return;
  const active = (p.publications || []).some((pub) => ['queued', 'publishing', 'retrying'].includes(pub.status));
  if (!active) return;
  state.pollTimer = setInterval(async () => {
    if (state.view !== 'products' || !state.currentProduct) {
      stopPolling();
      return;
    }
    try {
      const data = await api(`/api/products/${state.currentProduct.id}`);
      const wasActive = (state.currentProduct.publications || []).some((pub) => ['queued', 'publishing', 'retrying'].includes(pub.status));
      state.currentProduct = data.product;
      const stillActive = (data.product.publications || []).some((pub) => ['queued', 'publishing', 'retrying'].includes(pub.status));
      if (wasActive && !stillActive) {
        const latest = data.product.publications?.[0];
        if (latest?.status === 'published') toast('Публикация принята WB. Можно проверить применение.', 'success');
        if (latest?.status === 'failed') toast('Публикация не удалась: ' + (latest.error || 'ошибка'), 'error');
      }
      if (!stillActive) stopPolling();
      const activeEl = document.activeElement;
      const editing = activeEl && ['INPUT', 'TEXTAREA'].includes(activeEl.tagName) && activeEl.closest('#products-content');
      if (!editing) renderProducts();
    } catch (error) {
      /* тихо игнорируем временные ошибки опроса */
    }
  }, 2000);
}

/* ---------- Manual card / reviews ---------- */

function cardToText(result) {
  if (!result) return '';
  const lines = [];
  lines.push('ЗАГОЛОВОК: ' + (result.title || ''));
  if (result.titleAlternatives?.length) lines.push('АЛЬТЕРНАТИВЫ: ' + result.titleAlternatives.join(' | '));
  if (result.shortDescription) lines.push('КОРОТКОЕ ОПИСАНИЕ: ' + result.shortDescription);
  lines.push('', 'ОПИСАНИЕ:', result.description || '');
  if (result.keywords?.length) lines.push('', 'КЛЮЧЕВЫЕ СЛОВА: ' + result.keywords.join(', '));
  if (result.benefits?.length) lines.push('', 'ПРЕИМУЩЕСТВА:', ...result.benefits.map((b) => '— ' + b));
  if (result.infographic?.length) lines.push('', 'ИДЕИ ДЛЯ ИНФОГРАФИКИ:', ...result.infographic.map((b) => '— ' + b));
  if (result.seoTitle) lines.push('', 'SEO-ЗАГОЛОВОК: ' + result.seoTitle);
  if (result.checklist?.length) lines.push('', 'ЧЕК-ЛИСТ:', ...result.checklist.map((b) => '— ' + b));
  return lines.join('\n');
}

function reviewToText(result) {
  if (!result) return '';
  const lines = [];
  lines.push('ТОНАЛЬНОСТЬ: ' + (result.sentiment || ''));
  lines.push('', 'ОТВЕТ:', result.reply || '');
  if (result.shortReply) lines.push('', 'КОРОТКИЙ ОТВЕТ:', result.shortReply);
  if (result.action) lines.push('', 'ЧТО СДЕЛАТЬ ПРОДАВЦУ:', result.action);
  if (result.tags?.length) lines.push('', 'ТЕГИ: ' + result.tags.join(', '));
  return lines.join('\n');
}

function renderCardResult(result, mode = 'manual') {
  if (!result) return '';
  const copyAction = mode === 'modal' ? 'copy-modal' : 'copy-card-all';
  const downloadAction = mode === 'modal' ? 'download-modal' : 'download-card';
  return `
    <div class="result-head">
      <div><span class="badge badge-card">Карточка</span><h2>${esc(result.title || 'Готово')}</h2></div>
      <div class="result-actions">
        <button class="btn btn-sm btn-ghost" type="button" data-action="${copyAction}">Копировать всё</button>
        <button class="btn btn-sm btn-ghost" type="button" data-action="${downloadAction}">Скачать .txt</button>
      </div>
    </div>
    <div class="result-stack">
      <div class="result-block"><h3>Заголовок</h3><p>${esc(result.title || '—')}</p></div>
      ${result.titleAlternatives?.length ? `<div class="result-block"><h3>Альтернативные заголовки</h3><ul class="result-list">${result.titleAlternatives.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>` : ''}
      ${result.shortDescription ? `<div class="result-block"><h3>Короткое описание</h3><p>${esc(result.shortDescription)}</p></div>` : ''}
      <div class="result-block"><h3>Описание</h3><p class="pre-line">${esc(result.description || '—')}</p></div>
      ${result.keywords?.length ? `<div class="result-block"><h3>Ключевые слова</h3><div class="chips">${result.keywords.map((item) => `<span class="chip">${esc(item)}</span>`).join('')}</div></div>` : ''}
      ${result.benefits?.length ? `<div class="result-block"><h3>Преимущества</h3><ul class="result-list">${result.benefits.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>` : ''}
      ${result.infographic?.length ? `<div class="result-block"><h3>Идеи для инфографики</h3><ul class="result-list">${result.infographic.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>` : ''}
      ${result.seoTitle ? `<div class="result-block"><h3>SEO-заголовок</h3><p>${esc(result.seoTitle)}</p></div>` : ''}
      ${result.checklist?.length ? `<div class="result-block"><h3>Чек-лист перед публикацией</h3><ul class="result-list">${result.checklist.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>` : ''}
    </div>`;
}

function renderReviewResult(result, mode = 'manual') {
  if (!result) return '';
  const copyAction = mode === 'modal' ? 'copy-modal' : 'copy-review-all';
  const downloadAction = mode === 'modal' ? 'download-modal' : 'download-review';
  const sentiment = ({ positive: 'Позитивный', neutral: 'Нейтральный', negative: 'Негативный' })[result.sentiment] || 'Нейтральный';
  const sentimentClass = result.sentiment === 'positive' ? 'badge-published' : result.sentiment === 'negative' ? 'badge-failed' : 'badge-draft';
  return `
    <div class="result-head">
      <div><span class="badge badge-review">Ответ на отзыв</span><h2>Готовый ответ</h2></div>
      <div class="result-actions">
        <button class="btn btn-sm btn-ghost" type="button" data-action="${copyAction}">Копировать всё</button>
        <button class="btn btn-sm btn-ghost" type="button" data-action="${downloadAction}">Скачать .txt</button>
      </div>
    </div>
    <div class="result-stack">
      <div class="chips"><span class="badge ${sentimentClass}">${sentiment}</span>${(result.tags || []).map((tag) => `<span class="chip">${esc(tag)}</span>`).join('')}</div>
      <div class="result-block"><h3>Ответ</h3><p class="pre-line">${esc(result.reply || '—')}</p></div>
      ${result.shortReply ? `<div class="result-block"><h3>Короткий ответ</h3><p>${esc(result.shortReply)}</p></div>` : ''}
      ${result.action ? `<div class="result-block"><h3>Что сделать продавцу</h3><p>${esc(result.action)}</p></div>` : ''}
    </div>`;
}

function renderCards() {
  const el = $('#cards-content');
  const result = state.manualCardResult;
  el.innerHTML = `
    <div class="workspace">
      <form id="card-form" class="panel form">
        <div class="panel-head"><div><h2>Данные товара</h2><p>Для товаров без API. Чем подробнее характеристики, тем точнее карточка.</p></div></div>
        <div class="form-row">
          <label class="field">Маркетплейс<select id="card-marketplace"><option>Wildberries</option><option>Ozon</option><option>Яндекс Маркет</option></select></label>
          <label class="field">Тон<select id="card-tone">${['Продающий', 'Экспертный', 'Дружелюбный', 'Премиальный'].map((tone) => `<option ${tone === (state.user?.defaultTone || 'Продающий') ? 'selected' : ''}>${tone}</option>`).join('')}</select></label>
        </div>
        <label class="field">Название товара<input id="card-name" required placeholder="Например, термокружка 500 мл"></label>
        <div class="form-row">
          <label class="field">Категория<input id="card-category" placeholder="Посуда / товары для дома"></label>
          <label class="field">Бренд<input id="card-brand" placeholder="Если есть"></label>
        </div>
        <div class="form-row">
          <label class="field">Цена<input id="card-price" placeholder="1 490 ₽"></label>
          <label class="field">Аудитория<input id="card-audience" placeholder="Офисные сотрудники, студенты"></label>
        </div>
        <label class="field">Характеристики и особенности<textarea id="card-features" rows="5" required placeholder="Материал, размеры, комплектация, что важно для покупателя..."></textarea></label>
        <label class="field">Ключевые запросы <span class="hint">необязательно</span><input id="card-keywords" placeholder="термокружка, кружка с крышкой"></label>
        <p class="form-error" id="card-error" hidden></p>
        <button class="btn btn-primary btn-block" id="card-submit" type="submit">Сгенерировать карточку</button>
        <p class="form-hint">ИИ не публикует текст сам — вы проверяете и копируете его в кабинет продавца.</p>
      </form>
      <div class="panel result-panel">
        ${result ? renderCardResult(result) : `<div class="empty-state"><div class="empty-icon">✦</div><h2>Здесь появится карточка</h2><p>Заполните данные товара и нажмите «Сгенерировать карточку». Обычно это занимает 20–60 секунд.</p></div>`}
      </div>
    </div>`;
}

function renderReviews() {
  const el = $('#reviews-content');
  const result = state.manualReviewResult;
  el.innerHTML = `
    <div class="workspace">
      <form id="review-form" class="panel form">
        <div class="panel-head"><div><h2>Данные отзыва</h2><p>Вставьте текст отзыва — ИИ подготовит вежливый ответ от имени продавца.</p></div></div>
        <div class="form-row">
          <label class="field">Маркетплейс<select id="review-marketplace"><option>Wildberries</option><option>Ozon</option><option>Яндекс Маркет</option></select></label>
          <label class="field">Оценка<select id="review-rating"><option value="5">5 — отлично</option><option value="4">4 — хорошо</option><option value="3">3 — нейтрально</option><option value="2">2 — плохо</option><option value="1">1 — очень плохо</option></select></label>
        </div>
        <label class="field">Товар<input id="review-product" required placeholder="Например, термокружка 500 мл"></label>
        <div class="form-row">
          <label class="field">Тон<select id="review-tone">${['Официальный', 'Дружелюбный', 'Краткий', 'Экспертный'].map((tone) => `<option>${tone}</option>`).join('')}</select></label>
          <label class="field">Цель<select id="review-goal">${['Ответить на отзыв', 'Поблагодарить', 'Вернуть клиента', 'Уточнить детали'].map((goal) => `<option>${goal}</option>`).join('')}</select></label>
        </div>
        <label class="field">Текст отзыва<textarea id="review-text" rows="5" required placeholder="Что написал покупатель..."></textarea></label>
        <label class="field">Подпись <span class="hint">необязательно</span><input id="review-signature" placeholder="Например, команда бренда"></label>
        <p class="form-error" id="review-error" hidden></p>
        <button class="btn btn-primary btn-block" id="review-submit" type="submit">Сгенерировать ответ</button>
        <p class="form-hint">Ответ не публикуется автоматически — скопируйте его в кабинет площадки.</p>
      </form>
      <div class="panel result-panel">
        ${result ? renderReviewResult(result) : `<div class="empty-state"><div class="empty-icon">↩</div><h2>Здесь появится ответ</h2><p>Вставьте отзыв и нажмите «Сгенерировать ответ». ИИ учтёт оценку, тон и цель.</p></div>`}
      </div>
    </div>`;
}

async function handleCardSubmit(event) {
  event.preventDefault();
  const errorEl = $('#card-error');
  if (errorEl) errorEl.hidden = true;
  const body = {
    marketplace: $('#card-marketplace')?.value,
    tone: $('#card-tone')?.value,
    productName: $('#card-name')?.value,
    category: $('#card-category')?.value,
    brand: $('#card-brand')?.value,
    price: $('#card-price')?.value,
    audience: $('#card-audience')?.value,
    features: $('#card-features')?.value,
    keywords: $('#card-keywords')?.value,
  };
  const btn = $('#card-submit');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Генерируем…'; }
  try {
    const data = await api('/api/generate/card', { method: 'POST', body });
    state.manualCardResult = data.generation.result;
    state.usage = data.usage;
    updateSidebar();
    renderCards();
    toast('Карточка готова.', 'success');
  } catch (error) {
    if (errorEl) { errorEl.textContent = error.message; errorEl.hidden = false; }
    if (btn) { btn.disabled = false; btn.textContent = 'Сгенерировать карточку'; }
  }
}

async function handleReviewSubmit(event) {
  event.preventDefault();
  const errorEl = $('#review-error');
  if (errorEl) errorEl.hidden = true;
  const body = {
    marketplace: $('#review-marketplace')?.value,
    rating: Number($('#review-rating')?.value || 5),
    productName: $('#review-product')?.value,
    tone: $('#review-tone')?.value,
    goal: $('#review-goal')?.value,
    reviewText: $('#review-text')?.value,
    signature: $('#review-signature')?.value,
  };
  const btn = $('#review-submit');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Генерируем…'; }
  try {
    const data = await api('/api/generate/review', { method: 'POST', body });
    state.manualReviewResult = data.generation.result;
    state.usage = data.usage;
    updateSidebar();
    renderReviews();
    toast('Ответ готов.', 'success');
  } catch (error) {
    if (errorEl) { errorEl.textContent = error.message; errorEl.hidden = false; }
    if (btn) { btn.disabled = false; btn.textContent = 'Сгенерировать ответ'; }
  }
}

/* ---------- History ---------- */

async function loadHistory() {
  try {
    const data = await api('/api/history');
    state.history = data.items || [];
    renderHistory();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function renderHistory() {
  const el = $('#history-content');
  const items = state.history.filter((item) => state.historyFilter === 'all' || item.type === state.historyFilter);
  const filters = [['all', 'Все'], ['card', 'Карточки'], ['review', 'Отзывы']];
  el.innerHTML = `
    <div class="panel">
      <div class="toolbar">
        <div class="filter-tabs">
          ${filters.map(([key, label]) => `<button type="button" class="filter-tab ${state.historyFilter === key ? 'active' : ''}" data-history-filter="${key}">${label}</button>`).join('')}
        </div>
        <button class="btn btn-sm btn-ghost" type="button" data-action="history-refresh">Обновить</button>
      </div>
    </div>
    <div class="history-list">
      ${items.length ? items.map((item) => `
        <div class="history-item">
          <div class="history-main">
            <p class="history-title"><span class="badge ${item.type === 'card' ? 'badge-card' : 'badge-review'}">${item.type === 'card' ? 'Карточка' : 'Отзыв'}</span> ${esc(item.productName || 'Без названия')}</p>
            <p class="history-preview">${esc(item.preview || '')}</p>
            <div class="history-meta"><span>${esc(item.marketplace || '')}</span><span>${fmtDate(item.createdAt)}</span></div>
          </div>
          <div class="history-actions">
            <button class="btn btn-sm btn-ghost" type="button" data-action="history-open" data-id="${item.id}">Открыть</button>
            <button class="btn btn-sm btn-danger" type="button" data-action="history-delete" data-id="${item.id}">Удалить</button>
          </div>
        </div>`).join('') : `<div class="empty-state"><div class="empty-icon">◷</div><h2>История пуста</h2><p>Сгенерируйте карточку или ответ на отзыв — результат появится здесь.</p></div>`}
    </div>`;
}

async function openHistoryItem(id) {
  try {
    const data = await api(`/api/history/${id}`);
    const generation = data.generation;
    state.modalResult = { type: generation.type, result: generation.result };
    const html = generation.type === 'card' ? renderCardResult(generation.result, 'modal') : renderReviewResult(generation.result, 'modal');
    openModal(`<h2 class="modal-title">${esc(generation.productName || 'Генерация')}</h2><p class="modal-sub">${esc(generation.marketplace || '')} · ${fmtDate(generation.createdAt)}</p>${html}`);
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function deleteHistoryItem(id) {
  if (!confirm('Удалить эту генерацию из истории?')) return;
  try {
    await api(`/api/history/${id}`, { method: 'DELETE' });
    toast('Генерация удалена.', 'success');
    await loadHistory();
  } catch (error) {
    toast(error.message, 'error');
  }
}

/* ---------- Billing ---------- */

async function loadBilling() {
  try {
    const data = await api('/api/billing');
    state.billing = data;
    renderBilling();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function usageRow(label, used, limit) {
  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return `<div class="usage-row"><div class="usage-row-head"><span>${esc(label)}</span><strong>${used} / ${limit}</strong></div><div class="usage-track"><span class="usage-fill" style="width:${pct}%"></span></div></div>`;
}

function renderBilling() {
  const el = $('#billing-content');
  const b = state.billing;
  if (!b) { el.innerHTML = '<div class="loading-row"><span class="spinner"></span> Загружаем биллинг…</div>'; return; }
  const usage = b.usage;
  const providerNote = b.provider === 'mock'
    ? 'Тестовый режим: реальные деньги не списываются. Для реальной оплаты подключите Сам.Эквайринг (Самозанятые.рф).'
    : 'Оплата через Сам.Эквайринг (Самозанятые.рф). После оплаты тариф активируется автоматически.';
  const plans = b.plans.map((plan) => {
    const current = plan.current;
    const featured = plan.id === 'starter';
    const button = current
      ? `<button class="btn btn-ghost" type="button" disabled>Текущий тариф</button>`
      : plan.available
        ? `<button class="btn ${featured ? 'btn-accent' : 'btn-primary'}" type="button" data-action="checkout" data-plan="${esc(plan.id)}">Оформить «${esc(plan.name)}»</button>`
        : `<button class="btn btn-ghost" type="button" disabled>Недоступен</button>`;
    return `
      <div class="plan-card ${current ? 'current' : ''} ${featured ? 'featured' : ''}">
        ${featured ? '<span class="plan-badge">Популярный</span>' : ''}
        <h3>${esc(plan.name)}</h3>
        <div class="plan-price"><strong>${plan.price ? fmtMoney(plan.price) : '0 ₽'}</strong><span>${plan.price ? '/ мес' : 'на 14 дней'}</span></div>
        <p class="plan-note">${esc(plan.description || '')}</p>
        <ul class="plan-features">${(plan.features || []).map((feature) => `<li>${esc(feature)}</li>`).join('')}</ul>
        ${button}
      </div>`;
  }).join('');
  const payments = (b.payments || []).length
    ? `<div class="table-wrap"><table><thead><tr><th>Дата</th><th>Тариф</th><th>Сумма</th><th>Провайдер</th><th>Статус</th></tr></thead><tbody>${b.payments.map((p) => `<tr><td>${fmtDate(p.createdAt)}</td><td>${esc(planName(p.plan))}</td><td>${fmtMoney(p.amount)}</td><td>${esc(p.provider)}</td><td><span class="badge ${p.status === 'succeeded' ? 'badge-published' : p.status === 'pending' ? 'badge-queued' : 'badge-failed'}">${esc(paymentStatusLabel(p.status))}</span></td></tr>`).join('')}</tbody></table></div>`
    : '<p class="panel-sub">Платежей пока нет.</p>';
  const pending = b.pendingPayment
    ? `<div class="panel panel-warning">
        <div class="panel-head">
          <div><h2>Оплата не завершена</h2><p>Платёж на тариф «${esc(planName(b.pendingPayment.plan))}» ждёт подтверждения.</p></div>
          <a class="btn btn-primary" href="${esc(b.pendingPayment.paymentUrl || b.pendingPayment.confirmationUrl || '#')}">Продолжить оплату</a>
        </div>
      </div>`
    : '';
  el.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <div><h2>Текущий тариф: ${esc(b.plan.name)}</h2><p>Период до ${fmtDate(b.subscription.currentPeriodEnd)}${b.subscription.expired ? ' · период закончился' : ''}</p></div>
        <span class="badge ${b.subscription.active ? 'badge-published' : 'badge-failed'}">${b.subscription.active ? 'Активен' : 'Истёк'}</span>
      </div>
      <div class="usage-bars">
        ${usageRow('Генерации', usage.generationsUsed, usage.generationsLimit)}
        ${usageRow('Публикации', usage.publicationsUsed, usage.publicationsLimit)}
        ${usageRow('Товары', usage.productsUsed, usage.productsLimit)}
      </div>
    </div>
    ${pending}
    <div class="billing-grid">${plans}</div>
    <p class="panel-sub">${esc(providerNote)}</p>
    <div class="panel">
      <div class="panel-head"><div><h2>История платежей</h2><p>Тестовые и реальные оплаты</p></div></div>
      ${payments}
    </div>`;
}

async function checkout(planId) {
  try {
    const data = await api('/api/billing/checkout', { method: 'POST', body: { planId } });
    const payment = data.payment;
    const url = payment.paymentUrl || payment.confirmationUrl;
    if (url) {
      window.location.href = url;
    } else if (payment.provider === 'mock') {
      openMockPayment(payment);
    } else {
      toast('Платёж создан, но ссылка на оплату не получена.', 'error');
    }
  } catch (error) {
    toast(error.message, 'error');
  }
}

function openMockPayment(payment) {
  openModal(`
    <h2 class="modal-title">Тестовый платёж</h2>
    <p class="modal-sub">Это MVP-режим: реальные деньги не списываются. Нажмите кнопку, чтобы имитировать успешную оплату.</p>
    <div class="result-stack">
      <div class="result-block"><h3>Тариф</h3><p>${esc(payment.plan)}</p></div>
      <div class="result-block"><h3>Сумма</h3><p><strong>${fmtMoney(payment.amount)}</strong></p></div>
      <div class="result-block"><h3>Платёж</h3><p class="mono">${esc(payment.providerPaymentId || payment.id)}</p></div>
      <button class="btn btn-primary btn-block" type="button" data-action="mock-complete" data-payment="${payment.id}">Подтвердить тестовую оплату</button>
    </div>`);
}

async function completeMockPayment(paymentId) {
  try {
    const data = await api('/api/billing/mock/complete', { method: 'POST', body: { paymentId } });
    state.billing = data.billing;
    closeModal();
    await loadMe();
    renderBilling();
    toast('Тестовая оплата прошла. Тариф активирован.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

/* ---------- Support ---------- */

async function loadSupport() {
  try {
    const [faq, tickets] = await Promise.all([api('/api/support/faq'), api('/api/support/tickets')]);
    state.faq = faq.items || [];
    state.tickets = tickets.items || [];
    if (state.currentTicket?.ticket?.id) {
      try {
        state.currentTicket = await api(`/api/support/tickets/${state.currentTicket.ticket.id}`);
      } catch {
        state.currentTicket = null;
      }
    }
    renderSupport();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function renderSupport() {
  const el = $('#support-content');
  const faq = state.faq.map((item) => `<details class="faq-item"><summary>${esc(item.question)}</summary><p>${esc(item.answer)}</p></details>`).join('');
  const tickets = state.tickets.map((ticket) => `
    <button type="button" class="ticket-item ${state.currentTicket?.ticket?.id === ticket.id ? 'active' : ''}" data-action="ticket-open" data-id="${ticket.id}">
      <div class="ticket-main">
        <p class="ticket-subject">${esc(ticket.subject)}</p>
        <div class="ticket-meta"><span class="badge ${ticket.status === 'closed' ? 'badge-draft' : ticket.status === 'pending' ? 'badge-queued' : 'badge-card'}">${esc(ticketStatusLabel(ticket.status))}</span><span>${fmtDate(ticket.updatedAt)}</span><span>${ticket.messagesCount} сообщ.</span></div>
      </div>
    </button>`).join('');
  let right;
  if (state.currentTicket?.ticket) {
    const t = state.currentTicket;
    const messages = (t.messages || []).map((message) => `
      <div class="message ${message.role === 'admin' ? 'message-admin' : 'message-user'}">
        <span class="message-meta">${message.role === 'admin' ? 'Поддержка' : 'Вы'} · ${fmtDate(message.created_at)}</span>
        <div class="pre-line">${esc(message.body)}</div>
      </div>`).join('');
    const closed = t.ticket.status === 'closed';
    right = `
      <div class="panel">
        <div class="panel-head"><div><h2>${esc(t.ticket.subject)}</h2><p>Обращение #${t.ticket.id} · ${esc(ticketStatusLabel(t.ticket.status))}</p></div><button class="btn btn-sm btn-ghost" type="button" data-action="ticket-new">Новое обращение</button></div>
        <div class="ticket-thread">${messages}</div>
        ${closed ? '<p class="panel-sub" style="margin-top:12px">Обращение закрыто. Создайте новое, если вопрос остался.</p>' : `<form id="ticket-reply-form" class="ticket-form"><label class="field">Ответ<textarea id="ticket-reply-text" rows="3" required placeholder="Напишите сообщение..."></textarea></label><button class="btn btn-primary" type="submit">Отправить</button></form>`}
      </div>`;
  } else {
    right = `
      <div class="panel">
        <div class="panel-head"><div><h2>Новое обращение</h2><p>Опишите вопрос — ответим в этом чате.</p></div></div>
        <form id="ticket-new-form" class="ticket-form">
          <label class="field">Тема<input id="ticket-subject" required placeholder="Например, не подключается API-ключ"></label>
          <label class="field">Сообщение<textarea id="ticket-message" rows="5" required placeholder="Что случилось?"></textarea></label>
          <button class="btn btn-primary" type="submit">Отправить в поддержку</button>
        </form>
      </div>`;
  }
  el.innerHTML = `
    <div class="workspace">
      <div class="result-stack">
        <div class="panel">
          <div class="panel-head"><div><h2>Частые вопросы</h2><p>Коротко о подключении, публикации и лимитах</p></div></div>
          <div class="faq-list">${faq || '<p class="panel-sub">FAQ пока не заполнен.</p>'}</div>
        </div>
        <div class="panel">
          <div class="panel-head"><div><h2>Мои обращения</h2><p>История переписки с поддержкой</p></div></div>
          <div class="ticket-list">${tickets || '<p class="panel-sub">Обращений пока нет.</p>'}</div>
        </div>
      </div>
      ${right}
    </div>`;
}

async function openTicket(id) {
  try {
    state.currentTicket = await api(`/api/support/tickets/${id}`);
    renderSupport();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function handleTicketNew(event) {
  event.preventDefault();
  const subject = $('#ticket-subject')?.value || '';
  const message = $('#ticket-message')?.value || '';
  try {
    state.currentTicket = await api('/api/support/tickets', { method: 'POST', body: { subject, message } });
    const tickets = await api('/api/support/tickets');
    state.tickets = tickets.items || [];
    renderSupport();
    toast('Обращение создано.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function handleTicketReply(event) {
  event.preventDefault();
  const id = state.currentTicket?.ticket?.id;
  if (!id) return;
  const message = $('#ticket-reply-text')?.value || '';
  try {
    state.currentTicket = await api(`/api/support/tickets/${id}/messages`, { method: 'POST', body: { message } });
    const tickets = await api('/api/support/tickets');
    state.tickets = tickets.items || [];
    renderSupport();
    toast('Сообщение отправлено.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

/* ---------- Settings ---------- */

function renderSettings() {
  const el = $('#settings-content');
  const u = state.user || {};
  const c = state.connection;
  el.innerHTML = `
    <div class="workspace">
      <div class="result-stack">
        <form id="settings-profile-form" class="panel form">
          <div class="panel-head"><div><h2>Профиль</h2><p>Имя и тон по умолчанию для генераций</p></div></div>
          <label class="field">Имя<input id="settings-name" value="${esc(u.name || '')}" required></label>
          <label class="field">Тон по умолчанию<select id="settings-tone">${['Продающий', 'Экспертный', 'Дружелюбный', 'Премиальный'].map((tone) => `<option ${tone === (u.defaultTone || 'Продающий') ? 'selected' : ''}>${tone}</option>`).join('')}</select></label>
          <label class="field">Подпись для ответов на отзывы <span class="hint">необязательно</span><input id="settings-signature" value="${esc(u.signature || '')}" placeholder="Например, команда бренда"></label>
          <button class="btn btn-primary" type="submit">Сохранить профиль</button>
        </form>
        <form id="settings-password-form" class="panel form">
          <div class="panel-head"><div><h2>Пароль</h2><p>После смены пароля другие сессии завершатся</p></div></div>
          <label class="field">Текущий пароль<input id="settings-current-password" type="password" autocomplete="current-password" required></label>
          <label class="field">Новый пароль<input id="settings-new-password" type="password" autocomplete="new-password" required minlength="8"></label>
          <button class="btn btn-ghost" type="submit">Сменить пароль</button>
        </form>
      </div>
      <div class="result-stack">
        <div class="panel">
          <div class="panel-head"><div><h2>Подключение Wildberries</h2><p>Статус и управление</p></div></div>
          ${c ? `
            <div class="result-stack">
              <div class="connection-info"><span class="connection-dot ${c.mode === 'demo' ? 'demo' : ''}"></span><strong>${esc(c.title || 'Wildberries')}</strong><span class="muted">${c.mode === 'demo' ? 'Демо-режим' : `Ключ ${esc(c.keyHint || '')}`}</span></div>
              <p class="panel-sub">Последняя синхронизация: ${c.lastSyncAt ? fmtDate(c.lastSyncAt) : 'ещё не было'}</p>
              <div class="panel-actions">
                <button class="btn btn-sm btn-primary" type="button" data-action="wb-sync">Синхронизировать</button>
                <button class="btn btn-sm btn-danger" type="button" data-action="wb-disconnect">Отключить</button>
              </div>
            </div>` : `
            <p class="panel-sub">Wildberries не подключён.</p>
            <button class="btn btn-primary" type="button" data-action="go-products">Перейти к подключению</button>`}
        </div>
        <div class="panel">
          <div class="panel-head"><div><h2>Аккаунт</h2><p>Данные учётной записи</p></div></div>
          <div class="result-stack">
            <div class="result-block"><h3>Почта</h3><p>${esc(u.email || '')}</p></div>
            <div class="result-block"><h3>Тариф</h3><p>${esc(state.plan?.name || '—')}${state.subscription?.currentPeriodEnd ? ` · до ${fmtDate(state.subscription.currentPeriodEnd)}` : ''}</p></div>
            <div class="result-block"><h3>Регистрация</h3><p>${fmtDateOnly(u.createdAt)}</p></div>
          </div>
        </div>
      </div>
    </div>`;
}

async function handleProfileSubmit(event) {
  event.preventDefault();
  try {
    await api('/api/settings', {
      method: 'PATCH',
      body: {
        name: $('#settings-name')?.value || '',
        defaultTone: $('#settings-tone')?.value || 'Продающий',
        signature: $('#settings-signature')?.value || '',
      },
    });
    await loadMe();
    renderSettings();
    toast('Профиль сохранён.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function handlePasswordSubmit(event) {
  event.preventDefault();
  try {
    await api('/api/change-password', {
      method: 'POST',
      body: {
        currentPassword: $('#settings-current-password')?.value || '',
        newPassword: $('#settings-new-password')?.value || '',
      },
    });
    renderSettings();
    toast('Пароль изменён.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

/* ---------- Admin ---------- */

async function loadAdmin() {
  try {
    const data = await api('/api/admin/overview');
    state.admin = data;
    renderAdmin();
  } catch (error) {
    toast(error.message, 'error');
  }
}

function renderAdmin() {
  const el = $('#admin-content');
  const a = state.admin;
  if (!a) { el.innerHTML = '<div class="loading-row"><span class="spinner"></span> Загружаем админ-панель…</div>'; return; }
  const stats = a.stats || {};
  const users = (a.users || []).map((u) => `<tr><td>${esc(u.email)}</td><td>${esc(u.name)}</td><td>${esc(planName(u.sub_plan || u.plan))} / ${esc(subStatusLabel(u.sub_status))}</td><td>${u.products_count}</td><td>${u.generations_count}</td><td>${u.publications_count}</td><td>${fmtDate(u.created_at)}</td></tr>`).join('');
  const failed = (a.failedPublications || []).map((p) => `<tr><td>#${p.id}</td><td>${esc(p.email)}</td><td>${esc(p.product_title)} <span class="mono">${esc(p.external_id)}</span></td><td><span class="badge badge-failed">${esc(pubLabel(p.status))}</span></td><td>${esc(p.error || '')}</td><td><button class="btn btn-sm btn-primary" type="button" data-action="admin-retry-publication" data-id="${p.id}">Повторить</button></td></tr>`).join('');
  const tickets = (a.tickets || []).map((t) => `<tr><td>#${t.id}</td><td>${esc(t.email)}</td><td>${esc(t.subject)}</td><td><span class="badge ${t.status === 'closed' ? 'badge-draft' : t.status === 'pending' ? 'badge-queued' : 'badge-card'}">${esc(ticketStatusLabel(t.status))}</span></td><td>${t.messages_count}</td><td>${fmtDate(t.updated_at)}</td><td><button class="btn btn-sm btn-ghost" type="button" data-action="admin-ticket-open" data-id="${t.id}">Открыть</button></td></tr>`).join('');
  const payments = (a.payments || []).map((p) => `<tr><td>#${p.id}</td><td>${esc(p.email)}</td><td>${esc(planName(p.plan))}</td><td>${fmtMoney(p.amount)}</td><td>${esc(p.provider)}</td><td>${esc(paymentStatusLabel(p.status))}</td><td>${fmtDate(p.created_at)}</td></tr>`).join('');
  const audit = (a.audit || []).map((row) => `<tr><td>${fmtDate(row.created_at)}</td><td>${esc(row.email || '—')}</td><td>${esc(row.action)}</td><td>${esc(row.entity_type || '')} ${esc(row.entity_id || '')}</td><td class="mono">${esc(JSON.stringify(row.meta || {}))}</td></tr>`).join('');
  el.innerHTML = `
    <div class="admin-grid">
      <div class="stat-card"><span class="stat-label">Пользователей</span><span class="stat-value">${stats.users ?? 0}</span></div>
      <div class="stat-card"><span class="stat-label">Активных подписок</span><span class="stat-value good">${stats.activeSubscriptions ?? 0}</span></div>
      <div class="stat-card"><span class="stat-label">Платежей</span><span class="stat-value">${stats.payments ?? 0}</span></div>
      <div class="stat-card"><span class="stat-label">Публикаций</span><span class="stat-value">${Object.values(stats.publicationsByStatus || {}).reduce((sum, n) => sum + n, 0)}</span></div>
    </div>
    <div class="panel admin-section">
      <h2>Пользователи</h2>
      <div class="table-wrap"><table class="admin-table"><thead><tr><th>Почта</th><th>Имя</th><th>Тариф</th><th>Товары</th><th>Генерации</th><th>Публикации</th><th>Создан</th></tr></thead><tbody>${users || '<tr><td colspan="7">Пользователей нет.</td></tr>'}</tbody></table></div>
    </div>
    <div class="panel admin-section">
      <h2>Ошибки публикаций</h2>
      <div class="table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Пользователь</th><th>Товар</th><th>Статус</th><th>Ошибка</th><th></th></tr></thead><tbody>${failed || '<tr><td colspan="6">Ошибок нет.</td></tr>'}</tbody></table></div>
    </div>
    <div class="panel admin-section">
      <h2>Обращения</h2>
      <div class="table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Пользователь</th><th>Тема</th><th>Статус</th><th>Сообщений</th><th>Обновлено</th><th></th></tr></thead><tbody>${tickets || '<tr><td colspan="7">Обращений нет.</td></tr>'}</tbody></table></div>
    </div>
    <div class="panel admin-section">
      <h2>Платежи</h2>
      <div class="table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Пользователь</th><th>Тариф</th><th>Сумма</th><th>Провайдер</th><th>Статус</th><th>Создан</th></tr></thead><tbody>${payments || '<tr><td colspan="7">Платежей нет.</td></tr>'}</tbody></table></div>
    </div>
    <div class="panel admin-section">
      <h2>Аудит</h2>
      <div class="table-wrap"><table class="admin-table"><thead><tr><th>Время</th><th>Пользователь</th><th>Действие</th><th>Объект</th><th>Мета</th></tr></thead><tbody>${audit || '<tr><td colspan="5">Записей нет.</td></tr>'}</tbody></table></div>
    </div>`;
}

async function openAdminTicket(id) {
  try {
    const data = await api(`/api/admin/tickets/${id}`);
    const t = data.ticket;
    const messages = (data.messages || []).map((message) => `
      <div class="message ${message.role === 'admin' ? 'message-admin' : 'message-user'}">
        <span class="message-meta">${message.role === 'admin' ? 'Поддержка' : esc(t.userEmail || 'Пользователь')} · ${fmtDate(message.created_at)}</span>
        <div class="pre-line">${esc(message.body)}</div>
      </div>`).join('');
    openModal(`
      <h2 class="modal-title">${esc(t.subject)}</h2>
      <p class="modal-sub">Обращение #${t.id} · ${esc(t.userEmail || '')} · статус: ${esc(ticketStatusLabel(t.status))}</p>
      <div class="ticket-thread">${messages}</div>
      <form id="admin-ticket-reply-form" class="ticket-form" data-ticket-id="${t.id}">
        <label class="field">Ответ пользователю<textarea id="admin-ticket-reply-text" rows="3" required placeholder="Напишите ответ..."></textarea></label>
        <div class="panel-actions">
          <button class="btn btn-primary" type="submit">Отправить ответ</button>
          <button class="btn btn-ghost" type="button" data-action="admin-ticket-status" data-id="${t.id}" data-status="closed">Закрыть обращение</button>
          <button class="btn btn-ghost" type="button" data-action="admin-ticket-status" data-id="${t.id}" data-status="open">Вернуть в работу</button>
        </div>
      </form>`);
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function handleAdminTicketReply(event) {
  event.preventDefault();
  const form = event.target;
  const id = form.dataset.ticketId;
  const message = $('#admin-ticket-reply-text')?.value || '';
  try {
    await api(`/api/admin/tickets/${id}/messages`, { method: 'POST', body: { message } });
    toast('Ответ отправлен.', 'success');
    await openAdminTicket(Number(id));
    await loadAdmin();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function adminTicketStatus(id, status) {
  try {
    await api(`/api/admin/tickets/${id}`, { method: 'PATCH', body: { status } });
    toast('Статус обращения обновлён.', 'success');
    await openAdminTicket(id);
    await loadAdmin();
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function adminRetryPublication(id) {
  try {
    await api(`/api/admin/publications/${id}/retry`, { method: 'POST', body: {} });
    toast('Публикация поставлена в очередь.', 'success');
    await loadAdmin();
  } catch (error) {
    toast(error.message, 'error');
  }
}

/* ---------- Modal / clipboard ---------- */

function openModal(html) {
  $('#modal-body').innerHTML = html;
  $('#modal').hidden = false;
}

function closeModal() {
  $('#modal').hidden = true;
  $('#modal-body').innerHTML = '';
  state.modalResult = null;
}

async function copyText(text) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    toast('Скопировано в буфер обмена.', 'success');
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    document.body.appendChild(area);
    area.select();
    try { document.execCommand('copy'); toast('Скопировано в буфер обмена.', 'success'); }
    catch { toast('Не удалось скопировать. Выделите текст вручную.', 'error'); }
    area.remove();
  }
}

function downloadText(filename, text) {
  if (!text) return;
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/* ---------- Auth / init ---------- */

async function handleAuthSubmit(event) {
  event.preventDefault();
  const errorEl = $('#auth-error');
  errorEl.hidden = true;
  const email = ($('#auth-email')?.value || '').trim();
  const password = $('#auth-password')?.value || '';
  const name = ($('#auth-name')?.value || '').trim();
  const invite = ($('#auth-invite')?.value || '').trim();
  if (!email || !password) {
    errorEl.textContent = 'Заполните почту и пароль.';
    errorEl.hidden = false;
    return;
  }
  if (state.authMode === 'register' && !name) {
    errorEl.textContent = 'Укажите имя.';
    errorEl.hidden = false;
    return;
  }
  const btn = $('#auth-submit');
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span> Подождите…';
  try {
    const body = state.authMode === 'register' ? { email, password, name, invite } : { email, password };
    const data = await api(state.authMode === 'register' ? '/api/register' : '/api/login', { method: 'POST', body });
    applyMe(data);
    showCabinet();
    setView(state.pendingBillingView ? 'billing' : 'products');
    if (state.pendingMockPayment) {
      await handlePendingMockPayment();
    }
    if (state.pendingBillingSuccess) toast('Оплата прошла. Проверяем статус платежа.', 'success');
  } catch (error) {
    errorEl.textContent = error.message;
    errorEl.hidden = false;
  } finally {
    btn.disabled = false;
    btn.textContent = state.authMode === 'register' ? 'Создать аккаунт' : 'Войти';
  }
}

async function logout() {
  try { await api('/api/logout', { method: 'POST', body: {} }); } catch { /* ignore */ }
  state.user = null;
  state.connection = null;
  state.currentProduct = null;
  state.products = [];
  state.billing = null;
  state.admin = null;
  showAuth();
}

async function handlePendingMockPayment() {
  const paymentId = state.pendingMockPayment;
  state.pendingMockPayment = null;
  try {
    const data = await api('/api/billing');
    state.billing = data;
    const payment = (data.payments || []).find((p) => p.id === paymentId);
    if (payment && payment.status === 'pending') {
      setView('billing');
      openMockPayment(payment);
    }
  } catch { /* ignore */ }
}

function handleClick(event) {
  const authTab = event.target.closest('[data-auth-tab]');
  if (authTab) {
    setAuthMode(authTab.dataset.authTab);
    return;
  }
  const viewBtn = event.target.closest('[data-view]');
  if (viewBtn) {
    setView(viewBtn.dataset.view);
    return;
  }
  if (event.target.closest('[data-close-modal]')) {
    closeModal();
    return;
  }
  const filterBtn = event.target.closest('[data-filter]');
  if (filterBtn) {
    state.productFilter = filterBtn.dataset.filter;
    loadProducts();
    return;
  }
  const historyFilter = event.target.closest('[data-history-filter]');
  if (historyFilter) {
    state.historyFilter = historyFilter.dataset.historyFilter;
    renderHistory();
    return;
  }
  const actionEl = event.target.closest('[data-action]');
  if (!actionEl) return;
  const action = actionEl.dataset.action;
  const id = actionEl.dataset.id ? Number(actionEl.dataset.id) : null;
  switch (action) {
    case 'wb-connect-live': connectWB('live'); break;
    case 'wb-connect-demo': connectWB('demo'); break;
    case 'wb-sync': syncWB(); break;
    case 'wb-disconnect': disconnectWB(); break;
    case 'product-open': openProduct(id); break;
    case 'products-back':
      state.currentProduct = null;
      state.versionDraft = null;
      stopPolling();
      renderProducts();
      loadProducts();
      break;
    case 'generate-version': generateVersion(); break;
    case 'save-version': saveVersion(); break;
    case 'publish-version': publishVersion(); break;
    case 'select-version':
      state.selectedVersionId = id;
      state.versionDraft = null;
      renderProducts();
      break;
    case 'retry-publication': retryPublication(id); break;
    case 'verify-publication': verifyPublication(id); break;
    case 'copy-card-all': copyText(cardToText(state.manualCardResult)); break;
    case 'download-card': downloadText('card.txt', cardToText(state.manualCardResult)); break;
    case 'copy-review-all': copyText(reviewToText(state.manualReviewResult)); break;
    case 'download-review': downloadText('review.txt', reviewToText(state.manualReviewResult)); break;
    case 'copy-modal':
      if (state.modalResult) copyText(state.modalResult.type === 'card' ? cardToText(state.modalResult.result) : reviewToText(state.modalResult.result));
      break;
    case 'download-modal':
      if (state.modalResult) downloadText(state.modalResult.type === 'card' ? 'card.txt' : 'review.txt', state.modalResult.type === 'card' ? cardToText(state.modalResult.result) : reviewToText(state.modalResult.result));
      break;
    case 'history-open': openHistoryItem(id); break;
    case 'history-delete': deleteHistoryItem(id); break;
    case 'history-refresh': loadHistory(); break;
    case 'checkout': checkout(actionEl.dataset.plan); break;
    case 'mock-complete': completeMockPayment(Number(actionEl.dataset.payment)); break;
    case 'ticket-new':
      state.currentTicket = null;
      renderSupport();
      break;
    case 'ticket-open': openTicket(id); break;
    case 'go-products': setView('products'); break;
    case 'admin-retry-publication': adminRetryPublication(id); break;
    case 'admin-ticket-open': openAdminTicket(id); break;
    case 'admin-ticket-status': adminTicketStatus(id, actionEl.dataset.status); break;
    default: break;
  }
}

function handleSubmit(event) {
  const form = event.target;
  if (form.id === 'auth-form') handleAuthSubmit(event);
  else if (form.id === 'card-form') handleCardSubmit(event);
  else if (form.id === 'review-form') handleReviewSubmit(event);
  else if (form.id === 'settings-profile-form') handleProfileSubmit(event);
  else if (form.id === 'settings-password-form') handlePasswordSubmit(event);
  else if (form.id === 'ticket-new-form') handleTicketNew(event);
  else if (form.id === 'ticket-reply-form') handleTicketReply(event);
  else if (form.id === 'admin-ticket-reply-form') handleAdminTicketReply(event);
}

function handleInput(event) {
  if (event.target.id === 'products-search') {
    state.productQuery = event.target.value;
    clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(() => loadProducts(), 300);
  }
}

document.addEventListener('click', handleClick);
document.addEventListener('submit', handleSubmit);
document.addEventListener('input', handleInput);
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !$('#modal').hidden) closeModal();
});
$('#logout-btn').addEventListener('click', logout);

async function init() {
  try {
    state.config = await api('/api/config');
  } catch { /* defaults */ }
  const params = new URLSearchParams(window.location.search);
  if (params.get('mock_payment')) state.pendingMockPayment = Number(params.get('mock_payment'));
  const billingParam = params.get('billing');
  if (billingParam) state.pendingBillingView = true;
  if (billingParam === 'success') state.pendingBillingSuccess = true;
  setAuthMode('login');
  try {
    const data = await api('/api/session');
    if (!data.authenticated) {
      showAuth();
      return;
    }
    applyMe(data);
    showCabinet();
    setView(state.pendingBillingView ? 'billing' : 'products');
    if (state.pendingMockPayment) await handlePendingMockPayment();
    if (state.pendingBillingSuccess) toast('Оплата прошла. Проверяем статус платежа.', 'success');
  } catch {
    showAuth();
  }
}

init();
