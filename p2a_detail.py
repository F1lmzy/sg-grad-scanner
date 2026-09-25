#!/usr/bin/env python3
"""Fetch candidate job detail pages; extract text + JSON-LD. argv[1]=out json."""
import json, sys, urllib.request, urllib.error, re

OUT = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
URLS = {
    "tuvsud_cyber_6904": "https://jobs.tuvsud.com/job/Cybersecurity-Engineer/6904-en_US",
    "tuvsud_polymer_5514": "https://jobs.tuvsud.com/job/Engineer-%28Polymer-Testing%29/5514-en_US",
    "tuvsud_climatic_7191": "https://jobs.tuvsud.com/job/Higher-Associate-Engineer-%28Climatic-Lab%29/7191-en_US",
    "singtel_servicedesk_1329905466": "https://groupcareers.singtel.com/job/Associate-Engineer%2C-Service-Desk-%28Networks%29-Sing/1329905466/",
    "synapxe_net_59885544": "https://careers-public-healthtech-jobs.synapxe.sg/job/Assistant-Lead-Engineer-_Net-%28Software-Engineering%29/59885544/",
}
out = {}
for k, u in URLS.items():
    rec = {"url": u, "status": None, "error": None, "jsonld": None, "text": ""}
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html"})
        r = urllib.request.urlopen(req, timeout=45)
        rec["status"] = r.status
        html = r.read().decode("utf-8", errors="ignore")
        m = re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S)
        rec["jsonld"] = [x.strip()[:1500] for x in m][:3]
        txt = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', html, flags=re.S)
        txt = re.sub(r'<[^>]+>', ' ', txt)
        txt = re.sub(r'&nbsp;', ' ', txt)
        txt = re.sub(r'\s+', ' ', txt)
        rec["text"] = txt[:6000]
    except urllib.error.HTTPError as e:
        rec["status"] = e.code
        rec["error"] = e.read().decode(errors="ignore")[:200]
    except Exception as e:
        rec["error"] = str(e)[:200]
    out[k] = rec
    print(k, rec["status"], rec["error"] or "", "textlen", len(rec["text"]))
json.dump(out, open(OUT, "w"), indent=1)
