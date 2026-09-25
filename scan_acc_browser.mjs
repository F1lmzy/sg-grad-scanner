import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();

const out = {};
const URLS = {
  acc_grad: 'https://www.accenture.com/sg-en/careers/jobsearch?jk=graduate',
  acc_newassoc: 'https://www.accenture.com/sg-en/careers/jobsearch?jk=New%20Associate',
  acc_swe: 'https://www.accenture.com/sg-en/careers/jobsearch?jk=Software%20Engineer',
};
for (const [name, url] of Object.entries(URLS)) {
  const rec = { url, status: null, jobs: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }); break; } } catch (e) {}
    }
    await page.waitForTimeout(9000);
    const res = await page.evaluate(() => {
      const rows = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 5) continue;
        if (/jobdetail|job-details|\/careers\/job\//i.test(href)) rows.push({ t: t.slice(0, 140), href: href.slice(0, 220) });
      }
      return { rows: rows.slice(0, 60), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 3000) };
    });
    rec.jobs = res.rows; rec.text = res.body;
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'jobs=' + rec.jobs.length);
  console.log('  TEXT:', rec.text.slice(0, 700));
}
fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
await browser.close();
