import urllib.request, json

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return r.status, r.read().decode('utf-8','ignore')
    except Exception as e:
        return 'ERR', str(e)[:100]

def kws(body, kwlist):
    low=body.lower()
    return [k for k in kwlist if k in low]

for name,url,kw in [
  ("VIS_careers","https://www.vis.com.tw/en/careers.html",['singapore','furnace','etch','equipment','engineer']),
  ("Accenture_search","https://www.accenture.com/sg-en/careers/jobsearch?jk=&sb=0&vw=0&is_rj=0&pg=1",['software','associate','developer']),
  ("Element","https://www.element.com/careers",['associate','engineer','graduate','singapore']),
  ("Eastspring","https://www.eastspring.com/careers",['quant','analyst','associate']),
]:
    st,body = fetch(url)
    print(f'== {name}: {st} len={len(body) if isinstance(body,str) else 0}')
    if isinstance(body,str) and st!='ERR':
        print('   kws:', kws(body,kw))