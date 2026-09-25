import { chromium } from 'playwright';
import fs from 'fs';
const RUN = process.argv[2];
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const out = {};
async function tuvsudP3() {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { status: null, body: '', links: [], error: null };
  try {
    const resp = await page.goto('https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST&pageNumber=2', { waitUntil: 'domcontentloaded', timeout: 70000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(9000);
    const r = await page.evaluate(() => ({ body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 5000), links: [...document.querySelectorAll('a[href*="/job/"]')].map(a => ({ t: a.innerText.trim().slice(0, 90), h: a.getAttribute('href') })) }));
    rec.body = r.body; rec.links = r.links;
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out.tuvsud_p3 = rec; console.log('[tuvsud_p3]', rec.status, (rec.links || []).length, rec.error || '');
  await ctx.close();
}
async function asmlSG() {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { status: null, body: '', links: [], error: null, clicked: false };
  try {
    const resp = await page.goto('https://www.asml.com/en/careers/find-your-job', { waitUntil: 'domcontentloaded', timeout: 70000 });
    rec.status = resp ? resp.status() : null;
    await page.waitForTimeout(8000);
    // click the Singapore location filter
    for (const sel of ['text=Singapore', 'label:has-text("Singapore")', 'a:has-text("Singapore")', 'button:has-text("Singapore")']) {
      try {
        const el = page.locator(sel).first();
        if (await el.count()) { await el.click({ timeout: 4000 }); rec.clicked = true; break; }
      } catch (e) {}
    }
    await page.waitForTimeout(9000);
    const r = await page.evaluate(() => ({
      body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 6000),
      links: [...document.querySelectorAll('a[href*="/careers/find-your-job/"]')].map(a => ({ t: a.innerText.trim().replace(/\s+/g, ' ').slice(0, 130), h: a.getAttribute('href') })),
    }));
    rec.body = r.body.slice(0, 3000); rec.links = r.links.slice(0, 60);
  } catch (e) { rec.error = String(e).slice(0, 160); }
  out.asml_sg = rec; console.log('[asml_sg]', rec.status, 'clicked', rec.clicked, (rec.links || []).length, rec.error || '');
  await ctx.close();
}
await tuvsudP3();
await asmlSG();
fs.writeFileSync(RUN + '/browser22_6d.json', JSON.stringify(out, null, 1));
console.log('wrote browser22_6d.json');
await browser.close();
