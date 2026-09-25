import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 Chrome/125.0';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport:{width:1500,height:950} });
const page = await ctx.newPage();
const out=[];

async function links(name, url){
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:70000}).catch(()=>{});
  await page.waitForTimeout(14000);
  // scroll to bottom a few times to trigger lazy load
  for(let i=0;i<6;i++){ await page.mouse.wheel(0,6000).catch(()=>{}); await page.waitForTimeout(1200); }
  const info=await page.evaluate(()=>{
    const rows=[];
    for(const a of document.querySelectorAll('a')){
      const href=a.getAttribute('href')||'';
      if(/\/job\//.test(href)){
        const t=(a.getAttribute('aria-label')||a.innerText||'').trim().replace(/\s+/g,' ');
        if(t) rows.push({t:t.slice(0,120), h:href.slice(-40)});
      }
    }
    const seen=new Set(); const uniq=[];
    for(const r of rows){ const k=r.t+'|'+r.h; if(!seen.has(k)){seen.add(k); uniq.push(r);} }
    return uniq.slice(0,60);
  }).catch(e=>({err:String(e)}));
  out.push({name, n:Array.isArray(info)?info.length:info, info});
}

await links('NTU', 'https://ntu.wd3.myworkdayjobs.com/Careers');
await links('Synechron', 'https://synechron.wd1.myworkdayjobs.com/en-US/SynechronCareers');
await links('Keppel', 'https://keppel.wd3.myworkdayjobs.com/en-US/KeppelCareers');

const fs=await import('fs');
fs.writeFileSync('/tmp/sg-grad-scanner-98mxioyy/rt3_out.json', JSON.stringify(out,null,1));
console.log(JSON.stringify(out,null,1).slice(0,6000));
await browser.close();