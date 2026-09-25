#!/usr/bin/env python3
"""Workday CXS SG enumeration, nesting-aware. argv[1]=out json."""
import json, sys, urllib.request, urllib.error

OUT = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
TENANTS = [("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc"),
           ("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon"),
           ("kla.wd1.myworkdayjobs.com", "kla", "Search", "kla")]


def post(base, hdr, payload):
    req = urllib.request.Request(base + "/jobs", data=json.dumps(payload).encode(), headers=hdr)
    try:
        r = urllib.request.urlopen(req, timeout=45)
        return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"_err": e.read().decode(errors="ignore")[:200]}
    except Exception as e:
        return None, {"_err": str(e)[:200]}


out = {}
for host, tenant, site, label in TENANTS:
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "total_sg": None, "jobs": [], "err": None, "facet_key": None}
    st, d0 = post(base, hdr, {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if st != 200:
        rec["err"] = f"HTTP {st} {d0}"
        out[label] = rec
        print(label, "ERR", st, d0); continue

    found = []

    def walk(facets, parent_key=None):
        for f in facets:
            fp = f.get("facetParameter", parent_key)
            for v in f.get("values", []):
                if v.get("descriptor") == "Singapore" and fp and fp != "locationMainGroup":
                    found.append((fp, v["id"], f.get("descriptor")))
                if "values" in v:
                    walk([v], v.get("facetParameter", fp))

    walk(d0.get("facets", []))
    if not found:
        rec["err"] = "no Singapore facet value found"
        out[label] = rec
        print(label, "no SG facet"); continue
    key, sid, fdesc = found[0]
    rec["facet_key"] = f"{key} ({fdesc})"
    st2, d2 = post(base, hdr, {"appliedFacets": {key: [sid]}, "limit": 100, "offset": 0, "searchText": ""})
    if st2 != 200:
        rec["err"] = f"apply HTTP {st2} {d2}"
    else:
        rec["total_sg"] = d2.get("total")
        for j in d2.get("jobPostings", []):
            rec["jobs"].append({"t": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
    out[label] = rec
    print(label, "key=", rec["facet_key"], "total_sg=", rec["total_sg"], "jobs=", len(rec["jobs"]), rec["err"] or "")
json.dump(out, open(OUT, "w"), indent=1)
