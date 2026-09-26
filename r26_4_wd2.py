#!/usr/bin/env python3
"""Run 2026-09-26-4b: Workday CXS boards, searchText=Singapore."""
import json, sys, urllib.request, urllib.error

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

BOARDS = {
    "dbs": ("dbs.wd3.myworkdayjobs.com", "dbs", "DBS_Careers"),
    "equinix": ("equinix.wd1.myworkdayjobs.com", "equinix", "External"),
    "marinabaysands": ("marinabaysands.wd102.myworkdayjobs.com", "marinabaysands", "External"),
    "proofpoint": ("proofpoint.wd5.myworkdayjobs.com", "proofpoint", "proofpointcareers"),
    "rockwellautomation": ("rockwellautomation.wd1.myworkdayjobs.com", "rockwellautomation",
                           "External_Rockwell_Automation"),
    "rakutenviki": ("rakuten.wd1.myworkdayjobs.com", "rakuten", "RakutenVikiSingapore"),
}

def post(host, tenant, site, search="Singapore", limit=100, offset=0):
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"appliedFacets": {}, "limit": limit, "offset": offset, "searchText": search}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_err": f"HTTP {e.code}", "_body": e.read().decode(errors="ignore")[:200]}
    except Exception as e:
        return {"_err": f"{type(e).__name__}: {e}"}

out = {}
for name, (host, tenant, site) in BOARDS.items():
    d = post(host, tenant, site)
    if "_err" in d:
        out[name] = {"error": d}
        print(f"## {name}: {d['_err']}")
        continue
    rows = [{"t": j.get("title"), "l": j.get("locationsText"), "p": j.get("externalPath"),
             "on": j.get("postedOn")} for j in d.get("jobPostings", [])]
    out[name] = {"total": d.get("total"), "rows": rows}
    print(f"## {name}: total={d.get('total')}")
    for r in rows:
        print("   ", r["t"], "|", r["l"], "|", r["on"], "|", r["p"])

json.dump(out, open(sys.argv[1], "w"), indent=1)
