import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

async function capture(name, url, waitMs = 12000, match = /api|job\/list|search|widget|pcsx/i) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const found = [];
  page.on('response', async (res) => {
    const u = res.url();
    if (!match.test(u)) return;
    const ct = (res.headers()['content-type'] || '');
    if (!/json|javascript/.test(ct)) return;
    try {
      const t = await res.text();
      if (t.length > 60) found.push({ url: u, status: res.status(), body: t.slice(0, 200000) });
    } catch (e) { /* ignore */ }
  });
  const rec = { url, status: null, error: null, text: '', captured: [] };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(waitMs);
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '))).slice(0, 12000);
  } catch (e) { rec.error = String(e).slice(0, 250); }
  rec.captured = found;
  out[name] = rec;
  console.log(`${name} status=${rec.status} textlen=${rec.text.length} captured=${found.length} ${rec.error || ''}`);
  for (const f of found) console.log('   XHR', f.status, f.url.slice(0, 150), 'len', f.body.length);
  await ctx.close();
}

await capture('shopee', 'https://careers.shopee.sg/search?keywords=graduate');
await capture('tiktok', 'https://careers.tiktok.com/search?keywords=graduate&location=Singapore');
await capture('exyte', 'https://careers.exyte.net/global/en/search-results?locationsearch=Singapore');
await capture('hcltech', 'https://careers.hcltech.com/search/?q=graduate&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D');
await capture('tuvsud', 'https://jobs.tuvsud.com/search/?q=graduate&locationsearch=Singapore&searchResultView=LIST');
await capture('rtx', 'https://careers.rtx.com/global/en/search-results?keywords=associate&locationsearch=Singapore');
await capture('roche', 'https://careers.roche.com/global/en/search-results?keywords=graduate&locationsearch=Singapore');
await capture('gf', 'https://careers.gf.com/careers?start=0&location=Singapore');

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
console.log('wrote', OUT);
await browser.close();
