import { chromium } from 'playwright';
import fs from 'fs';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0', viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};
await page.goto('https://careers.shopee.sg/search?keywords=graduate', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(()=>{});
await page.waitForTimeout(12000);
const data = await page.evaluate(() => {
  const links = [];
  for (const a of document.querySelectorAll('a[href*="/job-detail/"], a[href*="position"], a[href*="J0"]')) {
    const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
    if (t.length > 4) links.push({ t: t.slice(0, 120), href: a.href });
  }
  // dedupe
  const seen = new Set(); const uniq = [];
  for (const l of links) { const k = l.t.slice(0, 50); if (!seen.has(k)) { seen.add(k); uniq.push(l); } }
  return { links: uniq, body: document.body.innerText };
});
// filter to graduate/2027 roles
const grad = data.links.filter(l => /graduate|2027|2026/i.test(l.t));
const bodyGrad = data.body.split('\n').map(s=>s.trim()).filter(s=>/graduate|2027/i.test(s) && /engineer|engineering|algorithm|data|ai|ml|backend|frontend|sre|infra|software/i.test(s));
out.gradLinks = grad;
out.bodyGrad = bodyGrad.slice(0, 60);
fs.writeFileSync('/tmp/sg-grad-scanner-g7vblugq/shopee.json', JSON.stringify(out, null, 1));
console.log('gradLinks', grad.length, 'bodyGrad', bodyGrad.length);
for (const l of grad.slice(0, 40)) console.log(' L:', l.t.slice(0, 100), '|', l.href);
for (const l of bodyGrad.slice(0, 40)) console.log(' B:', l.slice(0, 100));
await browser.close();