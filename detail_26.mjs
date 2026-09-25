import { chromium } from 'playwright';
import fs from 'fs';

const RUN = '/home/kavin/.hermes/cache/scratch/sg-grad-scanner-knzxentg';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const TARGETS = {
  bwo_193: 'https://bwoffshore.csod.com/ux/ats/careersite/1/home/requisition/193?c=bwoffshore',
  alcon_48928: 'https://alcon.wd5.myworkdayjobs.com/en-US/careers_alcon/job/Tuas-Singapore/Senior-Associate--Data-Analytics-and-Machine-Learning_R-2026-48928-1',
  alcon_49543: 'https://alcon.wd5.myworkdayjobs.com/en-US/careers_alcon/job/Tuas-Singapore/Associate--Automation---Control-Engineering_R-2026-49543-1',
};
const browser = await chromium.launch({ headless: true });
const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, text: '' };
  let ctx;
  try {
    ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 1000 } });
    const page = await ctx.newPage();
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 55000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(9000);
    rec.text = await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 7000));
  } catch (e) {
    rec.error = String(e).slice(0, 200);
  } finally { if (ctx) await ctx.close().catch(() => {}); }
  out[name] = rec;
  console.log('===', name, rec.status, rec.error || '');
  console.log((rec.text || '').slice(0, 2200));
  console.log();
}
fs.writeFileSync(`${RUN}/detail_26.json`, JSON.stringify(out, null, 1));
await browser.close();
