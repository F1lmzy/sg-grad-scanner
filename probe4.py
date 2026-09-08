import urllib.request, json, sys

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return r.status, r.read().decode('utf-8','ignore')
    except Exception as e:
        return 'ERR', str(e)[:120]

def keywords(body, kws):
    low=body.lower()
    return [k for k in kws if k in low]

for name,url in [
  ("Viki_jobs","https://jobs.viki.com/"),
  ("Viki_gh","https://boards-api.greenhouse.io/v1/boards/viki/jobs"),
  ("Viki_gh2","https://boards-api.greenhouse.io/v1/boards/rakutenviki/jobs"),
  ("Viki_workable","https://apply.workable.com/api/v1/widget/accounts/viki"),
  ("MBS_careers","https://www.marinabaysands.com/careers.html"),
]:
    st,body = fetch(url)
    print(f'== {name}: {st} len={len(body) if isinstance(body,str) else 0}')
    if isinstance(body,str) and st!= 'ERR':
        print('   keywords:', keywords(body, ['sre','data platform','software engineer','associate','singapore']))
        if body.strip().startswith('[') or body.strip().startswith('{'):
            print('   JSON head:', body[:300])