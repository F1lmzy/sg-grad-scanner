#!/usr/bin/env python3
"""Run 2026-09-26-4c: Workday CXS boards, searchText=Singapore, limit 20, paged."""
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
}

def post(host, tenant, site, offset=0):
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": offset,
                       "searchText": "Singapore"}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA,
        "Referer": f"https://{host}/en-US/{site}"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_err": f"HTTP {e.code}: {e.read().decode(errors='ignore')[:120]}"}
    except Exception as e:
        return {"_err": f"{type(e).__name__}: {e}"}

out = {}
for name, (host, tenant, site) in BOARDS.items():
    rows, total, off = [], None, 0
    while off < 120:
        d = post(host, tenant, site, off)
        if "_err" in d:
            if off == 0:
                out[name] = {"error": d["_err"]}
                print(f"## {name}: {d['_err']}")
            break
        total = d.get("total")
        posts = d.get("jobPostings", [])
        if not posts:
            break
        rows += [{"t": j.get("title"), "l": j.get("locationsText"), "p": j.get("externalPath"),
                  "on": j.get("postedOn")} for j in posts
                 if "singapore" in (j.get("locationsText") or "").lower()]
        if len(posts) < 20:
            break
        off += 20
    if name not in out:
        out[name] = {"total_search": total, "sg_rows": rows}
        print(f"## {name}: total={total} sg_rows={len(rows)}")
        for r in rows:
            print("   ", r["t"], "|", r["l"], "|", r["on"], "|", r["p"])

json.dump(out, open(sys.argv[1], "w"), indent=1)
