import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const captured = [];
page.on('response', async (res) => {
  const u = res.url();
  if (/search\/job\/posts/.test(u)) {
    try {
      const t = await res.text();
      if (t.startsWith('{')) captured.push(t);
    } catch (e) {}
  }
});

async function run(name, url, clicks) {
  const startIdx = captured.length;
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
  for (const lbl of ['Accept All', 'Accept all', 'Accept']) {
    try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }); break; } } catch (e) {}
  }
  await page.waitForTimeout(8000);
  for (let i = 0; i < clicks; i++) {
    let clicked = false;
    for (const sel of ['button[aria-label="next page"]', 'li[title="Next Page"]', '.next', 'a[aria-label="Next"]']) {
      try {
        const el = page.locator(sel).first();
        if (await el.count()) { await el.scrollIntoViewIfNeeded().catch(() => {}); await el.click({ timeout: 2500 }); clicked = true; break; }
      } catch (e) {}
    }
    if (!clicked) break;
    await page.waitForTimeout(4000);
  }
  const posts = [];
  for (const raw of captured.slice(startIdx)) {
    try {
      const j = JSON.parse(raw);
      for (const p of (j.data?.job_post_list || [])) {
        posts.push({ t: p.title, id: p.id, city: (p.city_info || {}).name });
      }
    } catch (e) {}
  }
  const uniq = new Map(posts.map((p) => [p.id, p]));
  fs.writeFileSync(process.argv[3] || '/tmp/bd.json',
    JSON.stringify({ name, url, n: uniq.size, posts: [...uniq.values()] }, null, 1));
  console.log(name, 'unique posts', uniq.size);
}

await run('bytedance_grad_sg', 'https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2', 8);
await browser.close();
