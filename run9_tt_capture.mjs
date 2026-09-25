import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();
const reqs = [];
const resps = [];
page.on('request', (r) => {
  if (/search\/job\/posts|search\/job/.test(r.url())) reqs.push({ url: r.url(), method: r.method(), post: r.postData() });
});
page.on('response', async (res) => {
  if (/search\/job\/posts/.test(res.url())) {
    try { resps.push({ url: res.url(), body: (await res.text()).slice(0, 400000) }); } catch (e) { /* ignore */ }
  }
});
await page.goto('https://lifeattiktok.com/search?keywords=graduate&location=Singapore', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
await page.waitForTimeout(20000);
fs.writeFileSync(OUT, JSON.stringify({ reqs, resps }, null, 1));
console.log('reqs', reqs.length, 'resps', resps.length);
for (const r of reqs) console.log(r.method, r.url.slice(0, 120), String(r.post).slice(0, 600));
await browser.close();
