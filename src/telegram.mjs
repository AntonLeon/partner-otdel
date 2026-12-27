import fs from 'node:fs';
import path from 'node:path';
import { ROOT, loadConfig, loadArticles, readJson, writeJson, absoluteUrl, escapeHtml } from './lib.mjs';

function parseArgs(argv) {
  const args = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    const token = argv[i];
    if (token.startsWith('--')) {
      const key = token.slice(2);
      const next = argv[i + 1];
      if (next && !next.startsWith('--')) { args[key] = next; i++; }
      else args[key] = true;
    } else {
      args._.push(token);
    }
  }
  return args;
}

function fail(message) {
  console.error(message);
  process.exit(1);
}

function buildArticleMessage(article, config) {
  const url = absoluteUrl(config, '/articles/' + article.slug + '/');
  const titleHtml = '<b>' + escapeHtml(article.title) + '</b>';
  const linkHtml = '<a href="' + escapeHtml(url) + '">Читать статью →</a>';
  const overhead = titleHtml.length + linkHtml.length + 4;
  let description = article.description || '';
  while (description.length > 0 && overhead + escapeHtml(description + '…').length > 1024) {
    description = description.slice(0, -1);
  }
  if (description !== (article.description || '')) description += '…';
  const text = titleHtml + '\n\n' + escapeHtml(description) + '\n\n' + linkHtml;
  return { text, url };
}

async function callApi(method, payload, imagePath, token) {
  const url = 'https://api.telegram.org/bot' + token + '/' + method;
  let response;
  if (imagePath) {
    const form = new FormData();
    for (const [key, value] of Object.entries(payload)) form.append(key, String(value));
    const buffer = fs.readFileSync(imagePath);
    form.append('photo', new Blob([buffer]), path.basename(imagePath));
    response = await fetch(url, { method: 'POST', body: form });
  } else {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.ok) throw new Error('Telegram API error: ' + (data.description || response.status));
  return data.result;
}

const config = loadConfig();
const args = parseArgs(process.argv.slice(2));
const channel = args.channel || process.env.TELEGRAM_CHANNEL_ID || config.telegramChannel;
if (!channel) fail('Channel is not configured. Set TELEGRAM_CHANNEL_ID or telegramChannel in site.config.json.');

let method;
let payload;
let imagePath = null;
let meta = null;

if (args.article) {
  const article = loadArticles().find((item) => item.slug === args.article);
  if (!article) fail('Article not found: ' + args.article);
  const posted = readJson('data/telegram-posted.json', {});
  if (posted[article.slug] && !args.force) {
    console.log('Already posted: ' + article.slug + ' (' + posted[article.slug].date + '). Use --force to repost.');
    process.exit(0);
  }
  const { text, url } = buildArticleMessage(article, config);
  const localImage = article.image && !/^https?:\/\//.test(article.image)
    ? path.join(ROOT, 'public', article.image.replace(/^\//, ''))
    : null;
  if (localImage && fs.existsSync(localImage)) {
    method = 'sendPhoto';
    payload = { chat_id: channel, caption: text, parse_mode: 'HTML' };
    imagePath = localImage;
  } else if (article.image && /^https?:\/\//.test(article.image)) {
    method = 'sendPhoto';
    payload = { chat_id: channel, photo: article.image, caption: text, parse_mode: 'HTML' };
  } else {
    method = 'sendMessage';
    payload = { chat_id: channel, text, parse_mode: 'HTML' };
  }
  meta = { slug: article.slug, url };
} else if (args.text) {
  const textPath = path.resolve(ROOT, args.text);
  if (!fs.existsSync(textPath)) fail('Text file not found: ' + args.text);
  const text = fs.readFileSync(textPath, 'utf8').trim();
  if (!text) fail('Text file is empty');
  if (text.length > 4096) fail('Text is too long for one message: ' + text.length + ' chars (max 4096)');
  if (args.image) {
    const image = path.resolve(ROOT, args.image);
    if (!fs.existsSync(image)) fail('Image not found: ' + args.image);
    if (text.length > 1024) fail('Caption is too long for photo: ' + text.length + ' chars (max 1024)');
    method = 'sendPhoto';
    payload = { chat_id: channel, caption: text, parse_mode: 'HTML' };
    imagePath = image;
  } else {
    method = 'sendMessage';
    payload = { chat_id: channel, text, parse_mode: 'HTML' };
  }
} else {
  fail('Usage: pnpm telegram -- --article <slug> | --text <file> [--image <path>] [--dry-run] [--force]');
}

if (args['dry-run']) {
  console.log(JSON.stringify({
    method,
    channel,
    payload,
    image: imagePath ? path.relative(ROOT, imagePath) : null
  }, null, 2));
  process.exit(0);
}

const token = process.env.TELEGRAM_BOT_TOKEN;
if (!token) fail('TELEGRAM_BOT_TOKEN is not set. Add it to the project environment variables.');

try {
  const result = await callApi(method, payload, imagePath, token);
  console.log('Sent: ' + method + ' -> message_id ' + result.message_id);
  if (meta) {
    const posted = readJson('data/telegram-posted.json', {});
    posted[meta.slug] = {
      message_id: result.message_id,
      date: new Date().toISOString(),
      channel: String(channel),
      url: meta.url
    };
    writeJson('data/telegram-posted.json', posted);
  }
} catch (error) {
  fail(error.message);
}
