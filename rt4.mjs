import { chromium } from 'playwright';
const UA = 'Mozilla/5.0 Chrome/125.0';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: UA, viewport:{width:1500,height:950} });
const page = await ctx.newPage();
const out=[];

async function grab(name, url, selectorRe){
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:70000}).catch(()=>{});
  for(const lbl of ['Accept All','Accept all','Accept','AGREE']){ const b=page.locator(`button:has-text("${lbl}")`); if(await b.count()){ await b.first().click({timeout:2500}).catch(()=>{}); await page.waitForTimeout(1500); break; } }
  await page.waitForTimeout(11000);
  for(let i=0;i<4;i++){ await page.mouse.wheel(0,5000).catch(()=>{}); await page.waitForTimeout(1000); }
  const info=await page.evaluate((re)=>{
    const hits=[];
    for(const a of document.querySelectorAll('a')){
      const href=a.getAttribute('href')||'';
      const t=(a.getAttribute('aria-label')||a.innerText||'').trim().replace(/\s+/g,' ');
      if(t && t.length>8 && /[A-Za-z]{4}/.test(t) && (re.test(href)||re.test(t))) hits.push({t:t.slice(0,100), h:href.slice(0,120)});
    }
    const seen=new Set(), uniq=[];
    for(const r of hits){ if(!seen.has(r.t)){ seen.add(r.t); uniq.push(r); } }
    const bodyText=document.body.innerText.replace(/\n{2,}/g,'\n');
    return {links:uniq.slice(0,35), bodyLen:bodyText.length, head:bodyText.slice(0,700)};
  }, selectorRe).catch(e=>({err:String(e)}));
  out.push({name, url, info});
  await page.goto('about:blank').catch(()=>{});
}

// Phenom: TUV SUD
await grab('TUVSUD', 'https://jobs.tuvsud.com/search/?q=Engineer&locationsearch=Singapore&searchResultView=LIST', /\/job\//);
// Phenom: Exyte
await grab('EXYTE', 'https://careers.exyte.net/global/en/search-results?locationsearch=Singapore', /\/job\//);
// SuccessFactors: Roche
await grab('ROCHE', 'https://careers.roche.com/global/en/search-results?keywords=Singapore&locationsearch=', /\/job\//);
// SF: Societe Generale
await grab('SOGGEN', 'https://careers.societegenerale.com/rechercher', /taleo|job/);
// EY
await grab('EY', 'https://careers.ey.com/ey-global/en/', /job/);

const fs=await import('fs');
fs.writeFileSync('/tmp/sg-grad-scanner-98mxioyy/rt4_out.json', JSON.stringify(out,null,1));
console.log(JSON.stringify(out,null,1).slice(0,4000));
await browser.close();