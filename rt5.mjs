import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 Chrome/125.0';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport:{width:1500,height:950} });
const page = await ctx.newPage();
const out=[];

async function grab(name, url, kwRe){
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:65000}).catch(()=>{});
  for(const lbl of ['Accept All','Accept all','Accept']){ const b=page.locator(`button:has-text("${lbl}")`); if(await b.count()){ await b.first().click({timeout:2500}).catch(()=>{}); await page.waitForTimeout(1200); break; } }
  await page.waitForTimeout(10000);
  const info=await page.evaluate((re)=>{
    const txt=document.body.innerText;
    const lines=txt.split('\n').map(s=>s.trim()).filter(s=>s && s.length>5 && re.test(s));
    return {bodyLen:txt.length, matches:[...new Set(lines)].slice(0,25)};
  }, kwRe).catch(e=>({err:String(e)}));
  out.push({name, url, info});
  await page.goto('about:blank').catch(()=>{});
}

await grab('ACCENTURE', 'https://www.accenture.com/sg-en/careers/jobsearch', /software|campus|graduate|associate|analyst/i);
await grab('GIC', 'https://www.gic.com.sg/careers/', /analyst|associate|assistant|analyst|quant|trainee/i);
await grab('HARBOURVEST', 'https://www.harbourvest.com/careers', /analytics|associate|engineer|analyst/i);
await grab('AIRETEC', 'https://www.airetec.com/careers', /engineer|junior|careers/i);

const fs=await import('fs');
fs.writeFileSync('/tmp/sg-grad-scanner-98mxioyy/rt5_out.json', JSON.stringify(out,null,1));
console.log(JSON.stringify(out,null,1).slice(0,4500));
await browser.close();