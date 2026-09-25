import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const OUT = process.env.OUT || '/home/kavin/.hermes/cache/scratch/sg-grad-scanner-ry5pckgn/pw2.json';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
const out = {};
const URLS = {
  tiktok: 'https://lifeattiktok.com/search?keywords=graduate&location=Singapore',
  bytedance: 'https://joinbytedance.com/search?keywords=graduate&location=Singapore',
  astar: 'https://careers.a-star.edu.sg/search/?q=junior&locationsearch=',
  astar_grad: 'https://careers.a-star.edu.sg/search/?q=graduate&locationsearch=',
  bit: 'https://www.bit.com/sg/careers',
  cisco: 'https://careers.cisco.com/global/en/search-results?keywords=Singapore&searchResultView=LIST',
  exyte: 'https://careers.exyte.net/global/en/search-results?locationsearch=Singapore&searchResultView=LIST',
  rtx: 'https://careers.rtx.com/global/en/search-results?locationsearch=Singapore&searchResultView=LIST',
  roche: 'https://careers.roche.com/global/en/search-results?keywords=Singapore&searchResultView=LIST',
  hcltech: 'https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D',
  tuvsud: 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST',
  goldman_core: 'https://higher.gs.com/roles/180915',
};
for (const [k, u] of Object.entries(URLS)) {
  try {
    await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 45000 });
    for (const lbl of ['Accept all', 'Accept All', 'Accept', 'Accept Cookies', 'I Accept']) {
      const b = page.locator(`button:has-text("${lbl}")`);
      if (await b.count()) { await b.first().click({ timeout: 2500 }).catch(() => {}); break; }
    }
    await page.waitForTimeout(4500);
    const d = await page.evaluate(() => {
      const jobLinks = [...document.querySelectorAll('a')]
        .map(a => ({ t: (a.innerText || '').replace(/\s+/g, ' ').trim(), h: a.getAttribute('href') }))
        .filter(x => x.t && x.h && /job|position|role|detail|search/i.test(x.h))
        .slice(0, 80);
      return { title: document.title, text: document.body.innerText.replace(/\s+/g, ' ').slice(0, 4000), jobLinks };
    });
    out[k] = d;
    console.log('=====', k, '|', d.title, '| links', d.jobLinks.length);
    for (const l of d.jobLinks.slice(0, 30)) console.log('   ', l.t.slice(0, 90), '|', l.h.slice(0, 90));
    if (!d.jobLinks.length) console.log('   TEXT:', d.text.slice(0, 600));
  } catch (e) {
    out[k] = { error: String(e).slice(0, 200) };
    console.log('=====', k, 'ERROR', String(e).slice(0, 160));
  }
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
