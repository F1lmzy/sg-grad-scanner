import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const IDS = {
  shopee_europe_backend: '7667110388169443637',
  social_backend_a213033: '7665654221275253045',
  mlops_ads_infra: '7668636718845790469',
  search_arch_swe: '7667934860749326645',
  live_transaction_backend: '7663362103877880069',
  fullstack_social: '7665619699078678837',
};
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const out = {};
for (const [name, id] of Object.entries(IDS)) {
  const page = await ctx.newPage();
  const rec = { url: `https://lifeattiktok.com/search/${id}`, status: null, text: '', error: null };
  const caps = [];
  page.on('response', async (r) => {
    if (/job\/post/.test(r.url())) { try { const t = await r.text(); if (t.startsWith('{')) caps.push(t.slice(0, 4000)); } catch (e) {} }
  });
  try {
    const resp = await page.goto(rec.url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(9000);
    rec.text = await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 4000));
    rec.caps = caps;
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out[name] = rec;
  console.log('==', name, rec.status, rec.error || '', 'caps=' + caps.length);
  console.log(rec.text.slice(0, 700));
  await page.close();
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
