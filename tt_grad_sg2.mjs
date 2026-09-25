import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
let bucket = [];
page.on('response', async r => {
  if (r.url().includes('/search/job/posts')) {
    try {
      const j = JSON.parse(await r.text());
      bucket.push(...(((j.data || {}).job_post_list) || []));
    } catch (e) {}
  }
});
await page.goto('https://lifeattiktok.com/search?keyword=graduate&limit=12&offset=0', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(7000);
const all = bucket.map(p => ({ code: p.code, id: String(p.id), t: p.title }));
console.log('page0', all.length);
for (const off of [12, 24, 36, 48]) {
  bucket = [];
  const u = `https://lifeattiktok.com/search?recruitment_id_list=&job_category_id_list=&subject_id_list=&location_code_list=CT_163&keyword=graduate&limit=12&offset=${off}`;
  await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
  await page.waitForTimeout(9000);
  for (const p of bucket) all.push({ code: p.code, id: String(p.id), t: p.title });
  console.log('offset', off, 'got', bucket.length);
}
const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_grad_all.json', JSON.stringify(all, null, 1));
const seen = new Set();
for (const x of all) { if (seen.has(x.code)) continue; seen.add(x.code); console.log(x.code, '|', x.t); }
console.log('unique', seen.size);
await browser.close();
