#!/usr/bin/env python3
"""Workday CXS enum: dump facet params + jobs via searchText fallback."""
import json, sys, urllib.request, urllib.error

OUT = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
TENANTS = [("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc"),
           ("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon")]


def post(base, hdr, payload):
    req = urllib.request.Request(base + "/jobs", data=json.dumps(payload).encode(), headers=hdr)
    try:
        r = urllib.request.urlopen(req, timeout=40)
        return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"_err": e.read().decode(errors="ignore")[:300]}
    except Exception as e:
        return None, {"_err": str(e)[:200]}


out = {}
for host, tenant, site, label in TENANTS:
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"facets": [], "sg_titles": [], "total_sg": None, "err": None}
    st, d0 = post(base, hdr, {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if st != 200:
        rec["err"] = f"HTTP {st} {d0}"
        out[label] = rec
        print(label, "ERR", st); continue
    for f in d0.get("facets", []):
        fp = f.get("facetParameter")
        vals = [v.get("descriptor") for v in f.get("values", [])][:8]
        rec["facets"].append({"param": fp, "desc": f.get("descriptor"), "values": vals})
    st2, d2 = post(base, hdr, {"appliedFacets": {}, "limit": 100, "offset": 0, "searchText": "Singapore"})
    if st2 == 200:
        rec["total_sg"] = d2.get("total")
        for j in d2.get("jobPostings", []):
            if "singapore" in (j.get("locationsText") or "").lower():
                rec["sg_titles"].append({"t": j.get("title"), "loc": j.get("locationsText"),
                                         "path": j.get("externalPath"), "posted": j.get("postedOn")})
    else:
        rec["err"] = f"search HTTP {st2}"
    out[label] = rec
    print(label, "total_sg=", rec["total_sg"], "jobs=", len(rec["sg_titles"]))
    for f in rec["facets"][:12]:
        print("   facet", f["param"], f["values"][:5])
json.dump(out, open(OUT, "w"), indent=1)
