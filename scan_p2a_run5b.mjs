import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

// 1) ByteDance + TikTok: capture the internal search XHR
async function ttbd(name, base, keyword) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  let bucket = [];
  const errs = [];
  page.on('response', async (r) => {
    if (r.url().includes('/search/job/posts')) {
      try { const j = JSON.parse(await r.text()); bucket.push(...(((j.data || {}).job_post_list) || [])); } catch (e) {}
    }
  });
  page.on('requestfailed', (r) => errs.push(r.url().slice(0, 120) + ' ' + (r.failure()?.errorText || '')));
  const rows = [];
  try {
    for (const off of [0, 12, 24, 36, 48]) {
      bucket = [];
      const u = `${base}/search?keyword=${keyword}&limit=12&offset=${off}&location_code_list=CT_163`;
      await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
      for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
        try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 2000 }).catch(() => {}); break; } } catch (e) {}
      }
      await page.waitForTimeout(8000);
      for (const p of bucket) rows.push({ code: p.code, id: String(p.id), t: p.title, city: JSON.stringify(p.city_list || p.city_info_list || '').slice(0, 120) });
    }
  } catch (e) { out[name + '_error'] = String(e).slice(0, 200); }
  out[name] = rows;
  out[name + '_reqfail'] = errs.slice(0, 5);
  console.log(name, 'rows=' + rows.length, 'fail=' + errs.length);
  await ctx.close();
}
await ttbd('bytedance', 'https://jobs.bytedance.com/en', 'graduate');
await ttbd('tiktok', 'https://www.tiktok.com', 'graduate');
await ttbd('lifeattiktok', 'https://lifeattiktok.com', 'graduate');

// 2) HCLTech phenom: SG facet + keyword graduate
async function phenom(name, url) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, text: '', rows: [], error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(10000);
    const r = await page.evaluate(() => {
      const rows = [...document.querySelectorAll('li,article,div')].map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).filter(t => /\d{5,}/.test(t) && t.length < 400);
      return { rows: rows.slice(0, 120), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 7000) };
    });
    rec.rows = r.rows; rec.text = r.body;
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'rows=' + rec.rows.length);
  await ctx.close();
}
await phenom('hcltech_grad', 'https://careers.hcltech.com/search/?q=graduate&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0');
await phenom('hcltech_sg', 'https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0');
await phenom('exyte_sg', 'https://careers.exyte.net/global/en/search-results?keywords=Singapore');
await phenom('astar_sg', 'https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore');

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
