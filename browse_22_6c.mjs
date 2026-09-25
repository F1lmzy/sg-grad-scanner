import { chromium } from 'playwright';
import fs from 'fs';
const RUN = process.argv[2];
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const out = {};
async function grab(name, url, waitMs = 10000) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, body: '', links: [], error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 70000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All Cookies', 'Accept All', 'Accept', 'OK']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }); break; } } catch (e) {}
    }
    await page.waitForTimeout(waitMs);
    const r = await page.evaluate(() => ({
      body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 8000),
      links: [...document.querySelectorAll('a[href]')].map(a => ({ t: (a.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 120), h: a.getAttribute('href') })).filter(x => x.t.length > 3),
    }));
    rec.body = r.body; rec.links = r.links;
  } catch (e) { rec.error = 'ERR ' + String(e).slice(0, 160); }
  out[name] = rec;
  console.log(`[${name}] status=${rec.status} links=${(rec.links || []).length} ${rec.error || ''}`);
  await ctx.close();
}
await grab('tuvsud_p2', 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST&pageNumber=1');
await grab('asml_loc', 'https://www.asml.com/en/careers/find-your-job?location=Singapore&page=1');
fs.writeFileSync(RUN + '/browser22_6c.json', JSON.stringify(out, null, 1));
console.log('wrote browser22_6c.json');
await browser.close();
