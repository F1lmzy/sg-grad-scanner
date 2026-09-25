import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 }, locale: 'en-SG' });
const page = await ctx.newPage();

const TARGETS = {
  abaxx_com: 'https://abaxx.com/careers',
  abaxx_com_home: 'https://abaxx.com/',
  abaxx_gh: 'https://boards-api.greenhouse.io/v1/boards/abaxxtech/jobs',
  abaxx_gh2: 'https://boards-api.greenhouse.io/v1/boards/abaxx/jobs',
  abaxx_lever: 'https://api.lever.co/v0/postings/abaxx?mode=json',
  abaxx_workable: 'https://apply.workable.com/api/v1/widget/accounts/abaxx',
  astar_ok: 'https://careers.a-star.edu.sg/',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(4000);
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 6000))).trim();
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'len=' + rec.text.length);
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
