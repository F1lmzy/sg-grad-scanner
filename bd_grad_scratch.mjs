import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
const bucket = [];
page.on('response', async r => {
  if (/search\/job\/posts|job\/posts/.test(r.url())) {
    try {
      const j = JSON.parse(await r.text());
      const list = ((j.data || {}).job_post_list) || [];
      if (list.length) bucket.push(...list.map(p => ({ code: p.code, id: String(p.id), t: p.title })));
    } catch (e) {}
  }
});
await page.goto('https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(12000);
for (let i = 0; i < 5; i++) { await page.mouse.wheel(0, 3000).catch(() => {}); await page.waitForTimeout(2500); }
const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/bd_grad.json', JSON.stringify(bucket, null, 1));
const seen = new Set();
for (const x of bucket) { if (seen.has(x.code)) continue; seen.add(x.code); console.log(x.code, x.id, '|', x.t); }
console.log('unique', seen.size, 'page', page.url().slice(0, 120));
await browser.close();
