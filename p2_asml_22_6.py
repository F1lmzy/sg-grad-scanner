#!/usr/bin/env python3
"""ASML workday site-name probing (run 22-6)."""
import json
import sys
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
CANDIDATES = ["ASML_External", "ASMLCareers", "asmlcareers", "ASML_Jobs", "Jobs",
              "Careers_at_ASML", "External_Careers", "ASML_Career", "ASML_Site",
              "ASMLCareerSite", "ASML_External_Careers"]
out = {}
for site in CANDIDATES:
    url = f"https://asml.wd3.myworkdayjobs.com/wday/cxs/asml/{site}/jobs"
    req = urllib.request.Request(url, data=json.dumps({"appliedFacets": {}, "limit": 1,
                                                       "offset": 0, "searchText": ""}).encode(),
                                 headers={"User-Agent": UA,
                                          "Content-Type": "application/json",
                                          "Referer": f"https://asml.wd3.myworkdayjobs.com/en-US/{site}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8", "ignore")
            d = json.loads(body)
            out[site] = {"status": r.status, "total": d.get("total")}
    except urllib.error.HTTPError as e:
        out[site] = {"status": e.code, "error": e.read().decode("utf-8", "ignore")[:120]}
    except Exception as e:  # noqa
        out[site] = {"status": None, "error": f"{type(e).__name__}: {e}"[:120]}
    print(site, out[site])
json.dump(out, open(sys.argv[1] + "/asml_probe.json", "w"), indent=1)
