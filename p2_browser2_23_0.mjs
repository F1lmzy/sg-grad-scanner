import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const out = {};

async function check(name, url, wait = 9000) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, links: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(wait);
    const r = await page.evaluate(() => ({
      text: document.body.innerText.replace(/\s+/g, ' ').slice(0, 3500),
      links: [...document.querySelectorAll('a')].map(a => ({ t: (a.innerText || '').replace(/\s+/g, ' ').trim(), h: a.getAttribute('href') || '' })).filter(x => x.h && /job|position/i.test(x.h)).slice(0, 80),
    }));
    rec.text = r.text; rec.links = r.links;
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out[name] = rec;
  console.log(`\n[${name}] status=${rec.status} err=${rec.error} links=${rec.links.length}`);
  console.log(rec.text.slice(0, 1100));
  await ctx.close();
}

await check('tuvsud_search', 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&num=100');
await check('espressif_grad', 'https://www.espressif.com/en/join-us/job-search?field_job_classification_tid%5B0%5D=2563');
await check('applied_sg', 'https://jobs.appliedmaterials.com/search-jobs/Singapore?fl=6252001');

fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
await browser.close();
