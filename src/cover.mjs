import fs from 'node:fs';
import path from 'node:path';
import sharp from 'sharp';
import { ROOT, loadConfig, loadArticles, escapeHtml } from './lib.mjs';

const config = loadConfig();

function wrapTitle(title, maxChars = 26, maxLines = 3) {
  const words = String(title).split(/\s+/);
  const lines = [];
  let line = '';
  for (const word of words) {
    if ((line + ' ' + word).trim().length <= maxChars) line = (line + ' ' + word).trim();
    else {
      if (line) lines.push(line);
      line = word;
    }
  }
  if (line) lines.push(line);
  if (lines.length > maxLines) {
    const kept = lines.slice(0, maxLines);
    kept[maxLines - 1] = kept[maxLines - 1].replace(/\s+\S*$/, '') + '…';
    return kept;
  }
  return lines;
}

function coverSvg({ title, category, brand }) {
  const lines = wrapTitle(title);
  const titleSize = lines.length >= 3 ? 52 : 62;
  const startY = 310 - (lines.length - 1) * (titleSize * 0.58);
  const tspans = lines.map((line, index) => '<tspan x="80" dy="' + (index === 0 ? 0 : titleSize * 1.15) + '">' + escapeHtml(line) + '</tspan>').join('');
  const chipWidth = Math.max(160, category.length * 15 + 48);
  const grid = [];
  for (let i = 0; i < 13; i++) grid.push('<line x1="' + (i * 100) + '" y1="0" x2="' + (i * 100) + '" y2="630"/>');
  for (let i = 0; i < 8; i++) grid.push('<line x1="0" y1="' + (i * 90) + '" x2="1200" y2="' + (i * 90) + '"/>');
  return '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">' +
    '<defs>' +
    '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0b1220"/><stop offset="0.55" stop-color="#111827"/><stop offset="1" stop-color="#1e1b4b"/></linearGradient>' +
    '<radialGradient id="glow1" cx="0.85" cy="0.15" r="0.55"><stop offset="0" stop-color="#22d3ee" stop-opacity="0.35"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></radialGradient>' +
    '<radialGradient id="glow2" cx="0.1" cy="0.95" r="0.5"><stop offset="0" stop-color="#7c3aed" stop-opacity="0.35"/><stop offset="1" stop-color="#7c3aed" stop-opacity="0"/></radialGradient>' +
    '</defs>' +
    '<rect width="1200" height="630" fill="url(#bg)"/>' +
    '<rect width="1200" height="630" fill="url(#glow1)"/>' +
    '<rect width="1200" height="630" fill="url(#glow2)"/>' +
    '<g opacity="0.12" stroke="#94a3b8" stroke-width="1">' + grid.join('') + '</g>' +
    '<rect x="80" y="84" width="' + chipWidth + '" height="44" rx="22" fill="#22d3ee" fill-opacity="0.14" stroke="#22d3ee" stroke-opacity="0.5"/>' +
    '<text x="104" y="113" font-family="DejaVu Sans, Arial, Helvetica, sans-serif" font-size="22" fill="#67e8f9">' + escapeHtml(category) + '</text>' +
    '<text x="80" y="' + startY + '" font-family="DejaVu Sans, Arial, Helvetica, sans-serif" font-size="' + titleSize + '" font-weight="700" fill="#f8fafc">' + tspans + '</text>' +
    '<text x="80" y="560" font-family="DejaVu Sans, Arial, Helvetica, sans-serif" font-size="28" fill="#94a3b8">' + escapeHtml(brand) + '</text>' +
    '<circle cx="1080" cy="540" r="10" fill="#22d3ee"/><circle cx="1110" cy="540" r="10" fill="#7c3aed"/><circle cx="1140" cy="540" r="10" fill="#f472b6"/>' +
    '</svg>';
}

async function makeCover({ title, category, output }) {
  const svg = coverSvg({ title, category, brand: config.name });
  fs.mkdirSync(path.dirname(output), { recursive: true });
  await sharp(Buffer.from(svg)).png().toFile(output);
}

const args = process.argv.slice(2);
if (args.includes('--og')) {
  const output = path.join(ROOT, 'public/og.png');
  await makeCover({ title: config.tagline, category: config.name, output });
  console.log('OG image: ' + output);
} else if (args.includes('--all')) {
  const force = args.includes('--force');
  for (const article of loadArticles({ includeDrafts: true })) {
    const output = path.join(ROOT, 'public/images', article.slug + '.png');
    if (fs.existsSync(output) && !force) {
      console.log('Skip (exists): ' + article.slug);
      continue;
    }
    await makeCover({ title: article.title, category: article.category, output });
    console.log('Cover: ' + article.slug);
  }
} else {
  const index = args.indexOf('--slug');
  const slug = index >= 0 ? args[index + 1] : null;
  if (!slug) {
    console.error('Usage: node src/cover.mjs --slug <slug> | --all | --og [--force]');
    process.exit(1);
  }
  const article = loadArticles({ includeDrafts: true }).find((item) => item.slug === slug);
  if (!article) {
    console.error('Article not found: ' + slug);
    process.exit(1);
  }
  const output = path.join(ROOT, 'public/images', slug + '.png');
  await makeCover({ title: article.title, category: article.category, output });
  console.log('Cover: ' + output);
}
