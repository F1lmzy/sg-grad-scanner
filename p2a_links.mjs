import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 }, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();

const TARGETS = {
  singtel_assoc: 'https://groupcareers.singtel.com/search/?q=&location=Singapore&sortColumn=referencedate&sortDirection=desc',
  tuvsud_list: 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST',
  socgen_sg: 'https://careers.societegenerale.com/en/our-job-offers?keyword=Singapore',
  synapxe_all: 'https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, anchors: [], error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree', 'OK', 'Close']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }).catch(() => {}); } } catch (e) {}
    }
    await page.waitForTimeout(8000);
    await page.evaluate(() => window.scrollBy(0, 2500)).catch(() => {});
    await page.waitForTimeout(2500);
    const res = await page.evaluate(() => {
      const seen = new Set(); const rows = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        if (!/\/(job|jobs)\//i.test(href) && !/job-offers/i.test(href)) continue;
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        const key = href.slice(0, 150);
        if (seen.has(key)) continue;
        seen.add(key);
        rows.push({ t: t.slice(0, 150), href: href.slice(0, 300) });
      }
      return { rows, body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 20000) };
    });
    rec.anchors = res.rows; rec.text = res.body;
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'anchors=' + rec.anchors.length, 'textlen=' + (rec.text || '').length);
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
