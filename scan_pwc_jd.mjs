import { chromium } from 'playwright';
import fs from 'fs';
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1400, height: 950 } });
const page = await ctx.newPage();
const out = {};
const urls = {
  pwc_risk_ai: 'https://pwc.wd3.myworkdayjobs.com/en-US/Global_Campus_Careers/job/Singapore/Risk-Services---Risk-AI-Services-Associate--July-2027-Intake-_741174WD',
  pwc_cyber_test: 'https://pwc.wd3.myworkdayjobs.com/en-US/Global_Campus_Careers/job/Singapore/Risk-Services---Cyber-Security-Testing-Associate---July-2027-Intake_740909WD',
  synapxe_hap_ds: 'https://careers-public-healthtech-jobs.synapxe.sg/job/SeptOct-2026-Assoc-Data-Science-Analyst-%28HealthTech-Associate-Programme%29/59894644/',
};
for (const [k, u] of Object.entries(urls)) {
  try {
    const r = await page.goto(u, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(9000);
    out[k] = { url: u, status: r ? r.status() : null,
               text: await page.evaluate(() => document.body.innerText.replace(/\s+/g, ' ').slice(0, 5000)) };
  } catch (e) { out[k] = { url: u, error: String(e).slice(0, 160) }; }
  console.log(k, out[k].status || out[k].error);
}
fs.writeFileSync(process.argv[2], JSON.stringify(out, null, 1));
await browser.close();
