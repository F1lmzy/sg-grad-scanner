import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

function parseRows(text) {
  // rows look like: "Title\nRequisition ID123\nEntity"
  const re = /([^\n]{3,120})\nRequisition ID(\d+)\n([^\n]{0,80})/g;
  const rows = [];
  let m;
  while ((m = re.exec(text)) !== null) rows.push({ title: m[1].trim(), req: m[2], entity: m[3].trim() });
  return rows;
}

async function astar(name, url, walkPages = 0) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rows = [];
  const prefix = url.split('?')[0] + '?';
  const qs = url.split('?')[1] || '';
  for (let i = 0; i <= walkPages; i++) {
    const u = i === 0 ? url : `${prefix}${qs}&startrow=${i * 10}`;
    try {
      await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await page.waitForTimeout(4500);
      const txt = await page.evaluate(() => document.body.innerText);
      const totals = (txt.match(/1 to \d+ of (\d+) results/) || [])[1] || null;
      const r = parseRows(txt);
      rows.push(...r);
      if (i === 0) out[name + '_total'] = totals;
      console.log(name, 'page', i, 'rows', r.length, 'total', totals);
      if (r.length === 0) break;
    } catch (e) { console.log(name, 'err', i, String(e).slice(0, 100)); }
  }
  const seen = new Set();
  out[name] = rows.filter(x => { const k = x.req + '|' + x.title; if (seen.has(k)) return false; seen.add(k); return true; });
  console.log(name, 'unique', out[name].length);
  await ctx.close();
}

await astar('astar_grad', 'https://careers.a-star.edu.sg/search/?q=graduate');
await astar('astar_junior', 'https://careers.a-star.edu.sg/search/?q=junior');
await astar('astar_officer', 'https://careers.a-star.edu.sg/search/?q=Research%20Officer');
await astar('astar_newest', 'https://careers.a-star.edu.sg/search/?q=&sortColumn=referencedate&sortDirection=desc', 4);

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
