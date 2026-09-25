import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

async function text(name, url, waitMs = 12000) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(waitMs);
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '))).slice(0, 12000);
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(`${name} status=${rec.status} len=${rec.text.length} ${rec.error || ''}`);
  console.log('   ', rec.text.slice(0, 1500).replace(/\n/g, ' | '));
  await ctx.close();
}

await text('hcltech_grad_sg', 'https://careers.hcltech.com/search/?q=graduate&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D');
await text('tuvsud_grad_sg', 'https://jobs.tuvsud.com/search/?q=graduate&locationsearch=Singapore&searchResultView=LIST');
await text('arup_grad_sg', 'https://jobs.arup.com/search/?q=graduate&locationsearch=Singapore&searchResultView=LIST');
await text('augmentus', 'https://www.augmentus.tech/careers/');
await text('avetics', 'https://www.avetics.com/careers');
await text('h2games', 'https://www.h2games.com/jobs');

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
console.log('wrote', OUT);
await browser.close();
