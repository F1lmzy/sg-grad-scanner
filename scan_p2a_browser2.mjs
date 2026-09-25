import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();

const TARGETS = {
  tiktok: 'https://careers.tiktok.com/search?keywords=graduate&location=Singapore',
  bytedance: 'https://jobs.bytedance.com/en/position?keywords=graduate&location=CT_163&type=2',
  augmentus: 'https://www.augmentus.tech/careers/',
  synapxe: 'https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore',
  dxc: 'https://dxctechnology.wd1.myworkdayjobs.com/en-US/DXCJobs?q=Singapore',
  rtx: 'https://careers.rtx.com/global/en/job/01847809/Operations-Engineering-Associate',
  ncs: 'https://www.ncs.co/en-sg/careers/',
  xiaomi: 'https://careers.mi.com/',
  accenture: 'https://www.accenture.com/sg-en/careers/jobsearch?jk=&sb=1&vw=1&is_rj=0&pg=1',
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
    await page.waitForTimeout(10000);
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
      return { hits: hits.slice(0, 200), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 6000) };
    });
    rec.links = res.hits; rec.text = res.body;
  } catch (e) {
    rec.error = String(e).slice(0, 180);
  }
  out[name] = rec;
  console.log(name, rec.status, rec.error || '', 'links=' + rec.links.length, 'textlen=' + rec.text.length);
}
fs.writeFileSync(process.argv[2] || '/tmp/p2a2.json', JSON.stringify(out, null, 1));
await browser.close();
