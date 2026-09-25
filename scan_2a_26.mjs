import { chromium } from 'playwright';
import fs from 'fs';

const RUN = '/home/kavin/.hermes/cache/scratch/sg-grad-scanner-knzxentg';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const FACET = '%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D';

const TARGETS = {
  hcltech: `https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=${FACET}&pageNumber=0`,
  tuvsud: `https://jobs.tuvsud.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=${FACET}&pageNumber=0`,
  exyte: `https://careers.exyte.net/global/en/search-results?keywords=&locationsearch=&searchResultView=LIST&facetFilters=${FACET}&pageNumber=0`,
  roche: 'https://careers.roche.com/global/en/search-results?keywords=&locationsearch=Singapore',
  halliburton: `https://jobs.halliburton.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=${FACET}&pageNumber=0`,
  bytedance: 'https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2',
  bwo: 'https://bwoffshore.csod.com/ux/ats/careersite/1/home?c=bwoffshore',
  bit: 'https://www.bit.com/sg/careers-students',
  augmentus: 'https://www.augmentus.tech/careers/',
  avetics: 'https://www.avetics.com/careers',
  talentsis: 'https://www.talentsis.com/',
  nayt: 'https://www.nayt.io/careers',
  blocktech: 'https://www.block-tech.io/careers',
  astar_grad: 'https://careers.a-star.edu.sg/search/?q=graduate&locationsearch=',
  astar_junior: 'https://careers.a-star.edu.sg/search/?q=junior&locationsearch=',
  alcon: 'https://www.alcon.com/careers',
  amphenol: 'https://www.amphenol-cs.com/en/company/careers.html',
  applied: 'https://careers.appliedmaterials.com/careers/search/?q=&locationsearch=Singapore',
};

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1440, height: 1000 } });
const page = await ctx.newPage();
const out = {};

for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, links: [], text: '', titles: [] };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept Cookies', 'Accept', 'I agree', 'Agree', 'Allow all']) {
      try {
        const b = page.locator(`button:has-text("${lbl}")`);
        if (await b.count()) { await b.first().click({ timeout: 1200 }); break; }
      } catch (e) {}
    }
    await page.waitForTimeout(9000);
    const res = await page.evaluate(() => {
      const seen = new Set(); const hits = []; const titles = new Set();
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        if (!/job|position|career|search\/|detail|opening|requisition/i.test(href)) continue;
        const key = t.slice(0, 70);
        if (seen.has(key)) continue;
        seen.add(key);
        hits.push({ t: t.slice(0, 140), href: href.slice(0, 250) });
      }
      for (const el of document.querySelectorAll('[data-ph-at-job-title-text], h3 a, h2 a, .job-title, .jobTitle, [class*="job-title"]')) {
        const t = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
        if (t && t.length > 4 && t.length < 160) titles.add(t);
      }
      return { hits: hits.slice(0, 200), titles: [...titles].slice(0, 200),
               body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 4000) };
    });
    rec.links = res.hits; rec.text = res.body; rec.titles = res.titles;
  } catch (e) {
    rec.error = String(e).slice(0, 200);
  }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + rec.links.length, 'titles=' + rec.titles.length);
}
fs.writeFileSync(`${RUN}/browser2a.json`, JSON.stringify(out, null, 1));
await browser.close();
