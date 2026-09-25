import { chromium } from 'playwright';
import fs from 'fs';

const RUN = '/home/kavin/.hermes/cache/scratch/sg-grad-scanner-knzxentg';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const KWS = ['engineer', 'software', 'robotics', 'embedded', 'data', 'junior', 'graduate', 'associate', 'research engineer', 'quant'];
const MAXPAGE = 12;

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1440, height: 1000 } });
const page = await ctx.newPage();
const out = {};

for (const kw of KWS) {
  const rows = new Map();
  let total = null;
  for (let p = 1; p <= MAXPAGE; p++) {
    const url = `https://careers.a-star.edu.sg/search/?q=${encodeURIComponent(kw)}&startrow=${(p - 1) * 10}`;
    try {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 50000 });
      await page.waitForTimeout(2500);
      const res = await page.evaluate(() => {
        const items = [];
        const m = document.body.innerText.match(/1 to \d+ of (\d+) results/);
        for (const a of document.querySelectorAll('a[href*="/default/job/"]')) {
          const href = a.getAttribute('href') || '';
          const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
          const idm = href.match(/\/(\d+)-en_GB/);
          if (t && idm) items.push({ title: t.slice(0, 180), id: idm[1], href });
        }
        return { items, total: m ? Number(m[1]) : null };
      });
      if (res.total && total === null) total = res.total;
      if (!res.items.length) break;
      for (const it of res.items) rows.set(it.id, it);
      if (total !== null && (p - 1) * 10 + 10 >= total) break;
    } catch (e) {
      out[`err_${kw}_p${p}`] = String(e).slice(0, 150);
      break;
    }
  }
  out[kw] = { total, n: rows.size, items: [...rows.values()] };
  console.log(kw, 'total=' + total, 'collected=' + rows.size);
}
fs.writeFileSync(`${RUN}/astar_sweep.json`, JSON.stringify(out, null, 1));
await browser.close();
