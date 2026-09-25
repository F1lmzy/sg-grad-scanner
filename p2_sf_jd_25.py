#!/usr/bin/env python3
"""Fetch SF JD pages for candidate roles; extract requirements + posted date."""
import json, re, sys, urllib.request, urllib.error, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html"}), timeout=40, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, str(e)
def clean(h):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    for a, b in [("&amp;", "&"), ("&nbsp;", " "), ("&#39;", "'"), ("&quot;", '"'), ("&gt;", ">"), ("&lt;", "<")]:
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t)

CANDS = {
 "singtel_tier2": "https://groupcareers.singtel.com/job/Engineer-%28Tier-2%29-Sing/1366418466/",
 "singtel_tier15": "https://groupcareers.singtel.com/job/Associate-Engineer-%28Tier-1.5%29-Sing/1366418066/",
 "singtel_ae_1367606566": "https://groupcareers.singtel.com/job/Associate-Engineer-Sing/1367606566/",
 "singtel_neteng": "https://groupcareers.singtel.com/job/Network-Engineer-Sing/1367739366/",
 "singtel_cyber": "https://groupcareers.singtel.com/job/Cyber-Security-Engineer-Sing/1367736766/",
 "singtel_swe": "https://groupcareers.singtel.com/job/Software-Engineer-Sing/1328548666/",
 "singtel_mule": "https://groupcareers.singtel.com/job/System-Integration-Engineer-%28Mulesoft%29-Sing/1363233766/",
 "kpmg_ai_coe": "https://careers.kpmg.com.sg/job/AI-Centre-of-Excellence%2C-Full-Stack-Engineer-%28Generative-AI%29/45552144/",
 "kpmg_fs_tech_ga": "https://careers.kpmg.com.sg/job/Consulting%2C-Financial-Services-Technology-%7C-Graduate-Associate-2027/58748844/",
 "synapxe_bizanalyst": "https://careers-public-healthtech-jobs.synapxe.sg/job/Assoc-Business-Analyst-Electronic-Medical-Record-%28EMR%29-systems-%28NGEMR%29/59282244/",
}
out = {}
for k, u in CANDS.items():
    c, b = get(u)
    t = clean(b) if c == 200 else b
    date = re.search(r"Date:\s*([0-9A-Za-z ,/]{4,30})", t)
    req_lines = re.findall(r"[^.]{0,120}(?:\d+\s*[-–to]{0,4}\s*\d*\s*(?:\+)?\s*(?:years|yrs)|fresh grad|no experience|entry level|recent graduate)[^.]{0,120}\.", t, re.I)
    out[k] = {"http": c, "url": u, "date": date.group(1) if date else None, "len": len(t),
              "req": req_lines[:8], "snippet": t[:600], "tail": t[-1500:]}
    print("=" * 12, k, "http", c, "date", out[k]["date"])
    for r in out[k]["req"]:
        print("   REQ:", r.strip()[:260])
    if c != 200: print("   ", t[:150])
json.dump(out, open(sys.argv[1], "w"), indent=1)
