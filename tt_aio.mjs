import { chromium } from 'playwright';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ userAgent: 'Mozilla/5.0 Chrome/125.0' });
const page = await ctx.newPage();
await page.goto('https://lifeattiktok.com/search', { waitUntil:'domcontentloaded', timeout:60000 }).catch(()=>{});
for(const lbl of ['Accept All','Accept']){ const b=page.locator(`button:has-text("${lbl}")`); if(await b.count()){ await b.first().click({timeout:3000}).catch(()=>{}); break; } }
await page.waitForTimeout(6000);
const E='https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts?keyword=graduate&rect_country=Singapore&limit=30&offset=0';
const res = await page.evaluate(async (E)=>{
  const out=[];
  const r=await fetch(E, {method:'POST'});
  const txt=await r.text();
  let j; try{ j=JSON.parse(txt); } catch(e){ return [{err:String(e), raw:txt.slice(0,300)}]; }
  const posts=(j.data?.job_post_list)||[];
  out.push({code:j.code, msg:j.msg, n:posts.length, has_more:j.data?.has_more, total:j.data?.total});
  for(const p of posts){
    out.push({title:p.title, loc:p.work_location||p.location||'', country:p.rect_country||p.country||'', code:p.code});
  }
  return out;
}, E);
console.log(JSON.stringify(res,null,1));
await browser.close();