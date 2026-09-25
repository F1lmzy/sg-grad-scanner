import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
const hits = [];
page.on('request', r => {
  if (/job\/posts|search/i.test(r.url()) && /api|supplier/.test(r.url())) {
    hits.push({ kind: 'REQ', url: r.url(), method: r.method(), post: (r.postData() || '').slice(0, 400) });
  }
});
page.on('response', async r => {
  if (/job\/posts|supplier/i.test(r.url())) {
    let body = '';
    try { body = (await r.text()).slice(0, 1200); } catch (e) { body = 'ERR'; }
    hits.push({ kind: 'RESP', url: r.url(), status: r.status(), body });
  }
});
await page.goto('https://lifeattiktok.com/search?keyword=graduate&limit=30&offset=0', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(12000);
// try to type in the search box to trigger a search
try {
  const inp = page.locator('input[type="text"], input[placeholder*="earch"]').first();
  if (await inp.count()) { await inp.fill('graduate'); await inp.press('Enter'); await page.waitForTimeout(9000); }
} catch (e) {}
const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_net.json', JSON.stringify(hits, null, 1));
console.log('hits', hits.length);
for (const h of hits.slice(0, 12)) console.log(h.kind, h.method || h.status, h.url.slice(0, 130), '||', (h.post || h.body || '').slice(0, 300).replace(/\n/g, ' '));
await browser.close();
