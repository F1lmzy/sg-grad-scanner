import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA });
const page = await ctx.newPage();
let cap = null;
page.on('request', r => {
  if (r.url().includes('/search/job/posts') && !cap) {
    cap = { url: r.url(), headers: r.headers(), post: r.postData() || '' };
  }
});
await page.goto('https://lifeattiktok.com/search?keyword=graduate&limit=24&offset=0', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
for (const lbl of ['Accept all', 'Accept All', 'Accept']) {
  const b = page.locator(`button:has-text("${lbl}")`);
  if (await b.count()) { await b.first().click({ timeout: 3000 }).catch(() => {}); break; }
}
await page.waitForTimeout(12000);

const res = await page.evaluate(async (cap) => {
  const out = {};
  if (!cap) { out.err = 'no capture'; return out; }
  const hdr = { ...cap.headers };
  delete hdr['content-length'];
  const doPost = async (body) => {
    const r = await fetch(cap.url, { method: 'POST', headers: hdr, body: body === undefined ? undefined : body });
    const t = await r.text();
    try { return JSON.parse(t); } catch (e) { return { RAW: t.slice(0, 120) }; }
  };
  const j = await doPost(undefined);
  out.n = ((j.data || {}).job_post_list || []).length;
  out.keys = Object.keys(j.data || {});
  out.first = ((j.data || {}).job_post_list || []).slice(0, 3);
  out.sample = ((j.data || {}).job_post_list || []).map(p => ({ code: p.code, t: p.title, city: p.city_list, tt: p.job_type_info }));
  return out;
}, cap);

const fs = await import('fs');
fs.writeFileSync(process.env.OUT || '/tmp/tt_pull3.json', JSON.stringify({ cap: cap && { url: cap.url, headers: cap.headers, post: cap.post }, res }, null, 1));
console.log('cap', cap && cap.url, 'post:', cap && cap.post);
console.log('n', res.n, 'keys', JSON.stringify(res.keys));
console.log((res.sample || []).map(x => x.code + ' | ' + x.t + ' | ' + JSON.stringify(x.city)).join('\n'));
console.log('ERR', res.RAW || res.err || '');
await browser.close();
