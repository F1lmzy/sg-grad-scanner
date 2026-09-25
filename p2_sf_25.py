#!/usr/bin/env python3
import json, re, sys, urllib.request, urllib.error, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u, hdr=None):
    h = {"User-Agent": UA, "Accept": "application/json, text/html"}
    if hdr: h.update(hdr)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=40, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:300]
    except Exception as e:
        return 0, str(e)

# 1. Infineon Eightfold domain discovery
c, b = get("https://www.infineon.com/cms/en/careers/jobsearch/?search=Singapore")
dom = re.findall(r'"(?:domain|domainName)"\s*:\s*"([^"]+)"', b)[:5]
api = re.findall(r'https://[^"\']*pcsx[^"\']*', b)[:5]
print("infineon domain hints:", dom, api)
for d in ["infineon.com", "infineon"]:
    c2, b2 = get(f"https://www.infineon.com/api/pcsx/search?domain={d}&query=graduate&start=0&location=Singapore&sort_by=timestamp")
    print("infineon pcsx", d, c2, b2[:200])
    if c2 == 200 and b2.strip().startswith("{"):
        dd = json.loads(b2)
        print("count", dd.get("data", {}).get("count"))
        for p in dd.get("data", {}).get("positions", [])[:40]:
            print("  ", p.get("name"), "|", [x.get("name") if isinstance(x, dict) else x for x in (p.get("locations") or [])], "|", p.get("postedTs"), "|", p.get("id"))
        break

# 2. SF boards: parse HTML rows
SF = {
 "singtel": "https://groupcareers.singtel.com/search/?q=Associate%20Engineer&location=Singapore",
 "synapxe": "https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc",
 "ey": "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc",
 "astar": "https://careers.a-star.edu.sg/search/?q=junior",
}
for k, u in SF.items():
    c, b = get(u)
    rows = re.findall(r'href="(/job/[^"]+)"[^>]*>\s*([^<]{3,120})', b)
    print("=" * 12, k, c, "rows:", len(rows))
    for h, t in rows[:40]:
        print("   ", t.strip(), "|", h)
    if not rows:
        # look for JSON embedded
        m = re.findall(r'(?:jobTitle|title)"\s*:\s*"([^"]{3,90})"', b)[:20]
        print("   jsonish titles:", m[:20])
