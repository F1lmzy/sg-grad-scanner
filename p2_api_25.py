#!/usr/bin/env python3
"""Probe Phenom API patterns, Arup API, A*STAR RSS."""
import json, re, sys, urllib.request, urllib.error, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u, hdr=None):
    h = {"User-Agent": UA, "Accept": "application/json, text/xml, text/html", "Accept-Language": "en-US,en;q=0.9"}
    if hdr: h.update(hdr)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=35, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, str(e)

PATTERNS = [
 "https://{h}/api/jobs?limit=50&location=Singapore",
 "https://{h}/api/apply/v2/jobs?limit=50&location=Singapore",
 "https://{h}/widgets?dnt=true",
 "https://{h}/search/?q=Singapore&searchResultView=LIST",
]
HOSTS = ["careers.cisco.com", "careers.hcltech.com", "careers.exyte.net", "jobs.tuvsud.com", "careers.roche.com"]
out = {}
for h in HOSTS:
    for p in PATTERNS:
        u = p.format(h=h)
        c, b = get(u)
        key = f"{h}|{p.split('/')[3]}"
        out[key] = {"http": c, "len": len(b), "head": re.sub(r"\s+", " ", b)[:300]}
        print(f"{key}: {c} len={len(b)} :: {out[key]['head'][:120]}")

# Arup API probes
for u in ["https://jobs.arup.com/api/jobs?location=Singapore",
          "https://jobs.arup.com/search/?q=&locationsearch=Singapore&joboffset=0",
          "https://jobs.arup.com/jobs/location/singapore"]:
    c, b = get(u)
    print("arup", u, c, len(b), re.sub(r"\s+", " ", b)[:200])

# A*STAR RSS
for kw in ["(junior)", "(graduate)", "(engineer)"]:
    u = f"https://careers.a-star.edu.sg/services/rss/job/?locale=en_GB&keywords={kw}"
    c, b = get(u)
    items = re.findall(r"<title>(.*?)</title>", b, re.S)
    out[f"astar_rss{kw}"] = {"http": c, "len": len(b), "n": len(items), "items": [re.sub(r"<[^>]+>", "", i).strip() for i in items[:60]]}
    print("=" * 10, "A*STAR RSS", kw, c, "items", len(items))
    for i in out[f"astar_rss{kw}"]["items"][:25]:
        print("   ", i)
    if c != 200: print("   ", b[:200])
json.dump(out, open(sys.argv[1], "w"), indent=1)
