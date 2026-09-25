import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};
const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();

const targets = [
  ['known_chatbot', 'https://careers.shopee.sg/job-detail/J02170656/1'],
  ['known_bsdp', 'https://careers.shopee.sg/job-detail/127962'],
  ['search_136805', 'https://careers.shopee.sg/job-detail/J02192133/1?channel=10001'],
  ['search_135593', 'https://careers.shopee.sg/job-detail/J02172090/1?channel=10001'],
  ['search_128020', 'https://careers.shopee.sg/job-detail/J02048325/1?channel=10001'],
  ['search_136805_num', 'https://careers.shopee.sg/job-detail/136805'],
];

for (const [name, url] of targets) {
  const rec = { url, status: null, text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(8000);
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '))).slice(0, 14000);
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(`${name} status=${rec.status} len=${rec.text.length} ${rec.error || ''}`);
  console.log('   ', rec.text.slice(0, 500).replace(/\n/g, ' | '));
}

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
console.log('wrote', OUT);
await browser.close();
