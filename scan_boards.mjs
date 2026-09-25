import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};

async function renderBoard(name, url, waitMs = 10000) {
  const rec = { url, apis: [], text: '' };
  const listener = async (res) => {
    const u = res.url();
    if (/api\/v1\/search\/job\/posts|search\/job|job\/posts/i.test(u)) {
      try {
        const t = await res.text();
        if (t.startsWith('{')) rec.apis.push({ u: u.slice(0, 130), body: t.slice(0, 120000) });
      } catch (e) {}
    }
  };
  page.on('response', listener);
  try {
    const r = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = r ? r.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }); break; } } catch (e) {}
    }
    await page.waitForTimeout(waitMs);
    rec.text = await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 4000));
  } catch (e) { rec.error = String(e).slice(0, 160); }
  page.off('response', listener);
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'apis=' + rec.apis.length);
}

await renderBoard('tiktok_grad', 'https://careers.tiktok.com/search?keywords=graduate&location=Singapore');
await renderBoard('bytedance_grad', 'https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2');
await renderBoard('ey_early', 'https://eyglobal.yello.co/job_boards/c1riT--B2O-KySgYWsZO1Q');
await renderBoard('amat_sg', 'https://careers.appliedmaterials.com/careers?q=&locationsearch=Singapore');

fs.writeFileSync(process.argv[2] || '/tmp/boards.json', JSON.stringify(out, null, 1));
await browser.close();
