import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const FACET = '%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D';

const TARGETS = {
  gf: `https://careers.gf.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=${FACET}&pageNumber=0`,
  exyte: `https://careers.exyte.net/global/en/search-results?keywords=&locationsearch=&searchResultView=LIST&facetFilters=${FACET}&pageNumber=0`,
  blackrock: 'https://careers.blackrock.com/search/?q=&locationsearch=Singapore',
  blocktech: 'https://www.block-tech.io/careers',
  bit: 'https://www.bit.com/sg/careers-students',
  ey: 'https://careers.ey.com/ey-global/en/search-results?keywords=&locationsearch=Singapore',
  socgen: 'https://careers.societegenerale.com/en/search?q=Software+Engineer&location=Singapore',
  shopee: 'https://careers.shopee.sg/search?keywords=graduate',
  ncs: 'https://www.ncs.co/en-sg/careers/',
  amphenol: 'https://www.amphenol-cs.com/en/company/careers.html',
  appliedmaterials: 'https://careers.appliedmaterials.com/careers/search/?q=&locationsearch=Singapore',
  xiaomi: 'https://www.mi.com/global/about/careers',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, links: [], text: '' };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree', 'Reject All']) {
      try {
        const b = page.locator(`button:has-text("${lbl}")`);
        if (await b.count()) { await b.first().click({ timeout: 1500 }); break; }
      } catch (e) {}
    }
    await page.waitForTimeout(9000);
    const res = await page.evaluate(() => {
      const seen = new Set(); const hits = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        if (!/job|position|career|search\/|detail|opening/i.test(href)) continue;
        const key = t.slice(0, 70);
        if (seen.has(key)) continue;
        seen.add(key);
        hits.push({ t: t.slice(0, 120), href: href.slice(0, 200) });
      }
      return { hits: hits.slice(0, 150), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 3000) };
    });
    rec.links = res.hits; rec.text = res.body;
  } catch (e) {
    rec.error = String(e).slice(0, 180);
  }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + rec.links.length);
}
fs.writeFileSync(process.argv[2] || '/tmp/phase2a_browser.json', JSON.stringify(out, null, 1));
await browser.close();
