import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const OUT = process.env.OUT || '/home/kavin/.hermes/cache/scratch/sg-grad-scanner-ry5pckgn/pw1.json';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
const seen = new Set();
const hits = [];
page.on('response', async (r) => {
  const u = r.url();
  if (!/api|job|search|position/i.test(u)) return;
  if (seen.has(u)) return; seen.add(u);
  hits.push(u);
});
const out = { tiktok: [], bd: [], errs: [], shopee_urls: [], shopee_rows: [], gs_urls: [], gs: [] };

// ---- TikTok + ByteDance public supplier search
await page.goto('https://lifeattiktok.com/search', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept All', 'Accept', 'Accept all']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(4000);
const ttbd = await page.evaluate(async () => {
  const res = { tiktok: [], bd: [], errs: [] };
  const tryPost = async (url, body) => {
    for (const method of ['POST', 'GET']) {
      try {
        const opts = { method, headers: { 'Content-Type': 'application/json' } };
        if (method === 'POST' && body) opts.body = JSON.stringify(body);
        const r = await fetch(url, opts);
        const txt = await r.text();
        let j; try { j = JSON.parse(txt); } catch (e) { res.errs.push(url + ' ' + method + ' nonjson ' + txt.slice(0, 60)); continue; }
        const posts = (j.data && (j.data.job_post_list || j.data.list)) || [];
        res.errs.push(url + ' ' + method + ' code=' + j.code + ' n=' + posts.length + ' tot=' + (j.data && j.data.total));
        if (posts.length) return posts;
      } catch (e) { res.errs.push(url + ' ' + method + ' ' + String(e).slice(0, 60)); }
    }
    return null;
  };
  const TT = 'https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts';
  const BD = 'https://jobs.bytedance.com/api/v1/public/supplier/search/job/posts';
  const bodies = [
    { keyword: 'graduate', limit: 50, offset: 0, location_code_list: ['CT_163'], portal_type: 6 },
    { keyword: '2027', limit: 50, offset: 0, location_code_list: ['CT_163'], portal_type: 6 },
    { limit: 50, offset: 0, location_code_list: ['CT_163'], portal_type: 6 },
    { keyword: 'graduate', limit: 50, offset: 0, city_code_list: ['CT_163'] },
  ];
  for (const b of bodies) { const p = await tryPost(TT, b); if (p) { res.tiktok = p.map(x => ({ id: String(x.id || x.code), t: x.title, code: x.code, loc: JSON.stringify(x.city_list || x.work_location || x.location_info || '') })); break; } }
  for (const b of bodies) { const p = await tryPost(BD, b); if (p) { res.bd = p.map(x => ({ id: String(x.id || x.code), t: x.title, code: x.code, loc: JSON.stringify(x.city_list || x.work_location || x.location_info || '') })); break; } }
  return res;
});
Object.assign(out, { tiktok: ttbd.tiktok, bd: ttbd.bd, errs: ttbd.errs });

// ---- Shopee
hits.length = 0;
await page.goto('https://careers.shopee.sg/search?keywords=graduate', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
await page.waitForTimeout(6000);
out.shopee_urls = hits.filter(u => /api|job|search/i.test(u)).slice(0, 40);
out.shopee_rows = await page.evaluate(() => {
  const rows = [...document.querySelectorAll('a[href*="job-detail"]')].map(a => ({ t: (a.innerText || '').replace(/\s+/g, ' ').trim(), h: a.getAttribute('href') }));
  return rows.slice(0, 60);
});
out.shopee_api = await page.evaluate(async () => {
  const tries = [];
  const urls = [
    'https://ats.workatsea.com/ats/api/v1/user/job/list/',
    'https://ats.workatsea.com/ats/api/v1/user/job/list',
    'https://careers.shopee.sg/api/v1/user/job/list/',
  ];
  for (const u of urls) {
    for (const body of [{ page: 1, limit: 50, city: 'Singapore', keyword: 'graduate' }, { page: 1, limit: 50, keyword: 'graduate' }]) {
      try {
        const r = await fetch(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        const t = await r.text();
        tries.push(u + ' -> ' + r.status + ' ' + t.slice(0, 200));
      } catch (e) { tries.push(u + ' ERR ' + String(e).slice(0, 80)); }
    }
  }
  return tries;
});

// ---- Goldman Sachs
hits.length = 0;
await page.goto('https://higher.gs.com/results?LOCATION=Singapore&page=1', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
await page.waitForTimeout(7000);
out.gs_urls = hits.slice(0, 40);
out.gs = await page.evaluate(() => {
  const txt = document.body.innerText.replace(/\s+/g, ' ').slice(0, 3000);
  const links = [...document.querySelectorAll('a[href*="roles"]')].map(a => ({ t: (a.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 140), h: a.getAttribute('href') })).slice(0, 50);
  return { txt, links };
});

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
console.log('TT', out.tiktok.length, 'BD', out.bd.length);
for (const x of out.tiktok) console.log('TT', x.code, '|', x.t, '|', x.loc);
for (const x of out.bd) console.log('BD', x.code, '|', x.t, '|', x.loc);
console.log('ERRS', out.errs.slice(0, 10).join('\n'));
console.log('--- shopee urls ---'); console.log(out.shopee_urls.slice(0, 20).join('\n'));
console.log('--- shopee rows', out.shopee_rows.length); out.shopee_rows.slice(0, 25).forEach(r => console.log('  ', r.t.slice(0, 90), '|', r.h));
console.log('--- shopee api ---'); out.shopee_api.forEach(t => console.log('  ', t));
console.log('--- gs urls ---'); console.log(out.gs_urls.slice(0, 20).join('\n'));
console.log('--- gs links', out.gs.links.length); out.gs.links.slice(0, 25).forEach(r => console.log('  ', r.t.slice(0, 90), '|', r.h));
console.log('GS TEXT:', out.gs.txt.slice(0, 800));
await browser.close();
