import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();

const TARGETS = {
  astar: 'https://careers.a-star.edu.sg/search/?q=Software%20Engineer&locationsearch=Singapore',
  am_sg: 'https://careers.appliedmaterials.com/careers/search/?q=Singapore&locationsearch=Singapore',
  accenture: 'https://www.accenture.com/sg-en/careers/jobsearch',
  alcon: 'https://alcon.wd5.myworkdayjobs.com/en-US/AlconCareers?q=Singapore',
  xiaomi: 'https://hr.xiaomi.com/campus',
  ncs: 'https://ncs.co/en-sg/careers/our-opportunities',
};

const out = {};
for (const [name, url] of Object.entries(TARGETS)) {
  const rec = { url, status: null, links: [], text: '', error: null };
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    rec.status = resp ? resp.status() : null;
    for (const lbl of ['Accept All', 'Accept all', 'Accept', 'I agree', 'Agree', 'Reject All']) {
      try {
        const b = page.locator(`button:has-text("${lbl}")`);
        if (await b.count()) { await b.first().click({ timeout: 1500 }); break; }
      } catch (e) {}
    }
    await page.waitForTimeout(9000);
    const res = await page.evaluate(() => {
      const seen = new Set(); const hits = [];
      for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
        if (!t || t.length < 4 || !/[A-Za-z]{3}/.test(t)) continue;
        if (!/job|position|career|detail|opening|search\//i.test(href)) continue;
        const key = t.slice(0, 70);
        if (seen.has(key)) continue;
        seen.add(key);
        hits.push({ t: t.slice(0, 130), href: href.slice(0, 220) });
      }
      return { hits: hits.slice(0, 200), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 5000) };
    });
    rec.links = res.hits; rec.text = res.body;
  } catch (e) {
    rec.error = String(e).slice(0, 180);
  }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + rec.links.length, 'textlen=' + rec.text.length);
}
fs.writeFileSync(process.argv[2] || '/tmp/p2b.json', JSON.stringify(out, null, 1));
await browser.close();
