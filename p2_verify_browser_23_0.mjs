import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const out = {};

async function check(name, url) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG' });
  const page = await ctx.newPage();
  const rec = { url, status: null, title: '', text: '', apply: null, error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(6000);
    rec.title = await page.title();
    rec.text = (await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 1800)));
    rec.apply = await page.evaluate(() => {
      const a = [...document.querySelectorAll('a')].map(x => (x.innerText || '').trim()).filter(t => /apply/i.test(t));
      return a.slice(0, 5);
    });
  } catch (e) { rec.error = String(e).slice(0, 200); }
  out[name] = rec;
  console.log(`\n[${name}] status=${rec.status} err=${rec.error}\ntitle=${rec.title}\n${rec.text.slice(0, 900)}\napply=${JSON.stringify(rec.apply)}`);
  await ctx.close();
}

await check('ncs_sr', 'https://jobs.smartrecruiters.com/NCS3/6000000001428909--nov-2026-jan-2027-intake-ai-software-engineer-nucleus-graduate-programme-');
await check('ncs_own', 'https://www.ncs.co/careers/job-details/?jobSource=sm&jobId=6000000001428909');
await check('interfood', 'https://www.interfood.com/en/careers/all-vacancies/');

fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
await browser.close();
