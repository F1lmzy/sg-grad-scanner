import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 }, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();

const TARGETS = {
  h2games: 'https://www.h2games.com/jobs',
  socgen: 'https://careers.societegenerale.com/rechercher?keyword=Singapore',
  tuvsud: 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST',
  roche: 'https://careers.roche.com/global/en/search-results?keywords=Singapore',
  singtel: 'https://groupcareers.singtel.com/search/?q=&location=Singapore',
  synapxe: 'https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore',
  arup: 'https://jobs.arup.com/search/?q=&locationsearch=Singapore',
  augmentus: 'https://www.augmentus.tech/careers/',
  avetics: 'https://www.avetics.com/careers',
  rtx_collins: 'https://careers.rtx.com/global/en/job/01847809/Operations-Engineering-Associate',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, links: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree', 'Allow all', 'OK', 'Close']) {
      try {
        const b = page.locator(`button:has-text("${lbl}")`);
        if (await b.count()) { await b.first().click({ timeout: 1500 }).catch(() => {}); break; }
      } catch (e) {}
    }
    await page.waitForTimeout(9000);
    for (let i = 0; i < 3; i++) { await page.evaluate(() => window.scrollBy(0, 1800)).catch(() => {}); await page.waitForTimeout(2200); }
    const res = await page.evaluate(() => {
      const seen = new Set(); const hits = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        if (!/job|position|career|detail|opening|search\/|go\//i.test(href)) continue;
        const key = t.slice(0, 80);
        if (seen.has(key)) continue;
        seen.add(key);
        hits.push({ t: t.slice(0, 160), href: href.slice(0, 260) });
      }
      return { hits: hits.slice(0, 300), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 12000) };
    });
    rec.links = res.hits; rec.text = res.body;
  } catch (e) {
    rec.error = String(e).slice(0, 200);
  }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + rec.links.length, 'textlen=' + rec.text.length);
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
