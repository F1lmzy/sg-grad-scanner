#!/usr/bin/env python3
"""Accenture CXS with locationCountry facet for Singapore."""
import json
import os
import ssl
import sys
import urllib.request

RUN = sys.argv[1]
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
base = "https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers"
hdr = {"Content-Type": "application/json", "Accept": "application/json",
       "User-Agent": "Mozilla/5.0", "Referer": "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers"}


def post(payload):
    r = urllib.request.Request(base + "/jobs", data=json.dumps(payload).encode(), headers=hdr)
    return json.loads(urllib.request.urlopen(r, timeout=40, context=CTX).read())


d0 = post({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""})
sg_id = None
for fct in d0.get("facets") or []:
    if fct.get("facetParameter") == "locationCountry":
        for v in fct.get("values") or []:
            if "singapore" in str(v.get("descriptor")).lower():
                sg_id = v.get("id")
print("SG country facet id:", sg_id)
rows = []
if sg_id:
    for off in range(0, 120, 20):
        d = post({"appliedFacets": {"locationCountry": [sg_id]}, "limit": 20, "offset": off,
                  "searchText": ""})
        js = d.get("jobPostings", [])
        for j in js:
            rows.append({"t": j.get("title"), "p": j.get("postedOn"), "x": j.get("externalPath"),
                         "l": j.get("locationsText") or j.get("bulletFields")}) 
        if off + 20 >= d.get("total", 0):
            print("total", d.get("total"))
            break
json.dump({"sg_facet": sg_id, "rows": rows}, open(os.path.join(RUN, "accenture-sg.json"), "w"), indent=1)
for r in rows:
    print(r["p"], "|", r["t"], "|", r["x"])
