import urllib.request, json, sys

def probe(url, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        body = r.read()
        return r.status, len(body), body.decode('utf-8','ignore')
    except Exception as e:
        return 'ERR', str(e)[:100], ''

targets = json.load(open(sys.argv[1]))
for name,url in targets.items():
    st,ln,body = probe(url)
    print(f'== {name}: {st} len={ln}', flush=True)
    if st==200:
        low=body.lower()
        for kw in ['graduate','associate','data scientist','ai factory','software engineer','joining']:
            if kw in low:
                print(f'   contains: {kw}', flush=True)