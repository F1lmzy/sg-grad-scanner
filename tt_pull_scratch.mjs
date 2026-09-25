import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
await page.goto('https://lifeattiktok.com/search', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept All', 'Accept', 'Accept all']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(5000);

const result = await page.evaluate(async () => {
  const out = { tiktok: [], bd: [], errs: [] };
  const tryPost = async (url, body) => {
    for (const method of ['POST', 'GET']) {
      try {
        const opts = { method, headers: { 'Content-Type': 'application/json' } };
        if (method === 'POST' && body) opts.body = JSON.stringify(body);
        const r = await fetch(url, opts);
        const txt = await r.text();
        let j; try { j = JSON.parse(txt); } catch (e) { out.errs.push(url + ' ' + method + ' nonjson ' + txt.slice(0, 80)); continue; }
        const posts = (j.data && j.data.job_post_list) || [];
        if (posts.length) return posts;
        out.errs.push(url + ' ' + method + ' code=' + j.code + ' n=' + posts.length + ' total=' + (j.data && j.data.total));
      } catch (e) { out.errs.push(url + ' ' + method + ' ' + String(e).slice(0, 80)); }
    }
    return null;
  };
  const TT = 'https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts';
  const BD = 'https://jobs.bytedance.com/api/v1/public/supplier/search/job/posts';
  const bodies = [
    { keyword: 'graduate', limit: 30, offset: 0, location_code_list: ['CT_163'], portal_type: 6 },
    { keyword: 'graduate', limit: 30, offset: 0, city_code_list: ['CT_163'] },
    { limit: 30, offset: 0, location_code_list: ['CT_163'] },
    null,
  ];
  for (const b of bodies) {
    const p = await tryPost(TT, b);
    if (p) { out.tiktok = p.map(x => ({ id: String(x.id || x.code), t: x.title, loc: JSON.stringify(x.city_list || x.work_location || x.location_info || '') })); break; }
  }
  for (const b of bodies) {
    const p = await tryPost(BD, b);
    if (p) { out.bd = p.map(x => ({ id: String(x.id || x.code), t: x.title, loc: JSON.stringify(x.city_list || x.work_location || '') })); break; }
  }
  return out;
});

const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_pull.json', JSON.stringify(result, null, 1));
console.log('tiktok n=', result.tiktok.length, 'bd n=', result.bd.length);
for (const x of result.tiktok) console.log('TT', x.id, '|', x.t, '|', x.loc);
for (const x of result.bd) console.log('BD', x.id, '|', x.t, '|', x.loc);
console.log('ERRS', result.errs.slice(0, 8).join('\n'));
await browser.close();
