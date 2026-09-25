import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

async function ctxPage() {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  return { ctx, page: await ctx.newPage() };
}

// --- Phenom search pages (LIST view, country facet in URL) ---
async function phenomList(name, url, clickAll = true) {
  const { ctx, page } = await ctxPage();
  const rec = { url, status: null, rows: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(9000);
    // try to switch to list view
    for (const lbl of ['LIST', 'List', 'list view']) {
      try {
        const b = page.locator(`a:has-text("${lbl}"), button:has-text("${lbl}")`);
        if (await b.count()) { await b.first().click({ timeout: 2500 }).catch(() => {}); break; }
      } catch (e) {}
    }
    await page.waitForTimeout(4000);
    if (clickAll) {
      for (const lbl of ['Load more', 'Show more', 'View more']) {
        for (let i = 0; i < 6; i++) {
          try {
            const b = page.locator(`button:has-text("${lbl}"), a:has-text("${lbl}")`);
            if (await b.count()) { await b.first().click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(2500); } else break;
          } catch (e) { break; }
        }
      }
    }
    const r = await page.evaluate(() => {
      const links = [...document.querySelectorAll('a')].map(a => ({ t: (a.innerText || '').replace(/\s+/g, ' ').trim(), h: a.getAttribute('href') || '' })).filter(x => x.h && /\/job\//.test(x.h));
      const rows = [...document.querySelectorAll('li,article,div')].map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).filter(t => t.length > 20 && t.length < 400 && /\d{3,}/.test(t));
      return { links: links.slice(0, 200), rows: rows.slice(0, 150), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 4000) };
    });
    rec.rows = r.rows; rec.links = r.links; rec.text = r.body;
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + (rec.links || []).length);
  await ctx.close();
}

// --- TikTok / ByteDance internal search XHR ---
async function ttbd(name, base, keyword) {
  const { ctx, page } = await ctxPage();
  let bucket = [];
  const errs = [];
  page.on('response', async (r) => {
    if (r.url().includes('/search/job/posts') || r.url().includes('job/posts')) {
      try {
        const j = JSON.parse(await r.text());
        const list = ((j.data || {}).job_post_list) || ((j.data || {}).posts) || [];
        bucket.push(...list);
      } catch (e) {}
    }
  });
  page.on('requestfailed', (r) => errs.push(r.url().slice(0, 100) + ' ' + (r.failure()?.errorText || '')));
  const rows = [];
  try {
    for (const off of [0, 12, 24]) {
      bucket = [];
      const u = `${base}/search?keyword=${keyword}&limit=12&offset=${off}&location_code_list=CT_163`;
      await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
      for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
        try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 2000 }).catch(() => {}); break; } } catch (e) {}
      }
      await page.waitForTimeout(9000);
      for (const p of bucket) rows.push({ code: p.code, id: String(p.id), t: p.title, city: JSON.stringify(p.city_list || p.city_info_list || '').slice(0, 100) });
    }
  } catch (e) { out[name + '_error'] = String(e).slice(0, 200); }
  out[name] = rows;
  out[name + '_reqfail'] = errs.slice(0, 4);
  console.log(name, 'rows=' + rows.length, 'fail=' + errs.length);
  await ctx.close();
}

// --- generic JS board render ---
async function render(name, url, wait = 10000) {
  const { ctx, page } = await ctxPage();
  const rec = { url, status: null, text: '', links: [], error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(wait);
    const r = await page.evaluate(() => ({
      body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 6000),
      links: [...document.querySelectorAll('a')].map(a => ({ t: (a.innerText || '').replace(/\s+/g, ' ').trim(), h: a.getAttribute('href') || '' })).filter(x => x.h && (/\/job\//.test(x.h) || /job/i.test(x.h))).slice(0, 120),
    }));
    rec.text = r.body; rec.links = r.links;
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + rec.links.length);
  await ctx.close();
}

await phenomList('hcltech_grad_sg', 'https://careers.hcltech.com/search/?q=graduate&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0');
await phenomList('tuvsud_sg_list', 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST&pageNumber=0');
await phenomList('rtx_sg_list', 'https://careers.rtx.com/global/en/search-results?keywords=Singapore&searchResultView=LIST');
await render('arup_sg', 'https://jobs.arup.com/search/?q=&locationsearch=Singapore&num=50');
await render('kpmg_grad', 'https://careers.kpmg.com.sg/search/?q=Graduate&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc');
await ttbd('tiktok', 'https://www.tiktok.com', 'graduate');
await ttbd('lifeattiktok', 'https://lifeattiktok.com', 'graduate');
await ttbd('bytedance', 'https://jobs.bytedance.com/en', 'graduate');

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
