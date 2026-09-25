import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
await page.goto('https://lifeattiktok.com/search', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(6000);

const out = await page.evaluate(async () => {
  const api = 'https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts';
  const log = [];
  const call = async (url, body) => {
    const opts = { method: 'POST' };
    if (body !== undefined) { opts.headers = { 'Content-Type': 'application/json' }; opts.body = JSON.stringify(body); }
    const r = await fetch(url, opts);
    const t = await r.text();
    try { return JSON.parse(t); } catch (e) { log.push('nonjson ' + url + ' ' + t.slice(0, 60)); return null; }
  };
  // baseline: POST no body
  const base = await call(api);
  const posts0 = (base && base.data && base.data.job_post_list) || [];
  log.push('base n=' + posts0.length + ' total=' + (base && base.data && JSON.stringify(Object.keys(base.data))) );
  const variants = [
    ['noBody+query offset', api + '?offset=12&limit=12', undefined],
    ['body offset', api, { offset: 12, limit: 12, keyword: 'graduate' }],
    ['query keyword', api + '?keyword=graduate&limit=50&offset=0', undefined],
    ['query grad+sgsort', api + '?keyword=Graduate&limit=50&offset=0&location_code_list=CT_163', undefined],
  ];
  const res = { base: posts0, others: {} };
  for (const [name, url, body] of variants) {
    const j = await call(url, body);
    const p = (j && j.data && j.data.job_post_list) || [];
    res.others[name] = { n: p.length, sample: p.slice(0, 3).map(x => x.title) };
  }
  res.log = log;
  return res;
});

const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_pull2.json', JSON.stringify(out, null, 1));
console.log('base n=', out.base.length);
for (const p of out.base.slice(0, 20)) console.log('  ', p.code, '|', p.title, '|', JSON.stringify(p.city_list || p.location_info || '').slice(0, 80));
console.log(JSON.stringify(out.others, null, 1));
console.log(out.log.join('\n'));
await browser.close();
