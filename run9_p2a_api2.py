#!/usr/bin/env python3
"""NCS full pagination + Workday via searchText + KLA host probe."""
import json
import os
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def fetch(url, headers=None, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json", "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}

# --- NCS SmartRecruiters full walk
sg = []
err = None
for off in (0, 100, 200, 300, 400, 500):
    st, body = fetch(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}")
    if st != 200:
        err = f"HTTP {st} offset={off}: {body[:150]}"
        break
    d = json.loads(body)
    content = d.get("content", [])
    if not content:
        break
    for p in content:
        loc = p.get("location") or {}
        ctry = (loc.get("country") or "").lower()
        city = (loc.get("city") or "").lower()
        if "singapore" in ctry or "singapore" in city:
            sg.append({"title": p.get("name"), "id": p.get("id"), "released": p.get("releasedDate"),
                       "type": (p.get("typeOfEmployment") or {}).get("label")})
out["ncs_sg"] = {"count": len(sg), "error": err, "rows": sg}
print("NCS SG rows", len(sg), err or "")

# --- Workday: searchText approach
def wd(host, tenant, site, label, search="Singapore"):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "site": site, "error": None, "jobs": []}
    st, body = fetch(base + "/jobs", headers=hdr,
                     data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0,
                                      "searchText": search}).encode())
    if st != 200:
        rec["error"] = f"HTTP {st}: {body[:200]}"
    else:
        d = json.loads(body)
        rec["total"] = d.get("total")
        for j in d.get("jobPostings", []):
            rec["jobs"].append({"title": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
    out[label] = rec
    print("==", label, st, rec.get("error") or f"total={rec.get('total')} jobs={len(rec['jobs'])}")
    return rec


wd("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc_wd")
wd("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon_wd")
wd("kla.wd1.myworkdayjobs.com", "kla", "Search", "kla_wd_maybe_search")

json.dump(out, open(os.path.join(RUN, "phase2a_api2.json"), "w"), indent=1)
print("wrote phase2a_api2.json")
