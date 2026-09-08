import urllib.request, urllib.parse, re, json, sys

def bing(q, n=6):
    url = 'https://www.bing.com/search?q=' + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36','Accept-Language':'en-US,en;q=0.9'})
    try:
        body = urllib.request.urlopen(req, timeout=25).read().decode('utf-8','ignore')
        links = re.findall(r'<h2><a href="([^"]+)"[^>]*>(.*?)</a></h2>', body)
        out=[]
        for href,txt in links[:n]:
            t = re.sub(r'<[^>]+>','',txt)
            out.append({'title':t,'url':href})
        return out
    except Exception as e:
        return [{'error':str(e)[:100]}]

for q in sys.argv[1:]:
    print('====',q)
    for r in bing(q):
        print(json.dumps(r))