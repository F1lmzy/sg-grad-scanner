import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

// 1) GlobalFoundries Eightfold SG board, paginated (149 jobs)
async function gf() {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rows = [];
  for (let start = 0; start < 160; start += 20) {
    const url = `https://careers.gf.com/careers?start=${start}&location=Singapore&sort_by=distance&filter_include_remote=1&filter_include_relocation=0`;
    try {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await page.waitForTimeout(5000);
      const r = await page.evaluate(() => {
        const items = [...document.querySelectorAll('a[href*="/careers/job/"]')].map(a => {
          const card = a.closest('li,article,div[class*="position"],div[class*="job"]') || a.parentElement;
          return { href: a.href, text: ((card && card.innerText) || a.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200) };
        });
        const total = (document.body.innerText.match(/(\d+)\s+jobs/) || [])[1] || null;
        return { items, total };
      });
      for (const it of r.items) rows.push(it);
      out.gf_total = r.total;
      console.log('gf start', start, 'items', r.items.length, 'total', r.total);
    } catch (e) { console.log('gf err', start, String(e).slice(0, 120)); }
  }
  const seen = new Set();
  out.gf_rows = rows.filter(r => { if (seen.has(r.href)) return false; seen.add(r.href); return true; });
  console.log('gf unique', out.gf_rows.length);
  await ctx.close();
}
await gf();

// 2) Synapxe ML role full text + other board totals
async function page_text(name, url, waitMs = 6000) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG' });
  const page = await ctx.newPage();
  const rec = { url, status: null, text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(waitMs);
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '))).slice(0, 16000);
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(name, rec.status, 'len', rec.text.length, rec.error || '');
  await ctx.close();
}

await page_text('synapxe_ml', 'https://careers-public-healthtech-jobs.synapxe.sg/job/Senior-Systems-Analyst-Machine-Learning-Engineer-%28NGEMR%29/59966544/');
await page_text('hcltech_25722', 'https://careers.hcltech.com/job/Developer/25722-en_US/?source=APPLICANT_SOURCE-3-204');
await page_text('astar_all', 'https://careers.a-star.edu.sg/search/?q=&sortColumn=referencedate&sortDirection=desc');
await page_text('astar_grad', 'https://careers.a-star.edu.sg/search/?q=&locationsearch=');
await page_text('ey_all', 'https://careers.ey.com/ey/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc');
await page_text('bit_students', 'https://www.bit.com/sg/careers-students');

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
