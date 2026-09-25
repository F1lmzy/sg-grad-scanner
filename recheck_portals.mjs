import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};

async function acceptCookies() {
  for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree']) {
    try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }); break; } } catch (e) {}
  }
}

async function grab(name, url, waitMs = 9000) {
  const rec = { url, links: [], note: null, bodyLen: 0 };
  try {
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await acceptCookies();
    await page.waitForTimeout(waitMs);
    const res = await page.evaluate(() => {
      const seen = new Set();
      const hits = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        if (!/job|position|careers|search\/|detail/i.test(href)) continue;
        const key = t.slice(0, 70);
        if (seen.has(key)) continue;
        seen.add(key);
        hits.push({ t: t.slice(0, 110), href });
      }
      return { bodyLen: document.body.innerText.length, hits: hits.slice(0, 120), body: document.body.innerText.slice(0, 1200) };
    });
    rec.bodyLen = res.bodyLen;
    rec.links = res.hits;
    rec.sample = res.body;
    out[name] = rec;
  } catch (e) {
    rec.note = 'ERR ' + String(e).slice(0, 160);
    out[name] = rec;
  }
}

const JOBS = {
  exyte: 'https://careers.exyte.net/global/en/search-results?keywords=&locationsearch=Singapore&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0',
  halliburton: 'https://jobs.halliburton.com/search/?q=&locationsearch=Singapore&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0',
  tuvsud: 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0',
  gic: 'https://careers.gic.com.sg/search/?q=&locationsearch=Singapore',
  kpmg: 'https://careers.kpmg.com.sg/search?q=graduate',
  tiktok: 'https://careers.tiktok.com/search?keywords=graduate&location=Singapore',
  bytedance: 'https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2',
  shopee: 'https://careers.shopee.sg/search?keywords=graduate',
  tuvsud2: 'https://jobs.tuvsud.com/search/?q=Engineer&locationsearch=Singapore&searchResultView=LIST',
  exyte2: 'https://careers.exyte.net/global/en/search-results?keywords=Graduate+Engineer&searchResultView=LIST',
};

const argv = process.argv.slice(2).filter((a) => !a.startsWith('--'));
const which = argv.filter((a) => Object.keys(JOBS).includes(a));
const outIdx = process.argv.indexOf('--out');
const outPath = outIdx >= 0 ? process.argv[outIdx + 1] : '/tmp/portals.json';
for (const k of (which.length ? which : Object.keys(JOBS))) {
  await grab(k, JOBS[k]);
}

fs.writeFileSync(outPath, JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1).slice(0, 6000));
await browser.close();
