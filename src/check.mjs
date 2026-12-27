import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import {
  ROOT, loadConfig, loadArticles, loadPages, loadAffiliateLinks, loadProducts, loadTopics,
  categorySlug, tagSlug, wordCount
} from './lib.mjs';

export function runChecks() {
  const config = loadConfig();
  const allArticles = loadArticles({ includeDrafts: true });
  const published = allArticles.filter((a) => a.status === 'published');
  const pages = loadPages();
  const affiliate = loadAffiliateLinks();
  const products = loadProducts();
  const topics = loadTopics();
  const errors = [];
  const warnings = [];
  const err = (message) => errors.push(message);
  const warn = (message) => warnings.push(message);

  if (!config.url || !/^https?:\/\//.test(config.url)) err('site.config.json: url must start with http(s)://');
  if (config.appUrl && !/^https?:\/\//.test(config.appUrl)) err('site.config.json: appUrl must start with http(s)://');
  if (!config.name) err('site.config.json: name is required');
  if (!config.indexnowKey || !/^[a-zA-Z0-9-]{8,128}$/.test(config.indexnowKey)) err('site.config.json: indexnowKey must be 8-128 chars a-zA-Z0-9-');

  for (const [slug, link] of Object.entries(affiliate)) {
    if (!/^[a-z0-9-]+$/.test(slug)) err('affiliate-links.json: bad slug "' + slug + '"');
    if (!link.url || !/^https?:\/\//.test(link.url)) err('affiliate-links.json: ' + slug + ' has invalid url');
    if (!link.program) warn('affiliate-links.json: ' + slug + ' has no program name');
    if (link.status === 'placeholder') warn('affiliate-links.json: ' + slug + ' is still a placeholder — replace with your real affiliate link');
  }
  for (const [slug, product] of Object.entries(products)) {
    if (!product.title) err('products.json: ' + slug + ' has no title');
    if (!product.link || !affiliate[product.link]) err('products.json: ' + slug + ' references unknown affiliate link "' + product.link + '"');
  }

  const routes = new Set(['/', '/articles/', '/rss.xml', '/sitemap.xml', '/robots.txt', '/404.html']);
  for (const page of pages) routes.add('/' + page.slug + '/');
  for (const article of published) routes.add('/articles/' + article.slug + '/');
  for (const category of new Set(published.map((a) => categorySlug(a.category)))) routes.add('/category/' + category + '/');
  for (const tag of new Set(published.flatMap((a) => a.tags.map(tagSlug)))) routes.add('/tag/' + tag + '/');

  const slugs = new Map();
  const titles = new Map();
  const today = new Date().toISOString().slice(0, 10);

  for (const article of allArticles) {
    const label = article.file;
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(article.slug)) err(label + ': slug must be latin kebab-case, got "' + article.slug + '"');
    if (slugs.has(article.slug)) err(label + ': duplicate slug "' + article.slug + '" (also in ' + slugs.get(article.slug) + ')');
    slugs.set(article.slug, label);
    if (!article.title || article.title.length < 10) err(label + ': title is too short');
    if (article.title.length > 90) warn(label + ': title is ' + article.title.length + ' chars (recommended <= 70)');
    if (!article.description || article.description.length < 50) err(label + ': description must be at least 50 chars');
    if (article.description.length > 200) warn(label + ': description is ' + article.description.length + ' chars (recommended <= 160)');
    if (!['draft', 'published'].includes(article.status)) err(label + ': status must be draft or published');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(article.publishedAt)) err(label + ': publishedAt must be YYYY-MM-DD');
    if (article.updatedAt && !/^\d{4}-\d{2}-\d{2}$/.test(article.updatedAt)) err(label + ': updatedAt must be YYYY-MM-DD');
    if (article.updatedAt && article.publishedAt && article.updatedAt < article.publishedAt) err(label + ': updatedAt is earlier than publishedAt');
    if (article.publishedAt && article.publishedAt > today) warn(label + ': publishedAt is in the future');
    if (!article.category) err(label + ': category is required');
    if (titles.has(article.title)) warn(label + ': duplicate title (also in ' + titles.get(article.title) + ')');
    titles.set(article.title, label);

    if (article.image) {
      if (!/^https?:\/\//.test(article.image)) {
        const imagePath = path.join(ROOT, 'public', article.image.replace(/^\//, ''));
        if (!fs.existsSync(imagePath)) err(label + ': image not found: public' + article.image);
      }
    } else if (article.status === 'published') {
      warn(label + ': no image — default OG image will be used');
    }

    if (article.status === 'published') {
      const words = wordCount(article.content);
      if (words < 600) warn(label + ': only ' + words + ' words (recommended 1200+)');
      if (/lorem ipsum|TODO|FIXME|\[вставьте|заглушка/i.test(article.content)) err(label + ': placeholder text found in content');
    }

    const linkRe = /\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g;
    let match;
    while ((match = linkRe.exec(article.content))) {
      const href = match[2];
      if (href.startsWith('aff:')) {
        const key = href.slice(4);
        if (!affiliate[key]) err(label + ': unknown affiliate link "' + key + '"');
        if (!article.affiliate) warn(label + ': uses aff:' + key + ' but frontmatter affiliate is not true');
      } else if (href.startsWith('/') && !href.startsWith('//')) {
        const clean = href.split('#')[0].split('?')[0];
        if (!routes.has(clean)) err(label + ': internal link points to unknown route "' + href + '"');
      }
    }

    const productRe = /\{\{product:([a-z0-9-]+)\}\}/g;
    while ((match = productRe.exec(article.content))) {
      if (!products[match[1]]) err(label + ': unknown product "' + match[1] + '"');
    }

    const imageRe = /!\[([^\]]*)\]\(([^)\s]+)\)/g;
    while ((match = imageRe.exec(article.content))) {
      if (!match[1].trim()) warn(label + ': image without alt text: ' + match[2]);
      if (match[2].startsWith('/') && !match[2].startsWith('//')) {
        const imagePath = path.join(ROOT, 'public', match[2].replace(/^\//, ''));
        if (!fs.existsSync(imagePath)) err(label + ': markdown image not found: public' + match[2]);
      }
    }
  }

  const validStatuses = new Set(['queued', 'in_progress', 'published', 'rejected']);
  const topicIds = new Set();
  for (const topic of topics.topics || []) {
    if (!topic.id) err('topics.json: topic without id');
    if (topicIds.has(topic.id)) err('topics.json: duplicate topic id "' + topic.id + '"');
    topicIds.add(topic.id);
    if (!validStatuses.has(topic.status)) err('topics.json: ' + topic.id + ' has invalid status "' + topic.status + '"');
    if (topic.status === 'published' && topic.articleSlug && !slugs.has(topic.articleSlug)) err('topics.json: ' + topic.id + ' references missing article "' + topic.articleSlug + '"');
  }

  return {
    errors,
    warnings,
    stats: {
      articles: allArticles.length,
      published: published.length,
      drafts: allArticles.length - published.length,
      pages: pages.length,
      affiliateLinks: Object.keys(affiliate).length,
      placeholders: Object.values(affiliate).filter((link) => link.status === 'placeholder').length,
      topics: (topics.topics || []).length
    }
  };
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isMain) {
  const { errors, warnings, stats } = runChecks();
  console.log('Articles: ' + stats.published + ' published, ' + stats.drafts + ' drafts; pages: ' + stats.pages + '; affiliate links: ' + stats.affiliateLinks + ' (' + stats.placeholders + ' placeholders); topics: ' + stats.topics);
  for (const warning of warnings) console.log('⚠ ' + warning);
  for (const error of errors) console.log('✗ ' + error);
  if (errors.length) {
    console.error('\nCheck failed: ' + errors.length + ' error(s), ' + warnings.length + ' warning(s)');
    process.exit(1);
  }
  console.log('\nCheck passed: 0 errors, ' + warnings.length + ' warning(s)');
}
