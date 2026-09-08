import urllib.request, urllib.parse, re, json, sys, xml.etree.ElementTree as ET

def bing_rss(q, n=8):
    url = 'https://www.bing.com/search?format=rss&q=' + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 Windows BingBot','Accept':'application/rss+xml'})
    try:
        body = urllib.request.urlopen(req, timeout=25).read().decode('utf-8','ignore')
        out=[]
        for m in re.finditer(r'<item>(.*?)</item>', body, re.S):
            it=m.group(1)
            t=re.search(r'<title>(.*?)</title>',it,re.S)
            l=re.search(r'<link>(.*?)</link>',it,re.S)
            d=re.search(r'<description>(.*?)</description>',it,re.S)
            out.append({'title':(t.group(1) if t else ''),'url':(l.group(1) if l else ''),'desc':(d.group(1).strip() if d else '')[:200]})
        return out
    except Exception as e:
        return [{'error':str(e)[:120]}]

for q in sys.argv[1:]:
    print('==== '+q)
    for r in bing_rss(q):
        print(json.dumps(r, ensure_ascii=False))