#!/usr/bin/env python3
"""Phenom + Arup + BIT + A*STAR static enumeration attempts."""
import json, re, sys, urllib.request, urllib.error, ssl, urllib.parse
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u, hdr=None):
    h = {"User-Agent": UA, "Accept": "text/html,application/json", "Accept-Language": "en-US,en;q=0.9"}
    if hdr: h.update(hdr)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=40, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, str(e)
def clean(h):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)

PHEN = {
 "cisco": "https://careers.cisco.com/global/en/search-results?keywords=Singapore",
 "hcltech": "https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D",
 "exyte": "https://careers.exyte.net/global/en/search-results?locationsearch=Singapore",
 "rtx": "https://careers.rtx.com/global/en/search-results?locationsearch=Singapore",
 "tuvsud": "https://jobs.tuvsud.com/search/?q=&locationsearch=Singapore&searchResultView=LIST",
 "roche": "https://careers.roche.com/global/en/search-results?keywords=Singapore",
}
out = {}
for k, u in PHEN.items():
    c, b = get(u)
    links = []
    for m in re.finditer(r'href="([^"]*?/(?:jobs?|job|careers?/job)/[^"]{3,160})"', b, re.I):
        href = m.group(1)
        if href not in links: links.append(href)
    titles = re.findall(r'data-ph-at-job-title-text="([^"]{3,120})"', b)
    out[k] = {"http": c, "len": len(b), "n_links": len(links), "links": links[:40], "titles": titles[:40],
              "text_head": clean(b)[:400]}
    print("=" * 12, k, c, "links", len(links), "phTitles", len(titles))
    for h in links[:25]: print("   ", h)
    for t in titles[:25]: print("   T:", t)

# Arup + A*STAR + BIT
for k, u in {
  "arup": "https://jobs.arup.com/search/?q=&locationsearch=Singapore",
  "astar_junior": "https://careers.a-star.edu.sg/search/?q=junior&locationsearch=",
  "astar_grad": "https://careers.a-star.edu.sg/search/?q=graduate",
  "bit_careers": "https://www.bit.com/sg/careers",
  "bwoffshore_api": "https://bwoffshore.csod.com/ux/ats/careersite/1/jobs?c=bwoffshore",
}.items():
    c, b = get(u)
    links = []
    for m in re.finditer(r'href="([^"]*?/job[s]?/[^"]{3,160})"', b, re.I):
        if m.group(1) not in links: links.append(m.group(1))
    out[k] = {"http": c, "len": len(b), "n_links": len(links), "links": links[:40], "text": clean(b)[:1500]}
    print("=" * 12, k, c, "links", len(links))
    for h in links[:25]: print("   ", h)
    if not links: print("   TEXT:", out[k]["text"][:500])
json.dump(out, open(sys.argv[1], "w"), indent=1)
