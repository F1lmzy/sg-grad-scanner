#!/usr/bin/env python3
import json, re, sys, urllib.request, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except Exception as e:
        return 0, str(e)
out = {}
TARGETS = {
 "hcltech": "https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D",
 "tuvsud": "https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST",
 "arup": "https://jobs.arup.com/search/?q=&locationsearch=Singapore&joboffset=0",
}
for k, u in TARGETS.items():
    c, b = get(u)
    rows = []
    for m in re.finditer(r'href="([^"]*?/job/[^"]+?)"[^>]*>\s*([^<]{3,140}?)\s*<', b):
        rows.append((m.group(2).strip(), m.group(1)))
    seen = set(); uniq = []
    for t, h in rows:
        if h in seen: continue
        seen.add(h); uniq.append((t, h))
    out[k] = {"http": c, "n": len(uniq), "rows": uniq[:80]}
    print("=" * 14, k, c, "rows", len(uniq))
    for t, h in uniq[:60]:
        print("   ", re.sub(r"\s+", " ", t), "|", h)
    if not uniq:
        # arup alternative markup
        alt = re.findall(r'<a[^>]+href="(https://jobs\.arup\.com/jobs/[^"]+)"[^>]*>([^<]{3,120})', b)
        print("   ALT:", alt[:20])
json.dump(out, open(sys.argv[1], "w"), indent=1)
