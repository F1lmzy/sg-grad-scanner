#!/usr/bin/env python3
"""Try facet-key variants + searchText fallback for Workday SG enumeration."""
import json, sys, urllib.request, urllib.error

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
    rec = {"variants": {}, "total_sg": None, "jobs": [], "err": None}
    st, d0 = post(base, hdr, {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if st != 200:
        rec["err"] = f"HTTP {st}"
        out[label] = rec; print(label, "ERR", st); continue
    nested = []

    def walk(facets, parent=None):
        for f in facets:
            fp = f.get("facetParameter", parent)
            for v in f.get("values", []):
                if v.get("descriptor") == "Singapore":
                    nested.append((f.get("facetParameter", parent), parent, v["id"]))
                if "values" in v:
                    walk([v], v.get("facetParameter", fp))
    walk(d0.get("facets", []))
    if not nested:
        rec["err"] = "no SG value"
        out[label] = rec; print(label, "no SG"); continue
    child_key, parent_key, sid = nested[0]
    cands = [("locationMainGroup", sid), (child_key, sid), ("locationCountry", sid), ("locations", sid)]
    ok = False
    for k, vid in cands:
        st2, d2 = post(base, hdr, {"appliedFacets": {k: [vid]}, "limit": 100, "offset": 0, "searchText": ""})
        rec["variants"][k] = st2
        if st2 == 200:
            rec["total_sg"] = d2.get("total"); rec["facet_used"] = k
            for j in d2.get("jobPostings", []):
                rec["jobs"].append({"t": j.get("title"), "loc": j.get("locationsText"),
                                    "path": j.get("externalPath"), "posted": j.get("postedOn")})
            ok = True
            break
    if not ok:
        st3, d3 = post(base, hdr, {"appliedFacets": {}, "limit": 100, "offset": 0, "searchText": "Singapore"})
        if st3 == 200:
            rec["search_total"] = d3.get("total")
            for j in d3.get("jobPostings", []):
                if "singapore" in (j.get("locationsText") or "").lower():
                    rec["jobs"].append({"t": j.get("title"), "loc": j.get("locationsText"),
                                        "path": j.get("externalPath"), "posted": j.get("postedOn")})
        else:
            rec["err"] = f"search HTTP {st3} {d3}"
    out[label] = rec
    print(label, "facet_used=", rec.get("facet_used"), "total_sg=", rec["total_sg"],
          "jobs=", len(rec["jobs"]), "variants=", rec["variants"], rec["err"] or "")
json.dump(out, open(OUT, "w"), indent=1)
