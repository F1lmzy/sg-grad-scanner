#!/usr/bin/env python3
"""Run 2026-09-26-4: enumerate Workday CXS boards for Singapore rows."""
import json, re, sys, urllib.request, urllib.error

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

BOARDS = {
    "dbs": ("dbs.wd3.myworkdayjobs.com", "dbs", "DBS_Careers"),
    "equinix": ("equinix.wd1.myworkdayjobs.com", "equinix", "External"),
    "marinabaysands": ("marinabaysands.wd102.myworkdayjobs.com", "marinabaysands", "External"),
    "proofpoint": ("proofpoint.wd5.myworkdayjobs.com", "proofpoint", "proofpointcareers"),
    "rockwellautomation": ("rockwellautomation.wd1.myworkdayjobs.com", "rockwellautomation", "External_Rockwell_Automation"),
    "alcon": ("alcon.wd5.myworkdayjobs.com", "alcon", "careers"),
    "pwc": ("pwc.wd3.myworkdayjobs.com", "pwc", "Global_Campus_Careers"),
}

def post(host, tenant, site, payload):
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": UA, "Referer": f"https://{host}/en-US/{site}"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_err": f"HTTP {e.code}", "_body": e.read().decode(errors="ignore")[:200]}
    except Exception as e:
        return {"_err": f"{type(e).__name__}: {e}"}

def sg_facets(facets, acc):
    for f in facets or []:
        fp = f.get("facetParameter")
        for v in f.get("values", []):
            d = v.get("descriptor", "") or ""
            if fp == "Location_Country" and "Singapore" in d:
                acc.setdefault("country", []).append(v["id"])
            if fp == "locations" and d.startswith("Singapore"):
                acc.setdefault("locations", []).append(v["id"])
            if isinstance(v, dict) and "values" in v:
                sg_facets([v], acc)

out = {}
for name, (host, tenant, site) in BOARDS.items():
    d0 = post(host, tenant, site, {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if "_err" in d0:
        out[name] = {"error": d0}
        print(f"## {name}: {d0}")
        continue
    acc = {}
    sg_facets(d0.get("facets", []), acc)
    shots = []
    for key in ("locations", "country"):
        for fid in acc.get(key, []):
            p = {"appliedFacets": {key: [fid]}, "limit": 100, "offset": 0, "searchText": ""}
            d = post(host, tenant, site, p)
            if "_err" not in d and d.get("total", 0) > 0:
                shots = d.get("jobPostings", [])
                out[name] = {"total_sg": d.get("total"), "facet": {key: fid},
                             "rows": [{"t": j.get("title"), "l": j.get("locationsText"),
                                       "p": j.get("externalPath"), "on": j.get("postedOn")} for j in shots]}
                break
        if shots:
            break
    if not shots:
        out[name] = {"error": "no SG facet", "total_all": d0.get("total"), "facets_present": [f.get("facetParameter") for f in d0.get("facets", [])]}
    print(f"## {name}: {json.dumps(out[name])[:6000]}")
    print()

json.dump(out, open(sys.argv[1], "w"), indent=1)
