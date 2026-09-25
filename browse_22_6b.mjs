import { chromium } from 'playwright';
import fs from 'fs';

const RUN = process.argv[2];
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const out = {};

async function grab(name, url, waitMs = 9000, sel = 'a[href]') {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
  const page = await ctx.newPage();
  const rec = { url, status: null, finalUrl: null, links: [], body: '', bodyLen: 0, error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 70000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All Cookies', 'Accept All', 'Accept', 'I agree', 'OK']) {
      try { const b = page.locator(`button:has-text("${lbl}")`); if (await b.count()) { await b.first().click({ timeout: 1800 }); break; } } catch (e) {}
    }
    await page.waitForTimeout(waitMs);
    rec.finalUrl = page.url();
    const r = await page.evaluate((sel) => {
      const seen = new Set(); const hits = [];
      for (const a of document.querySelectorAll(sel)) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        const key = t.slice(0, 60); if (seen.has(key)) continue; seen.add(key);
        hits.push({ t: t.slice(0, 140), href: href.slice(0, 300) });
      }
      return { len: document.body.innerText.length, hits: hits.slice(0, 300), body: document.body.innerText.replace(/\s+/g, ' ') };
    }, sel);
    rec.bodyLen = r.len; rec.links = r.hits; rec.body = r.body.slice(0, 12000);
  } catch (e) { rec.error = 'ERR ' + String(e).slice(0, 180); }
  out[name] = rec;
  console.log(`[${name}] status=${rec.status} links=${rec.links.length} bodyLen=${rec.bodyLen} ${rec.error || ''}`);
  await ctx.close();
}

await grab('roche_cse', 'https://careers.roche.com/global/en/job/202609-122827/Customer-Success-Engineer', 10000);
await grab('roche_sps', 'https://careers.roche.com/global/en/job/202608-121105/Systems-Process-Specialist', 8000);
await grab('tuvsud_sg2', 'https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST', 12000);
await grab('arup_sg2', 'https://jobs.arup.com/search/?q=&locationsearch=Singapore', 12000);
await grab('augmentus2', 'https://www.augmentus.tech/careers/', 10000);
await grab('asml_search', 'https://www.asml.com/en/careers/find-your-job?search=Singapore', 12000);

// GF SG list walk (pages)
const gfRows = [];
const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG', timezoneId: 'Asia/Singapore' });
const gp = await ctx.newPage();
for (let start = 0; start < 160; start += 20) {
  const u = `https://careers.gf.com/careers?start=${start}&location=Singapore&sort_by=distance`;
  try {
    await gp.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await gp.waitForTimeout(4500);
    const r = await gp.evaluate(() => {
      const items = [...document.querySelectorAll('a[href*="/careers/job/"]')].map(a => {
        const card = a.closest('li,article,div[class*="position"],div[class*="job"]') || a.parentElement;
        return { href: a.href, text: ((card && card.innerText) || a.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 180) };
      });
      return items;
    });
    for (const it of r) gfRows.push(it);
    console.log('gf start', start, 'items', r.length);
  } catch (e) { console.log('gf err', start, String(e).slice(0, 110)); }
}
const seen = new Set();
out['gf_rows'] = gfRows.filter(r => { if (seen.has(r.href)) return false; seen.add(r.href); return true; });
console.log('gf unique', out['gf_rows'].length);
await ctx.close();

fs.writeFileSync(RUN + '/browser22_6b.json', JSON.stringify(out, null, 1));
console.log('wrote browser22_6b.json');
await browser.close();
