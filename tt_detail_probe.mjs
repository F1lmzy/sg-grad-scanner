import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const fs = await import('fs');
const bodies = JSON.parse(fs.readFileSync(process.env.IN || '/tmp/tt_bodies.json', 'utf8'));
const want = [];
for (const b of bodies) for (const p of ((b.data || {}).job_post_list) || []) if (!want.find(x => x.id === p.id)) want.push({ id: p.id, code: p.code, t: p.title });
console.log('unique posts', want.length);

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
const detailUrls = [];
page.on('request', r => { if (/job\/post|post\/detail|job\/detail/i.test(r.url())) detailUrls.push(r.method() + ' ' + r.url() + ' || ' + (r.postData() || '').slice(0, 200)); });
await page.goto('https://lifeattiktok.com/search?keyword=graduate&limit=12&offset=0', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(9000);
// click the first result to learn the detail endpoint
try {
  const link = page.locator('a[href*="/search/"]').first();
  if (await link.count()) { await link.click({ timeout: 5000 }).catch(() => {}); await page.waitForTimeout(8000); }
} catch (e) {}
console.log('DETAIL URLS:', detailUrls.slice(0, 6).join('\n'));
console.log('page url now', page.url());
fs.writeFileSync(process.env.OUT || '/tmp/tt_detail_probe.json', JSON.stringify({ detailUrls, page: page.url(), want }, null, 1));
await browser.close();
