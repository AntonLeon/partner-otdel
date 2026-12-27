import fs from 'node:fs';
import path from 'node:path';
import { marked } from 'marked';
import {
  ROOT, loadConfig, loadArticles, loadPages, loadAffiliateLinks, loadProducts,
  withBase, absoluteUrl, escapeHtml, slugify, categorySlug, tagSlug
} from './lib.mjs';
import * as tpl from './templates.mjs';

marked.setOptions({ gfm: true, breaks: false });

const config = loadConfig();
const articles = loadArticles();
const pages = loadPages();
const affiliate = loadAffiliateLinks();
const products = loadProducts();
const dist = path.join(ROOT, 'dist');
const today = new Date().toISOString().slice(0, 10);

function write(rel, content) {
  const file = path.join(dist, rel);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content);
}

function escapeXml(value = '') {
  return String(value).replace(/[<>&'"]/g, (ch) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&apos;', '"': '&quot;' }[ch]));
}

function renderProduct(slug) {
  const product = products[slug];
  if (!product) throw new Error('Unknown product: ' + slug);
  const link = affiliate[product.link];
  if (!link) throw new Error('Unknown affiliate link for product ' + slug + ': ' + product.link);
  const img = product.image
    ? '<div class="product-media"><img src="' + escapeHtml(withBase(config, product.image)) + '" alt="' + escapeHtml(product.title) + '" loading="lazy" decoding="async"></div>'
    : '';
  const pros = (product.pros || []).map((item) => '<li>' + escapeHtml(item) + '</li>').join('');
  const cons = (product.cons || []).map((item) => '<li>' + escapeHtml(item) + '</li>').join('');
  const lists = pros || cons
    ? '<div class="product-lists">' + (pros ? '<div><strong>Плюсы</strong><ul>' + pros + '</ul></div>' : '') + (cons ? '<div><strong>Минусы</strong><ul>' + cons + '</ul></div>' : '') + '</div>'
    : '';
  return '<div class="product-card">' + img + '<div class="product-body">' +
    '<div class="product-head"><h3>' + escapeHtml(product.title) + '</h3>' + (product.rating ? '<span class="rating">★ ' + escapeHtml(product.rating) + '</span>' : '') + '</div>' +
    '<p>' + escapeHtml(product.description || '') + '</p>' +
    (product.price ? '<p class="product-price">' + escapeHtml(product.price) + '</p>' : '') +
    lists +
    '<a class="btn" href="' + escapeHtml(link.url) + '" target="_blank" rel="sponsored nofollow noopener" data-aff="' + escapeHtml(product.link) + '">' + escapeHtml(product.cta || 'Перейти на сайт') + '</a>' +
    '</div></div>';
}

function renderMarkdown(markdown) {
  const source = markdown.replace(/\{\{product:([a-z0-9-]+)\}\}/g, (_, slug) => '\n\n<div class="product-slot" data-product="' + slug + '"></div>\n\n');
  let html = marked.parse(source);

  html = html.replace(/<a href="aff:([a-z0-9-]+)"([^>]*)>/g, (_, slug, rest) => {
    const link = affiliate[slug];
    if (!link) throw new Error('Unknown affiliate link: ' + slug);
    return '<a href="' + escapeHtml(link.url) + '" target="_blank" rel="sponsored nofollow noopener" data-aff="' + escapeHtml(slug) + '"' + rest + '>';
  });

  html = html.replace(/href="\/(?!\/)([^"]*)"/g, (_, p) => 'href="' + escapeHtml(withBase(config, '/' + p)) + '"');
  html = html.replace(/<img /g, '<img loading="lazy" decoding="async" ');

  const toc = [];
  const used = new Map();
  html = html.replace(/<h([23])>(.*?)<\/h\1>/g, (_, level, inner) => {
    const text = inner.replace(/<[^>]+>/g, '').trim();
    let id = slugify(text) || 'section';
    const count = used.get(id) || 0;
    used.set(id, count + 1);
    if (count) id = id + '-' + (count + 1);
    toc.push({ level: Number(level), id, text });
    return '<h' + level + ' id="' + id + '">' + inner + '</h' + level + '>';
  });

  html = html.replace(/<p>\s*<div class="product-slot" data-product="([a-z0-9-]+)"><\/div>\s*<\/p>/g, (_, slug) => renderProduct(slug));
  html = html.replace(/<div class="product-slot" data-product="([a-z0-9-]+)"><\/div>/g, (_, slug) => renderProduct(slug));

  return { html, toc };
}

fs.rmSync(dist, { recursive: true, force: true });
fs.mkdirSync(dist, { recursive: true });
const publicDir = path.join(ROOT, 'public');
if (fs.existsSync(publicDir)) fs.cpSync(publicDir, dist, { recursive: true });
if (config.indexnowKey) write(config.indexnowKey + '.txt', config.indexnowKey);

const categoryMap = new Map();
const tagMap = new Map();
for (const article of articles) {
  const cSlug = categorySlug(article.category);
  if (!categoryMap.has(cSlug)) categoryMap.set(cSlug, { name: article.category, slug: cSlug, articles: [] });
  categoryMap.get(cSlug).articles.push(article);
  for (const tag of article.tags) {
    const tSlug = tagSlug(tag);
    if (!tagMap.has(tSlug)) tagMap.set(tSlug, { name: tag, slug: tSlug, articles: [] });
    tagMap.get(tSlug).articles.push(article);
  }
}
const categories = [...categoryMap.values()].sort((a, b) => b.articles.length - a.articles.length || a.name.localeCompare(b.name));
const tags = [...tagMap.values()].sort((a, b) => b.articles.length - a.articles.length || a.name.localeCompare(b.name));

