import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};
const urls = {
  tiktok_mle_video: 'https://careers.tiktok.com/position/7686999927260105013/detail',
  bytedance_mle_rectrack: 'https://jobs.bytedance.com/en/position/7665941594040240389/detail',
};
for (const [k, u] of Object.entries(urls)) {
  try {
    const r = await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(9000);
    out[k] = { url: u, status: r ? r.status() : null,
      text: await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 3000)) };
  } catch (e) { out[k] = { url: u, error: String(e).slice(0, 160) }; }
  console.log(k, out[k].status || out[k].error);
}
fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
await browser.close();
