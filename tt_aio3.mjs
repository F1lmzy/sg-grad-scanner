import { chromium } from 'playwright';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 Chrome/125.0' });
const page = await ctx.newPage();
async function grab(keyword, loc){
  await page.goto('https://lifeattiktok.com/search?keyword='+encodeURIComponent(keyword)+'&country_code='+encodeURIComponent(loc)+'&limit=50&offset=0', { waitUntil:'domcontentloaded', timeout:60000 }).catch(()=>{});
  for(const lbl of ['Accept All','Accept']){ const b=page.locator(`button:has-text("${lbl}")`); if(await b.count()){ await b.first().click({timeout:2500}).catch(()=>{}); break; } }
  await page.waitForTimeout(8000);
  const items=await page.evaluate(()=>{
    const out=[];
    for(const a of document.querySelectorAll('a[href*="/search/"]')){
      const href=a.getAttribute('href')||'';
      const full=(a.innerText||'').trim().replace(/\s+/g,' ');
      if(full && /[A-Za-z]/.test(full)) out.push({full,href});
    }
    return out;
  });
  console.log('== '+keyword+' / '+loc+' == '+items.length+' items');
  const seen=new Set();
  for(const it of items){ if(seen.has(it.href))continue; seen.add(it.href); console.log('-',it.full.slice(0,220),'|',it.href); }
}
await grab('Graduate','Singapore');
await grab('AIOps','Singapore');
await grab('Video and Edge','Singapore');
await browser.close();