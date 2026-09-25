#!/usr/bin/env python3
"""Dump accenture/alcon/kla SG rows across several queries for manual review."""
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE


def wd(host, tenant, site, queries, pages=3):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rows = {}
    for q in queries:
        for off in range(0, 20 * pages, 20):
            try:
                r = urllib.request.Request(base + "/jobs",
                                           data=json.dumps({"appliedFacets": {}, "limit": 20,
                                                            "offset": off, "searchText": q}).encode(),
                                           headers=hdr)
                d = json.loads(urllib.request.urlopen(r, timeout=35, context=CTX).read())
            except Exception as e:  # noqa
                rows[f"{q}@{off}"] = {"error": f"{type(e).__name__}: {e}"}
                break
            for j in d.get("jobPostings", []):
                loc = str(j.get("locationsText", ""))
                if "singapore" in loc.lower() or "sg" == loc.lower():
                    rows[j.get("title") + "|" + loc + "|" + str(j.get("postedOn"))] = j.get("externalPath")
    return rows


out = {}
out["accenture_sg"] = wd("accenture.wd103.myworkdayjobs.com", "accenture", "AccentureCareers",
                         ["Singapore", "Singapore Early Career", "Singapore analyst", "Singapore associate"])
out["alcon_sg"] = wd("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon",
                     ["Singapore", "Singapore associate", "Singapore engineer", "Singapore"])
out["kla_sg"] = wd("kla.wd1.myworkdayjobs.com", "kla", "Search",
                   ["Singapore", "Singapore engineer", "Singapore associate", "Singapore junior"])
json.dump(out, open(os.path.join(RUN, "p2c-sg-rows.json"), "w"), indent=1, sort_keys=True)
for k, rows in out.items():
    print(f"== {k}: {len(rows)}")
    for t in sorted(rows):
        print("   ", t[:120])
    print()
