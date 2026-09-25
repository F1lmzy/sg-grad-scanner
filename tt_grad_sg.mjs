import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
await page.goto('https://lifeattiktok.com/search?keyword=graduate&limit=12&offset=0', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(7000);
const all = [];
for (const off of [0, 12, 24, 36, 48, 60]) {
  const body = await page.evaluate(async (off) => {
    const r = await fetch('https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts', {
      method: 'POST',
      body: JSON.stringify({ keyword: 'graduate', limit: 12, offset: off, location_code_list: ['CT_163'], portal_type: 6 }),
    });
    const t = await r.text();
    try { return JSON.parse(t); } catch (e) { return { RAW: t.slice(0, 80) }; }
  }, off).catch(e => ({ ERR: String(e) }));
  const list = ((body.data || {}).job_post_list) || [];
  console.log('offset', off, 'n', list.length, body.RAW || body.ERR || '');
  for (const p of list) all.push({ code: p.code, id: String(p.id), t: p.title, city: JSON.stringify(p.city_list || p.work_location_info_list || '').slice(0, 120) });
  await page.waitForTimeout(1200);
}
const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_all_grad.json', JSON.stringify(all, null, 1));
const seen = new Set();
for (const x of all) { if (seen.has(x.code)) continue; seen.add(x.code); console.log(x.code, '|', x.t, '|', x.city); }
console.log('unique', seen.size);
await browser.close();
