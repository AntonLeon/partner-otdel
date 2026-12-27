import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import matter from 'gray-matter';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

export function readJson(rel, fallback = null) {
  const file = path.join(ROOT, rel);
  if (!fs.existsSync(file)) return fallback;
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

export function writeJson(rel, value) {
  const file = path.join(ROOT, rel);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(value, null, 2) + '\n');
}

export function loadConfig() {
  return readJson('site.config.json');
}

const TRANSLIT = {
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i', й: 'y',
  к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f',
  х: 'h', ц: 'c', ч: 'ch', ш: 'sh', щ: 'sch', ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya'
};

export function slugify(input = '') {
  return String(input)
    .toLowerCase()
    .split('')
    .map((ch) => TRANSLIT[ch] ?? ch)
    .join('')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

export function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));
}

export function toDateString(value) {
  if (!value) return '';
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  const match = String(value).trim().match(/^\d{4}-\d{2}-\d{2}/);
  return match ? match[0] : String(value).trim();
}

const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];

export function formatDateRu(value) {
  const s = toDateString(value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  const [y, m, d] = s.split('-').map(Number);
  return d + ' ' + MONTHS[m - 1] + ' ' + y;
}

export function stripMarkdown(text = '') {
  return String(text)
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/<[^>]+>/g, ' ')
    .replace(/[#>*_`~|]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function wordCount(text = '') {
  const plain = stripMarkdown(text);
  return plain ? plain.split(' ').filter(Boolean).length : 0;
}

export function readingTime(text = '') {
  return Math.max(1, Math.round(wordCount(text) / 180));
}

export function withBase(config, pathname = '/') {
  const base = (config.basePath || '').replace(/\/+$/, '');
  const p = pathname.startsWith('/') ? pathname : '/' + pathname;
  if (!base) return p;
  return p === '/' ? base + '/' : base + p;
}

export function absoluteUrl(config, pathname = '/') {
  const origin = (config.url || '').replace(/\/+$/, '');
  return origin + withBase(config, pathname);
}

export function loadArticles({ includeDrafts = false } = {}) {
  const dir = path.join(ROOT, 'content/articles');
  if (!fs.existsSync(dir)) return [];
  const articles = fs.readdirSync(dir)
    .filter((file) => file.endsWith('.md'))
    .map((file) => {
      const raw = fs.readFileSync(path.join(dir, file), 'utf8');
      const { data, content } = matter(raw);
      const slug = String(data.slug || file.replace(/\.md$/, '')).trim();
      const faq = (Array.isArray(data.faq) ? data.faq : [])
        .map((item) => ({ q: item.q ?? item.question ?? '', a: item.a ?? item.answer ?? '' }))
        .filter((item) => item.q && item.a);
      return {
        ...data,
        slug,
        file,
        content,
        title: String(data.title || slug),
        description: String(data.description || ''),
        category: String(data.category || 'Статьи'),
        tags: Array.isArray(data.tags) ? data.tags.map(String) : [],
        keywords: Array.isArray(data.keywords) ? data.keywords.map(String) : [],
        faq,
        publishedAt: toDateString(data.publishedAt),
        updatedAt: toDateString(data.updatedAt || data.publishedAt),
        status: String(data.status || 'draft'),
        image: String(data.image || ''),
        imageAlt: String(data.imageAlt || data.title || ''),
        author: String(data.author || 'Редакция'),
        featured: Boolean(data.featured),
        affiliate: Boolean(data.affiliate)
      };
    })
    .filter((article) => includeDrafts || article.status === 'published');
  return articles.sort((a, b) => (b.publishedAt || '').localeCompare(a.publishedAt || '') || a.title.localeCompare(b.title));
}

export function loadPages() {
  const dir = path.join(ROOT, 'content/pages');
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir)
    .filter((file) => file.endsWith('.md'))
    .map((file) => {
      const raw = fs.readFileSync(path.join(dir, file), 'utf8');
      const { data, content } = matter(raw);
      return {
        ...data,
        slug: String(data.slug || file.replace(/\.md$/, '')),
        title: String(data.title || file.replace(/\.md$/, '')),
        description: String(data.description || ''),
        updatedAt: toDateString(data.updatedAt || data.publishedAt),
        content
      };
    });
}

export function loadAffiliateLinks() {
  return readJson('data/affiliate-links.json', {});
}

export function loadProducts() {
  return readJson('data/products.json', {});
}

export function loadTopics() {
  return readJson('data/topics.json', { topics: [] });
}

export function categorySlug(name) {
  return slugify(name);
}

export function tagSlug(name) {
  return slugify(name);
}

export function resolveImageUrl(config, image) {
  if (!image) return absoluteUrl(config, '/og.png');
  if (/^https?:\/\//.test(image)) return image;
  return absoluteUrl(config, image);
}

export function resolveImageSrc(config, image) {
  if (!image) return '';
  if (/^https?:\/\//.test(image)) return image;
  return withBase(config, image);
}