write('index.html', tpl.homePage({ config, articles, categories }));
write('articles/index.html', tpl.articlesIndexPage({ config, articles }));

for (const article of articles) {
  const { html, toc } = renderMarkdown(article.content);
  const related = articles.filter((a) => a.slug !== article.slug && a.category === article.category).slice(0, 3);
  for (const a of articles) {
    if (related.length >= 3) break;
    if (a.slug !== article.slug && !related.includes(a)) related.push(a);
  }
  write('articles/' + article.slug + '/index.html', tpl.articlePage({ config, article, html, toc, related }));
}

for (const category of categories) {
  write('category/' + category.slug + '/index.html', tpl.listingPage({
    config,
    title: 'Рубрика: ' + category.name,
    description: 'Статьи в рубрике «' + category.name + '»: обзоры, сравнения и практические инструкции.',
    path: '/category/' + category.slug + '/',
    articles: category.articles,
    intro: 'Материалы рубрики «' + category.name + '».'
  }));
}

for (const tag of tags) {
  const noindex = tag.articles.length < 2;
  write('tag/' + tag.slug + '/index.html', tpl.listingPage({
    config,
    title: 'Тег: ' + tag.name,
    description: 'Статьи с тегом «' + tag.name + '».',
    path: '/tag/' + tag.slug + '/',
    articles: tag.articles,
    intro: 'Материалы с тегом «' + tag.name + '».',
    noindex
  }));
}

for (const page of pages) {
  const { html } = renderMarkdown(page.content);
  write(page.slug + '/index.html', tpl.staticPage({ config, page, html }));
}

write('404.html', tpl.notFoundPage({ config }));

const sitemapUrls = [];
sitemapUrls.push({ loc: absoluteUrl(config, '/'), lastmod: articles[0]?.updatedAt || today, changefreq: 'daily', priority: '1.0' });
sitemapUrls.push({ loc: absoluteUrl(config, '/articles/'), lastmod: articles[0]?.updatedAt || today, changefreq: 'daily', priority: '0.9' });
for (const article of articles) {
  sitemapUrls.push({ loc: absoluteUrl(config, '/articles/' + article.slug + '/'), lastmod: article.updatedAt || article.publishedAt, changefreq: 'weekly', priority: '0.8' });
}
for (const category of categories) {
  const lastmod = category.articles.map((a) => a.updatedAt || a.publishedAt).sort().pop() || today;
  sitemapUrls.push({ loc: absoluteUrl(config, '/category/' + category.slug + '/'), lastmod, changefreq: 'weekly', priority: '0.6' });
}
for (const tag of tags) {
  if (tag.articles.length < 2) continue;
  const lastmod = tag.articles.map((a) => a.updatedAt || a.publishedAt).sort().pop() || today;
  sitemapUrls.push({ loc: absoluteUrl(config, '/tag/' + tag.slug + '/'), lastmod, changefreq: 'weekly', priority: '0.4' });
}
for (const page of pages) {
  sitemapUrls.push({ loc: absoluteUrl(config, '/' + page.slug + '/'), lastmod: page.updatedAt || today, changefreq: 'monthly', priority: '0.3' });
}

const sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
  sitemapUrls.map((u) => '  <url>\n    <loc>' + escapeXml(u.loc) + '</loc>\n    <lastmod>' + escapeXml(u.lastmod) + '</lastmod>\n    <changefreq>' + u.changefreq + '</changefreq>\n    <priority>' + u.priority + '</priority>\n  </url>').join('\n') +
  '\n</urlset>\n';
write('sitemap.xml', sitemap);

const rssItems = articles.slice(0, 30).map((a) => {
  const link = absoluteUrl(config, '/articles/' + a.slug + '/');
  const pubDate = new Date((a.publishedAt || today) + 'T09:00:00+03:00').toUTCString();
  return '    <item>\n      <title>' + escapeXml(a.title) + '</title>\n      <link>' + escapeXml(link) + '</link>\n      <guid isPermaLink="true">' + escapeXml(link) + '</guid>\n      <pubDate>' + pubDate + '</pubDate>\n      <description>' + escapeXml(a.description) + '</description>\n      <category>' + escapeXml(a.category) + '</category>\n    </item>';
}).join('\n');
const rss = '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n  <channel>\n    <title>' + escapeXml(config.name) + '</title>\n    <link>' + escapeXml(absoluteUrl(config, '/')) + '</link>\n    <description>' + escapeXml(config.description) + '</description>\n    <language>ru</language>\n    <atom:link href="' + escapeXml(absoluteUrl(config, '/rss.xml')) + '" rel="self" type="application/rss+xml"/>\n' + rssItems + '\n  </channel>\n</rss>\n';
write('rss.xml', rss);

const host = new URL(config.url).host;
const robots = 'User-agent: *\nAllow: /\nDisallow: ' + withBase(config, '/404.html') + '\n\nSitemap: ' + absoluteUrl(config, '/sitemap.xml') + '\nHost: ' + host + '\n';
write('robots.txt', robots);

console.log('Built ' + articles.length + ' articles, ' + pages.length + ' pages, ' + categories.length + ' categories, ' + tags.length + ' tags');
console.log('Sitemap URLs: ' + sitemapUrls.length);
console.log('Output: ' + dist);
