import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
const bodies = [];
page.on('response', async r => {
  if (r.url().includes('/search/job/posts')) {
    try { bodies.push(JSON.parse(await r.text())); } catch (e) { bodies.push({ ERR: String(e) }); }
  }
});
const url = 'https://lifeattiktok.com/search?recruitment_id_list=&job_category_id_list=&subject_id_list=&location_code_list=CT_163&keyword=graduate&limit=50&offset=0';
await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(12000);
// try paginating via UI / scrolling
for (let i = 0; i < 6; i++) {
  await page.mouse.wheel(0, 3000).catch(() => {});
  await page.waitForTimeout(2500);
}
const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_bodies.json', JSON.stringify(bodies, null, 1));
let total = 0;
for (const b of bodies) {
  const list = ((b.data || {}).job_post_list) || [];
  total += list.length;
  for (const p of list) {
    console.log(p.code, '|', p.title, '|cities:', JSON.stringify((p.city_list || []).map ? (p.city_list || []).map(c => c.name || c.en_name || c) : p.city_list), '|loc:', JSON.stringify(p.work_location_info_list || p.location || '').slice(0, 60));
  }
}
console.log('bodies', bodies.length, 'posts', total);
await browser.close();
