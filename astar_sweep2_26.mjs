import { chromium } from 'playwright';
import fs from 'fs';

const RUN = '/home/kavin/.hermes/cache/scratch/sg-grad-scanner-knzxentg';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const KWS = ['engineer', 'software', 'robotics', 'embedded', 'data', 'graduate'];
const MAXPAGE = 10;

const browser = await chromium.launch({ headless: true });
const out = {};

async function collect(kw) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rows = new Map();
  let total = null;
  try {
    await page.goto(`https://careers.a-star.edu.sg/search/?q=${encodeURIComponent(kw)}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(5000);
    for (let i = 0; i < MAXPAGE; i++) {
      const r = await page.evaluate(() => {
        const items = [];
        for (const a of document.querySelectorAll('a[href*="/default/job/"]')) {
          const href = a.getAttribute('href') || '';
          const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
          const idm = href.match(/\/(\d+)-en_GB/);
          if (t && idm) items.push({ title: t.slice(0, 200), id: idm[1], href });
        }
        const t = (document.body.innerText.match(/1 to \d+ of (\d+) results/) || [])[1] || null;
        return { items, t };
      });
      if (r.t && total === null) total = Number(r.t);
      for (const it of r.items) rows.set(it.id, it);
      console.log(kw, 'page', i, 'items', r.items.length, 'total', total);
      const next = page.locator('a:has-text("Next")');
      if (await next.count()) {
        await next.first().click({ timeout: 8000 }).catch(() => {});
        await page.waitForTimeout(4200);
      } else break;
    }
  } catch (e) {
    out[`err_${kw}`] = String(e).slice(0, 200);
    console.log(kw, 'ERR', String(e).slice(0, 140));
  }
  out[kw] = { total, n: rows.size, items: [...rows.values()] };
  console.log('DONE', kw, 'total=' + total, 'unique=' + rows.size);
  await ctx.close();
}

for (const kw of KWS) await collect(kw);
fs.writeFileSync(`${RUN}/astar_sweep.json`, JSON.stringify(out, null, 1));
console.log('WROTE astar_sweep.json');
await browser.close();
