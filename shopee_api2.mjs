import { chromium } from 'playwright';
import fs from 'fs';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0' });
const page = await ctx.newPage();
const found = [];
page.on('response', async (res) => {
  const url = res.url();
  if (url.includes('job/list')) {
    try {
      const t = await res.text();
      found.push({ url, status: res.status(), body: t });
    } catch (e) {}
  }
});
await page.goto('https://careers.shopee.sg/search?keywords=graduate', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(()=>{});
await page.waitForTimeout(12000);
fs.writeFileSync('/tmp/sg-grad-scanner-g7vblugq/shopee_jobs.json', JSON.stringify(found, null, 1));
console.log('captured', found.length, 'urls:');
for (const f of found) console.log('  ', f.url, 'len', f.body.length);
await browser.close();