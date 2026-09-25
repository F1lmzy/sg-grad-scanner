#!/usr/bin/env python3
"""Fetch Singtel shortlist JDs and extract eligibility signals (run 22-6)."""
import json
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
IDS = {
    "assoc_eng_1367606566": "/job/Associate-Engineer-Sing/1367606566/",
    "network_test_auto_1366910766": "/job/Network-Test-&-Automation-Engineer-Sing/1366910766/",
    "fde_1365680766": "/job/Forward-Deployed-Engineer-Sing/1365680766/",
    "assoc_eng_tier15_1366418066": "/job/Associate-Engineer-%28Tier-1_5%29-Sing/1366418066/",
    "ott_devops_1367353966": "/job/OTT-Service-Integration-&-DevOps-Engineer-Sing/1367353966/",
    "optical_planning_1366736766": "/job/Optical-Network-Planning-Associate-Sing/1366736766/",
    "biz_testing_release_1365219266": "/job/Associate%2C-Business-Testing-&-Release-Management-Sing/1365219266/",
    "critical_fac_1362794866": "/job/Critical-Facilities-Operations-&-Incident-Response-Engineer-%28Data-Centre%29-Sing/1362794866/",
    "eg_desktop_949606410": "/job/EG-Desktop-Engineer-SSOE-%28OST2%29-Sing/949606410/",
    "fusion_poly_1059566966": "/job/Software-Engineer-%28Fusion-Poly-Graduate-Programme%29-Sing/1059566966/",
}


def fetch(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept": "text/html",
                              "Accept-Language": "en-SG,en;q=0.9"}), timeout=45) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:200]


out = {}
for label, path in IDS.items():
    st, body = fetch("https://groupcareers.singtel.com" + path)
    txt = re.sub(r"<script.*?</script>", " ", body, flags=re.S | re.I)
    txt = re.sub(r"<style.*?</style>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"&amp;", "&", txt)
    txt = re.sub(r"&nbsp;?", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    # trim the header chrome: start from 'Apply now'
    i = txt.find("Apply now")
    core = txt[i:] if i > 0 else txt
    sents = re.findall(r"[^.]*?(?:year|years|experience|fresh|graduate|diploma|"
                       r"degree|contract|permanent|full[- ]time|temporary|no experience)"
                       r"[^.]*\.", core, re.I)
    rec = {"status": st, "len": len(txt), "date": (re.search(r"Date: ([0-9]{1,2} \w+ [0-9]{4})", txt) or [None, None])[1],
           "loc": (re.search(r"Location: ([^ ]+.*?)(?: Company|$)", txt) or [None, None])[1],
           "signals": [s.strip()[:220] for s in sents][:14], "text": core[:2600]}
    out[label] = rec
    print("\n#####", label, st, rec["date"], "|", rec["loc"])
    for s in rec["signals"]:
        print("   -", s)

json.dump(out, open(RUN + "/singtel_jd.json", "w"), indent=1)
print("\nwrote singtel_jd.json")
