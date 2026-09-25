import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};

async function apiPaged(name, boardUrl, endpoint, bodyFn, pages = 4) {
  const rec = { url: boardUrl, endpoint, pages: [] };
  try {
    await page.goto(boardUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(6000);
    const res = await page.evaluate(async ({ endpoint, pages, bodyFn }) => {
      const makeBody = eval('(' + bodyFn + ')');
      const acc = [];
      for (let p = 0; p < pages; p++) {
        try {
          const r = await fetch(endpoint, {
            method: 'POST',
            headers: { 'content-type': 'application/json', 'portal-channel': 'site' },
            body: JSON.stringify(makeBody(p)),
          });
          const j = await r.json();
          const d = j.data || {};
          const posts = d.job_post_list || [];
          acc.push({ page: p, code: j.code, count: d.count, n: posts.length,
                     posts: posts.map((x) => ({ t: x.title, id: x.id,
                       city: (x.city_info || {}).name, loc: x.work_location })) });
          if (!posts.length) break;
        } catch (e) { acc.push({ page: p, error: String(e).slice(0, 120) }); break; }
      }
      return acc;
    }, { endpoint, pages, bodyFn });
    rec.pages = res;
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out[name] = rec;
  const tot = rec.pages.reduce((a, x) => a + (x.n || 0), 0);
  console.log(name, rec.error || '', 'pages=' + rec.pages.length, 'posts=' + tot);
}

const TT = 'https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts';
const BD = 'https://jobs.bytedance.com/api/v1/public/supplier/search/job/posts';
const ttBody = (p) => ({ keyword: 'graduate', limit: 12, offset: p * 12, job_category_id_list: [],
  location_code_list: ['CT_163'], portal_type: 6, job_type_id_list: [2], subject_id_list: [],
  tag_id_list: [], recruitment_id_list: [] });
const bdBody = (p) => ({ keyword: 'graduate', limit: 12, offset: p * 12, job_category_id_list: [],
  location_code_list: ['CT_163'], portal_type: 6, job_type_id_list: [2], subject_id_list: [],
  tag_id_list: [], recruitment_id_list: [] });

await apiPaged('tiktok', 'https://careers.tiktok.com/search?keywords=graduate&location=Singapore',
               TT, ttBody.toString(), 5);
await apiPaged('bytedance', 'https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2',
               BD, bdBody.toString(), 6);

// EY Yello board country=Singapore
try {
  const r = await page.goto('https://eyglobal.yello.co/job_boards/c1riT--B2O-KySgYWsZO1Q?country=Singapore',
    { waitUntil: 'domcontentloaded', timeout: 60000 });
  out.ey = { status: r ? r.status() : null, text: '' };
  await page.waitForTimeout(9000);
  out.ey.text = await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 6000));
} catch (e) { out.ey = { error: String(e).slice(0, 160) }; }
console.log('ey', out.ey.status || out.ey.error);

// Applied Materials API from page context
try {
  await page.goto('https://careers.appliedmaterials.com/careers?q=&locationsearch=Singapore',
    { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(7000);
  const amat = await page.evaluate(async () => {
    const tries = [
      '/api/jobs?keywords=&locationsearch=Singapore&limit=50',
      '/api/jobs?keywords=&location=Singapore&limit=50',
    ];
    const res = [];
    for (const u of tries) {
      try { const r = await fetch(u); const t = await r.text(); res.push({ u, status: r.status, body: t.slice(0, 4000) }); }
      catch (e) { res.push({ u, error: String(e).slice(0, 100) }); }
    }
    return res;
  });
  out.amat = amat;
} catch (e) { out.amat = { error: String(e).slice(0, 160) }; }
console.log('amat probes', out.amat.length || out.amat.error);

fs.writeFileSync(process.argv[2] || '/tmp/boards2.json', JSON.stringify(out, null, 1));
await browser.close();
