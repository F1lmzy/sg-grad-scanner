import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};
const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();
const url = 'https://www.accenture.com/sg-en/careers/jobsearch?jk=%22new+associate%22&loc=Singapore';
const rec = { url, status: null, text: '', items: [], error: null };
try {
  const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 70000 });
  rec.status = resp ? resp.status() : null;
  await page.waitForTimeout(15000);
  rec.items = await page.evaluate(() => {
    const out = [];
    for (const el of document.querySelectorAll('a[href*="jobdetails"], li, article')) {
      const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
      if (t && /associate|analyst|engineer/i.test(t) && t.length < 300) out.push({ href: '', text: t.slice(0, 250) });
    }
    return out.slice(0, 60);
  });
  rec.text = (await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '))).slice(0, 9000);
} catch (e) { rec.error = String(e).slice(0, 200); }
out.accenture = rec;
console.log('accenture status=', rec.status, 'items=', rec.items.length, rec.error || '');
for (const it of rec.items) console.log('  ', it.text.slice(0, 160));
console.log('TEXT:', rec.text.slice(0, 3000).replace(/\n/g, ' | '));
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
