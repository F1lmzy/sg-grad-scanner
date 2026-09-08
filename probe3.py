import urllib.request, json, re, sys

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'})
    try:
        return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8','ignore')
    except Exception as e:
        return 'ERR:'+str(e)[:100]

def keywords(body, kws):
    low=body.lower()
    return [k for k in kws if k in low]

# Aiper careers - check for embedded engineer
b = fetch('https://www.aiper.com/pages/careers')
print('AIPER careers len', len(b))
print(' ERR' if b.startswith('ERR') else ' keywords:', keywords(b, ['embedded','engineer','developer','software','openings','apply']))

# VIS careers
b2 = fetch('https://www.vis.com.tw/en/careers.html')
print('VIS len', len(b2), ' ERR' if b2.startswith('ERR') else ' keywords:', keywords(b2, ['singapore','engineer','furnace','etch','equipment','an-enc']))

# Element materials
b3 = fetch('https://www.element.com/careers')
print('Element len', len(b3), ' ERR' if b3.startswith('ERR') else ' keywords:', keywords(b3, ['junior','associate','graduate','engineer','singapore']))