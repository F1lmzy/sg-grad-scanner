import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 }, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const page = await ctx.newPage();

const TARGETS = {
  abaxx_tech: 'https://abaxx.tech/',
  abaxx_careers: 'https://abaxx.tech/careers',
  amphenol_cs: 'https://www.amphenol-cs.com/careers',
  xiaomi_careers: 'https://careers.mi.com/',
  astar_search: 'https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore',
  airetec: 'https://airetec.com.sg/',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, anchors: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 50000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree', 'OK']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1500 }).catch(() => {}); } } catch (e) {}
    }
    await page.waitForTimeout(7000);
    await page.evaluate(() => window.scrollBy(0, 2000)).catch(() => {});
    await page.waitForTimeout(2000);
    const res = await page.evaluate(() => {
      const seen = new Set(); const rows = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 3) continue;
        if (!/career|job|position|opening|apply/i.test(href + ' ' + t)) continue;
        const key = (t + href).slice(0, 150);
        if (seen.has(key)) continue;
        seen.add(key);
        rows.push({ t: t.slice(0, 110), href: href.slice(0, 240) });
      }
      return { rows: rows.slice(0, 120), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 9000) };
    });
    rec.anchors = res.rows; rec.text = res.body;
  } catch (e) { rec.error = String(e).slice(0, 180); }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'anchors=' + rec.anchors.length, 'textlen=' + rec.text.length);
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
