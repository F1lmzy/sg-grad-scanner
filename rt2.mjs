import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 Chrome/125.0';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport:{width:1500,height:950} });
const page = await ctx.newPage();
const out=[];

async function workdayText(name, url, filterRe){
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:70000}).catch(()=>{});
  await page.waitForTimeout(12000);
  const info=await page.evaluate((re)=>{
    const txt=document.body.innerText;
    const lines=txt.split('\n').map(s=>s.trim()).filter(s=>s && re.test(s));
    const uniq=[...new Set(lines)];
    return {bodyLen:txt.length, sample:uniq.slice(0,40), hasJobLinks:document.querySelectorAll('a[href*="job"]').length};
  }, filterRe).catch(e=>({err:String(e)}));
  out.push({name, info});
}

// NTU
await workdayText('NTU', 'https://ntu.wd3.myworkdayjobs.com/Careers', /research associate|associate|scientist|engineer|researcher/i);
// Keppel
await workdayText('Keppel', 'https://keppel.wd3.myworkdayjobs.com/en-US/KeppelCareers', /graduate|associate|engineer|junior/i);
// Synechron - junior/data engineer
await workdayText('Synechron', 'https://synechron.wd1.myworkdayjobs.com/en-US/SynechronCareers', /junior|data eng|graduate/i);

const fs=await import('fs');
fs.writeFileSync('/tmp/sg-grad-scanner-98mxioyy/rt2_out.json', JSON.stringify(out,null,1));
console.log(JSON.stringify(out,null,1).slice(0,5000));
await browser.close();