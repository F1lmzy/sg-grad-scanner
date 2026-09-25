import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 }, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();

const OUT = process.argv[2];
const TARGETS = {
  hcltech_phenom: 'https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0',
  exyte_phenom: 'https://careers.exyte.net/global/en/search-results?locationsearch=Singapore',
  ey: 'https://careers.ey.com/ey-global/en/search-results?keywords=Singapore',
  avetics: 'https://www.avetics.com/careers',
  socgen: 'https://careers.societegenerale.com/rechercher?keyword=Singapore',
  rtx: 'https://careers.rtx.com/global/en/job/01847809/Operations-Engineering-Associate',
  cisco: 'https://careers.cisco.com/global/en/search-results?keywords=Associate%20Solutions%20Engineer',
  xiaomi: 'https://careers.mi.com/',
  astar: 'https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore',
  appliedmaterials: 'https://jobs.appliedmaterials.com/',
  bw: 'https://bwoffshore.csod.com/ux/ats/careersite/1/home?c=bwoffshore',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, links: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree', 'Allow all', 'OK']) {
      try {
        const b = page.locator(`button:has-text("${lbl}")`);
        if (await b.count()) { await b.first().click({ timeout: 1500 }).catch(() => {}); break; }
      } catch (e) {}
    }
    await page.waitForTimeout(9000);
    await page.evaluate(() => window.scrollBy(0, 1500)).catch(() => {});
    await page.waitForTimeout(3000);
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
        hits.push({ t: t.slice(0, 150), href: href.slice(0, 240) });
      }
      return { hits: hits.slice(0, 250), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 9000) };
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
