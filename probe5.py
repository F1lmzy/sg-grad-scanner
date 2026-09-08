import urllib.request, json

def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36','Accept':'application/json,text/html,*/*'})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        body = r.read().decode('utf-8','ignore')
        return r.status, body
    except Exception as e:
        return 'ERR', f'{type(e).__name__}:{e}'

def keywords(body, kws):
    low=body.lower()
    return [k for k in kws if k in low]

for name,url in [
  ("Viki_jobs","https://jobs.viki.com/"),
  ("Viki_gh","https://boards-api.greenhouse.io/v1/boards/viki/jobs"),
  ("Viki_gh2","https://boards-api.greenhouse.io/v1/boards/rakutenviki/jobs"),
]:
    st,body = fetch(url)
    print(f'== {name}: {st}')
    if isinstance(body,str) and st!='ERR':
        print('   keywords:', keywords(body, ['sre','data platform','software engineer','associate','singapore']))
        print('   head:', body[:200])