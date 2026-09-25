import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};
for (const [k, u] of Object.entries({
  shopee_chatbot: 'https://careers.shopee.sg/job-detail/J02170656/1',
  shopee_aide: 'https://careers.shopee.sg/job-detail/J02169883/1',
})) {
  try {
    const r = await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(9000);
    out[k] = { status: r ? r.status() : null,
      text: await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 1200)) };
  } catch (e) { out[k] = { error: String(e).slice(0, 140) }; }
  console.log(k, out[k].status || out[k].error);
}
fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
await browser.close();
