import { chromium } from 'playwright';
import fs from 'fs';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0' });
const page = await ctx.newPage();
const found = [];
page.on('response', async (res) => {
  const url = res.url();
  if (/api|search|position/i.test(url)) {
    try {
      const ct = res.headers()['content-type'] || '';
      if (ct.includes('json')) {
        const t = await res.text();
        if (/graduate|2027/i.test(t)) found.push({ url, body: t.slice(0, 60000) });
      }
    } catch (e) {}
  }
});
await page.goto('https://careers.shopee.sg/search?keywords=graduate', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(()=>{});
await page.waitForTimeout(12000);
await page.keyboard.press('Escape').catch(()=>{});
await page.waitForTimeout(2000);
fs.writeFileSync('/tmp/sg-grad-scanner-g7vblugq/shopee_api.json', JSON.stringify(found, null, 1));
console.log('captured', found.length);
for (const f of found) console.log('URL:', f.url.slice(0, 140), 'len', f.body.length);
await browser.close();