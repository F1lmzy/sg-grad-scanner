import { chromium } from 'playwright';
import fs from 'fs';

const RUN = process.argv[2];
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const out = {};

async function grab(name, url, waitMs = 8000, selector = 'a[href]') {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, finalUrl: null, links: [], bodySample: '', error: null, bodyLen: 0 };
  try {
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree']) {
      // noop pre-click; handled after goto
      break;
    }
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'OK']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }); break; } } catch (e) {}
    }
    await page.waitForTimeout(waitMs);
    rec.finalUrl = page.url();
    const r = await page.evaluate((sel) => {
      const seen = new Set();
      const hits = [];
      for (const a of document.querySelectorAll(sel)) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        const key = t.slice(0, 60);
        if (seen.has(key)) continue;
        seen.add(key);
        hits.push({ t: t.slice(0, 130), href: href.slice(0, 300) });
      }
      return { len: document.body.innerText.length, hits: hits.slice(0, 250), body: document.body.innerText.slice(0, 2500) };
    }, selector);
    rec.bodyLen = r.len;
    rec.links = r.hits;
    rec.bodySample = r.body.replace(/\s+/g, ' ');
  } catch (e) {
    rec.error = 'ERR ' + String(e).slice(0, 180);
  }
  out[name] = rec;
  console.log(`[${name}] status=${rec.status} final=${rec.finalUrl} links=${rec.links.length} bodyLen=${rec.bodyLen} ${rec.error || ''}`);
  await ctx.close();
}

await grab('hcltech_sg', 'https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0', 12000);
await grab('hcltech_grad', 'https://careers.hcltech.com/search/?q=graduate&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0', 12000);
await grab('tuvsud_sg', 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0', 12000);
await grab('roche_sg', 'https://careers.roche.com/global/en/search-results?keywords=&locationsearch=Singapore&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D&pageNumber=0', 12000);
await grab('arup_sg', 'https://jobs.arup.com/search/?q=&locationsearch=Singapore&num=50', 12000);
await grab('augmentus', 'https://www.augmentus.tech/careers/', 9000);
await grab('circles', 'https://www.circles.life/sg/job-board/', 9000);
await grab('bwoffshore', 'https://bwoffshore.csod.com/ux/ats/careersite/1/home?c=bwoffshore', 14000);
await grab('dbs_root', 'https://dbs.wd3.myworkdayjobs.com/', 9000);
await grab('asml_root', 'https://asml.wd3.myworkdayjobs.com/', 9000);
await grab('kla_root', 'https://kla.wd1.myworkdayjobs.com/', 9000);
await grab('gf_sg', 'https://careers.gf.com/careers?location=Singapore&sort_by=distance', 10000, 'a[href*="/careers/job/"]');

fs.writeFileSync(RUN + '/browser22_6.json', JSON.stringify(out, null, 1));
console.log('wrote browser22_6.json');
await browser.close();
