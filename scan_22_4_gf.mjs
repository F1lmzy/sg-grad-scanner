import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const out = {};

async function grab(name, url, xhrMatch, settleMs = 9000) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const bucket = [];
  const errs = [];
  page.on('response', async (r) => {
    if (xhrMatch.some((m) => r.url().includes(m))) {
      try { bucket.push({ url: r.url(), body: (await r.text()).slice(0, 60000) }); } catch (e) {}
    }
  });
  page.on('requestfailed', (r) => errs.push(r.url().slice(0, 140) + ' ' + (r.failure()?.errorText || '')));
  const rec = { url, status: null, xhr: [], body: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept all', 'Accept All', 'Accept', 'I agree']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 2000 }).catch(() => {}); break; } } catch (e) {}
    }
    await page.waitForTimeout(settleMs);
    rec.body = (await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' '))).slice(0, 8000);
    rec.links = await page.evaluate(() => [...document.querySelectorAll('a')].map(a => a.href).filter(h => /job|position|career/i.test(h)).slice(0, 60));
  } catch (e) { rec.error = String(e).slice(0, 200); }
  rec.xhr = bucket.slice(0, 4);
  out[name] = rec;
  out[name + '_reqfail'] = errs.slice(0, 6);
  console.log(name, rec.status, 'xhr=' + bucket.length, 'err=' + (rec.error || ''), 'bodyLen=' + rec.body.length);
  await ctx.close();
}

await grab('gf_sg', 'https://careers.gf.com/careers?location=Singapore', ['/api/apply/v2/jobs', 'eightfold', 'position']);
await grab('synapxe_59966544', 'https://careers-public-healthtech-jobs.synapxe.sg/job/Senior-Systems-Analyst-Machine-Learning-Engineer-%28NGEMR%29/59966544/', ['/job/', 'api'], 5000);
await grab('ey_sg', 'https://careers.ey.com/ey/search/?q=engineer&locationsearch=Singapore', ['search', 'jobs'], 8000);

fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
