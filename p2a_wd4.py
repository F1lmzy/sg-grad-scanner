#!/usr/bin/env python3
"""Workday CXS SG enumeration (limit 20 + paging). argv[1]=out json."""
import json, sys, time, urllib.request, urllib.error

OUT = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
T = [("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc"),
     ("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon"),
     ("kla.wd1.myworkdayjobs.com", "kla", "Search", "kla")]


def post(base, hdr, p):
    req = urllib.request.Request(base + "/jobs", data=json.dumps(p).encode(), headers=hdr)
    try:
        r = urllib.request.urlopen(req, timeout=45)
        return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"_err": e.read().decode(errors="ignore")[:120]}
    except Exception as e:
        return None, {"_err": str(e)[:150]}


out = {}
for host, tenant, site, label in T:
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "total_sg": None, "jobs": [], "err": None, "mode": None}
    st, d0 = post(base, hdr, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""})
    if st != 200:
        rec["err"] = f"HTTP {st} {d0}"
        out[label] = rec; print(label, "ERR", st, d0); continue
    nested = []

    def walk(facets, parent=None):
        for f in facets:
            fp = f.get("facetParameter", parent)
            for v in f.get("values", []):
                if v.get("descriptor") == "Singapore":
                    nested.append((f.get("facetParameter", parent), v["id"]))
                if "values" in v:
                    walk([v], v.get("facetParameter", fp))
    walk(d0.get("facets", []))
    sid = nested[0][1] if nested else None
    collected = []
    if sid:
        for offset in range(0, 120, 20):
            st2, d2 = post(base, hdr, {"appliedFacets": {"locationMainGroup": [sid]}, "limit": 20,
                                       "offset": offset, "searchText": ""})
            if st2 != 200:
                rec["err"] = f"apply HTTP {st2} {d2}"
                break
            rec["mode"] = "facet"
            rec["total_sg"] = d2.get("total")
            jp = d2.get("jobPostings", [])
            collected += jp
            if len(collected) >= (rec["total_sg"] or 0) or not jp:
                break
            time.sleep(0.4)
    if not collected:
        for offset in range(0, 60, 20):
            st3, d3 = post(base, hdr, {"appliedFacets": {}, "limit": 20, "offset": offset,
                                       "searchText": "Singapore"})
            if st3 != 200:
                rec["err"] = f"search HTTP {st3} {d3}"
                break
            rec["mode"] = "search"
            jp = [j for j in d3.get("jobPostings", [])
                  if "singapore" in (j.get("locationsText") or "").lower()]
            collected += jp
            if not d3.get("jobPostings"):
                break
            time.sleep(0.4)
    for j in collected:
        rec["jobs"].append({"t": j.get("title"), "loc": j.get("locationsText"),
                            "path": j.get("externalPath"), "posted": j.get("postedOn")})
    out[label] = rec
    print(label, "mode=", rec["mode"], "total_sg=", rec["total_sg"], "jobs=", len(rec["jobs"]), rec["err"] or "")
json.dump(out, open(OUT, "w"), indent=1)
