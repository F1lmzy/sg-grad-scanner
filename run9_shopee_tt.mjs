import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = { requests: [], bodies: [] };

const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();
page.on('request', (r) => {
  const u = r.url();
  if (!/\.(js|css|png|jpg|svg|woff2?|gif|webp|ico)(\?|$)/.test(u)) out.requests.push(`${r.method()} ${u.slice(0, 200)}`);
});
page.on('response', async (res) => {
  const u = res.url();
  if (/\.(js|css|png|jpg|svg|woff2?|gif|webp|ico)(\?|$)/.test(u)) return;
  if (!/api|job|graphql|search/i.test(u)) return;
  try {
    const t = await res.text();
    if (t.length > 50) out.bodies.push({ url: u, status: res.status(), body: t.slice(0, 300000) });
  } catch (e) { /* ignore */ }
});

await page.goto('https://careers.shopee.sg/search?keywords=graduate', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch((e) => { out.err = String(e).slice(0, 200); });
await page.waitForTimeout(15000);
const txt = await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' ')).catch(() => '');
out.shopee_text = txt.slice(0, 20000);
console.log('shopee bodies', out.bodies.length, 'requests', out.requests.length);
for (const b of out.bodies) console.log('  B', b.status, b.url.slice(0, 160), b.body.length);

// TikTok search with Graduates filter via UI URL
const ctx2 = await browser.newContext({ userAgent: UA, locale: 'en-SG' });
const p2 = await ctx2.newPage();
const ttb = [];
p2.on('response', async (res) => {
  const u = res.url();
  if (!/api|job|search/i.test(u)) return;
  try {
    const t = await res.text();
    if (t.length > 50) ttb.push({ url: u, status: res.status(), body: t.slice(0, 300000) });
  } catch (e) { /* ignore */ }
});
await p2.goto('https://careers.tiktok.com/search?keywords=graduate&location=Singapore', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
await p2.waitForTimeout(15000);
out.tt_text = (await p2.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' ')).catch(() => '')).slice(0, 20000);
out.tt_bodies = ttb;
console.log('tt bodies', ttb.length);
for (const b of ttb) console.log('  T', b.status, b.url.slice(0, 160), b.body.length);

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
console.log('wrote', OUT);
await browser.close();
