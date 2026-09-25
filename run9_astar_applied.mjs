import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

async function rows(name, url, sel, waitMs = 12000) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, error: null, items: [], text: '' };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 70000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(waitMs);
    rec.items = await page.evaluate((s) => {
      const out = [];
      const nodes = [...document.querySelectorAll(s)];
      for (const a of nodes) {
        const t = (a.innerText || '').replace(/\s+/g, ' ').trim();
        if (t) out.push({ href: a.href || '', text: t.slice(0, 200) });
      }
      return out.slice(0, 120);
    }, sel);
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '))).slice(0, 8000);
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(`${name} status=${rec.status} items=${rec.items.length} ${rec.error || ''}`);
  for (const it of rec.items.slice(0, 35)) console.log('   ', it.text.replace(/\n/g, ' ').slice(0, 150));
  await ctx.close();
}

// A*STAR: sorted by date desc, junior+graduate keyword slices
await rows('astar_junior', 'https://careers.a-star.edu.sg/search/?q=junior&sortColumn=referencedate&sortDirection=desc', 'tr.data-row');
await rows('astar_graduate', 'https://careers.a-star.edu.sg/search/?q=graduate&sortColumn=referencedate&sortDirection=desc', 'tr.data-row');
await rows('applied_sg', 'https://careers.appliedmaterials.com/careers/search?keywords=&location=Singapore', 'a[href*="/careers/job/"]');
await rows('accenture_sg', 'https://www.accenture.com/sg-en/careers/jobsearch?jk=analyst%20OR%20associate&loc=Singapore', 'a[href*="/careers/jobdetails"]');

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
console.log('wrote', OUT);
await browser.close();
