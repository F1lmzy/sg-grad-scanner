#!/usr/bin/env python3
import json, re, sys, urllib.request, urllib.error, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, str(e)
def clean(h):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    for a, b in [("&amp;", "&"), ("&nbsp;", " "), ("&#39;", "'"), ("&quot;", '"')]:
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t)

URLS = {
 "astar_2671": "https://careers.a-star.edu.sg/default/job/Research-Officer-%28CW-Lab%29%2C-IMCB/2671-en_GB/",
 "astar_2921": "https://careers.a-star.edu.sg/default/job/Research-Officer-%28Institute-for-Human-Development-and-Potential%29/2921-en_GB/",
 "astar_3267": "https://careers.a-star.edu.sg/default/job/Research-Officer%2C-Bioinformatics-%28Institute-for-Human-Development-&-Potential-A%2ASTAR%29/3267-en_GB/",
 "astar_774": "https://careers.a-star.edu.sg/default/job/Laboratory-Officer-%28SRAARM%29%2C-SIMTech/774-en_GB/",
 "augmentus_index": "https://www.augmentus.tech/careers/",
 "augmentus_aistrat": "https://www.augmentus.tech/careers/ai-strategy-associate/",
}
out = {}
for k, u in URLS.items():
    c, b = get(u)
    t = clean(b) if c == 200 else b
    if k == "augmentus_index":
        roles = re.findall(r'href="(/careers/[^"]+)"[^>]*>\s*([^<]{3,120})', b)
        out[k] = {"http": c, "roles": roles}
        print("=" * 12, k, c, "roles", len(roles))
        for h, ttl in roles: print("   ", ttl.strip()[:60], "|", h)
        continue
    i = t.find("Job Description")
    if i < 0: i = t.find("Job Description / Responsibilities")
    if i < 0: i = t.find("Responsibilities")
    out[k] = {"http": c, "len": len(t), "date": (re.search(r"Date:\s*([0-9A-Za-z ,/]{4,30})", t) or [None])[0] if re.search(r"Date:\s*([0-9A-Za-z ,/]{4,30})", t) else None,
              "jd": t[i:i + 2200] if i >= 0 else t[:1500]}
    print("=" * 12, k, c, "|", out[k]["date"])
    print(out[k]["jd"][:1600])
    print()
json.dump(out, open(sys.argv[1], "w"), indent=1)
