import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });

async function collect(name, startUrl, maxPages = 9) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rows = [];
  let total = null;
  try {
    await page.goto(startUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(5000);
    for (let i = 0; i < maxPages; i++) {
      const r = await page.evaluate(() => {
        const out = [];
        for (const a of document.querySelectorAll('a[href*="/job/"]')) {
          const block = a.closest('li,article,div,tr');
          const txt = ((block && block.innerText) || '').replace(/\s+/g, ' ').trim();
          out.push({ href: a.href, title: (a.innerText || '').replace(/\s+/g, ' ').trim(), block: txt.slice(0, 200) });
        }
        const t = (document.body.innerText.match(/1 to \d+ of (\d+) results/) || [])[1] || null;
        return { out, t };
      });
      if (r.t && !total) total = r.t;
      rows.push(...r.out);
      console.log(name, 'page', i, 'links', r.out.length, 'total', total);
      // click Next
      const next = page.locator('a:has-text("Next")');
      if (await next.count()) {
        const before = rows.length;
        await next.first().click({ timeout: 8000 }).catch(() => {});
        await page.waitForTimeout(4500);
        const after = await page.evaluate(() => document.querySelectorAll('a[href*="/job/"]').length);
        if (after === 0) break;
        void before;
      } else break;
    }
  } catch (e) { console.log(name, 'err', String(e).slice(0, 140)); }
  const seen = new Set();
  const uniq = rows.filter(x => { const k = x.href; if (seen.has(k)) return false; seen.add(k); return true; });
  const out = { total, rows: uniq };
  fs.writeFileSync(OUT + '.' + name + '.json', JSON.stringify(out, null, 1));
  console.log(name, 'unique', uniq.length, 'total', total);
  for (const r of uniq) console.log('   ', r.title.slice(0, 90), '|', r.href.split('/job/')[1] || r.href);
  await ctx.close();
}

await collect('astar_junior', 'https://careers.a-star.edu.sg/search/?q=junior');
await collect('astar_graduate', 'https://careers.a-star.edu.sg/search/?q=graduate');
await browser.close();
