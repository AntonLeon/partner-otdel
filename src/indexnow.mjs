import fs from 'node:fs';
import path from 'node:path';
import { ROOT, loadConfig, readJson, writeJson, absoluteUrl } from './lib.mjs';

const args = new Set(process.argv.slice(2));
const dryRun = args.has('--dry-run');
const all = args.has('--all');
const config = loadConfig();
const sitemapPath = path.join(ROOT, 'dist/sitemap.xml');
if (!fs.existsSync(sitemapPath)) {
  console.error('dist/sitemap.xml not found. Run pnpm build first.');
  process.exit(1);
}

const xml = fs.readFileSync(sitemapPath, 'utf8');
const entries = [...xml.matchAll(/<url>\s*<loc>(.*?)<\/loc>\s*<lastmod>(.*?)<\/lastmod>/g)]
  .map((match) => ({ loc: match[1], lastmod: match[2] }));
const state = readJson('data/indexnow-sent.json', {});
const pending = entries.filter((entry) => all || state[entry.loc] !== entry.lastmod);

if (!pending.length) {
  console.log('IndexNow: nothing new to send.');
  process.exit(0);
}

const key = config.indexnowKey;
const host = new URL(config.url).host;
const keyLocation = absoluteUrl(config, '/' + key + '.txt');
const urlList = pending.map((entry) => entry.loc);

if (dryRun) {
  console.log(JSON.stringify({ host, keyLocation, urlList }, null, 2));
  process.exit(0);
}

const endpoints = ['https://yandex.com/indexnow', 'https://api.indexnow.org/indexnow'];
let ok = true;
for (const endpoint of endpoints) {
  for (let i = 0; i < urlList.length; i += 100) {
    const batch = urlList.slice(i, i + 100);
    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify({ host, key, keyLocation, urlList: batch })
      });
      console.log(endpoint + ': HTTP ' + response.status + ' (' + batch.length + ' URLs)');
      if (!response.ok && response.status !== 202) ok = false;
    } catch (error) {
      console.error(endpoint + ': ' + error.message);
      ok = false;
    }
  }
}

if (ok) {
  for (const entry of pending) state[entry.loc] = entry.lastmod;
  writeJson('data/indexnow-sent.json', state);
  console.log('IndexNow: sent ' + pending.length + ' URL(s), state saved.');
} else {
  console.error('IndexNow: some requests failed; state not updated.');
  process.exit(1);
}
