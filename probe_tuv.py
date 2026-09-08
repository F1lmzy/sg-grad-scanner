import urllib.request
for url in ["https://jobs.tuvsud.com/search/?q=Associate","https://jobs.tuvsud.com/search/?q=Engineer"]:
  try:
    r=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=25)
    b=r.read().decode('utf-8','ignore')
    print(url[:40], r.status, len(b), 'singapore' in b.lower())
  except Exception as e:
    print(url[:40],'ERR',e)