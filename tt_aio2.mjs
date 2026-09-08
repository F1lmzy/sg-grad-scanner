import { chromium } from 'playwright';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 Chrome/125.0' });
const page = await ctx.newPage();
const kw='AIOps';
await page.goto('https://lifeattiktok.com/search?keyword='+encodeURIComponent(kw)+'&country_code=SG&limit=30&offset=0', { waitUntil:'domcontentloaded', timeout:60000 }).catch(()=>{});
for(const lbl of ['Accept All','Accept']){ const b=page.locator(`button:has-text("${lbl}")`); if(await b.count()){ await b.first().click({timeout:3000}).catch(()=>{}); break; } }
await page.waitForTimeout(9000);
const items=await page.evaluate(()=>{
  const out=[];
  for(const a of document.querySelectorAll('a[href*="/search/"]')){
    const href=a.getAttribute('href')||'';
    const full=(a.innerText||'').trim().replace(/\s+/g,' ');
    if(full && /[A-Za-z]/.test(full)) out.push({full,href});
  }
  return out;
});
const seen=new Set();
console.log('== AIOps SG ==', items.length, 'items');
for(const it of items){ if(seen.has(it.href))continue; seen.add(it.href); console.log('-',it.full.slice(0,200),'|',it.href); }
await browser.close();