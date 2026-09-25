import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 Chrome/125.0';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport:{width:1500,height:950} });
const page = await ctx.newPage();
const out={};
await page.goto('https://ntu.wd3.myworkdayjobs.com/Careers',{waitUntil:'domcontentloaded',timeout:70000}).catch(()=>{});
await page.waitForTimeout(14000);
for(let i=0;i<6;i++){ await page.mouse.wheel(0,6000).catch(()=>{}); await page.waitForTimeout(1200); }
const hits=await page.evaluate(()=>{
  const rows=[];
  for(const a of document.querySelectorAll('a')){
    const href=a.getAttribute('href')||'';
    if(/R00025752/.test(href)) rows.push({t:(a.innerText||'').trim().replace(/\s+/g,' ').slice(0,140), href});
  }
  return rows;
}).catch(e=>({err:String(e)}));
out.links=hits;
// open the detail page if found
if(hits && hits[0]){
  const url=new URL(hits[0].href,'https://ntu.wd3.myworkdayjobs.com').href;
  out.url=url;
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:70000}).catch(()=>{});
  await page.waitForTimeout(10000);
  const detail=await page.evaluate(()=>{
    const t=document.body.innerText.replace(/\n{2,}/g,'\n');
    return {len:t.length, text:t.slice(0,2600)};
  }).catch(e=>({err:String(e)}));
  out.detail=detail;
}
const fs=await import('fs');
fs.writeFileSync('/tmp/sg-grad-scanner-98mxioyy/ntu_r25752.json', JSON.stringify(out,null,1));
console.log(JSON.stringify(out,null,1).slice(0,3500));
await browser.close();