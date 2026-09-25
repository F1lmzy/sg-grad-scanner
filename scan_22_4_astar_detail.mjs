import { chromium } from 'playwright';
import fs from 'fs';

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const OUT = process.argv[2];
const base = 'https://careers.a-star.edu.sg/default/job/';
const targets = [
  ['astar_1079', base + 'Junior-Systems-Engineer%2C-DxD-Hub/1079-en_GB/'],
  ['astar_1751', base + 'Junior-Optics-Engineer%2C-Integrated-Medical-Technology/1751-en_GB/'],
  ['astar_2186', base + 'Junior-Electrical-Engineer%2C-Integrated-Medical-Technology/2186-en_GB/'],
  ['astar_2952', base + 'Junior-Scientist%2C-Immunology-Diagnostics-%28Diagnostics-Development-Hub%29/2952-en_GB/'],
  ['astar_3188', base + 'Research-Engineer%2C-Device-Characterization-%28MEMS%29%2C-IME/3188-en_GB/'],
];
const browser = await chromium.launch({ headless: true });
const out = {};
for (const [name, url] of targets) {
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-SG' });
  const page = await ctx.newPage();
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(5000);
    const t = await page.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' '));
    out[name] = { url, status: resp ? resp.status() : null, text: t.slice(0, 14000) };
    console.log(name, resp ? resp.status() : null, 'len', t.length);
  } catch (e) {
    out[name] = { url, error: String(e).slice(0, 200) };
    console.log(name, 'ERR', String(e).slice(0, 120));
  }
  await ctx.close();
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
await browser.close();
