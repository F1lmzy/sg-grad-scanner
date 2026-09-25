#!/usr/bin/env python3
"""Phase-2A direct JSON API checks: SmartRecruiters + Workday CXS + ByteDance.
Writes results JSON to argv[1] (run dir)."""
import json, sys, urllib.request, urllib.error

OUT = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
res = {}


def get(url, headers=None, data=None, timeout=40):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return {"status": r.status, "body": r.read().decode(errors="ignore")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "body": e.read().decode(errors="ignore")[:500]}
    except Exception as e:  # noqa
        return {"status": None, "body": "", "error": str(e)[:200]}


def sr(company, label):
    r = get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings?limit=100")
    rec = {"status": r["status"], "error": r.get("error"), "total": None, "sg": []}
    if r["status"] == 200:
        try:
            d = json.loads(r["body"])
            rec["total"] = d.get("totalFound")
            for p in d.get("content", []):
                loc = p.get("location") or {}
                ctry = (loc.get("country") or "")
                city = (loc.get("city") or "")
                if "singapore" in ctry.lower() or "singapore" in city.lower():
                    rec["sg"].append({"title": p.get("name"),
                                      "id": p.get("id"),
                                      "city": city,
                                      "released": p.get("releasedDate")})
        except Exception as e:
            rec["error"] = f"parse: {e}"[:200]
    res[label] = rec
    print(label, rec["status"], rec.get("total"), "sg=", len(rec["sg"]), rec.get("error") or "")


def workday(host, tenant, site, label, search=""):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "site": site, "error": None, "total_sg": None, "jobs": []}

    def post(payload):
        return get(base + "/jobs", headers=hdr, data=json.dumps(payload).encode())

    d0 = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if d0["status"] != 200:
        rec["error"] = f"HTTP {d0['status']}: {d0['body'][:200]}"
        res[label] = rec
        print(label, "ERR", d0["status"], d0["body"][:120])
        return
    d0j = json.loads(d0["body"])
    loc_ids, ctry_ids = [], []

    def walk(facets):
        for f in facets:
            fp = f.get("facetParameter")
            for v in f.get("values", []):
                desc = v.get("descriptor", "")
                if fp == "Location_Country" and "Singapore" in desc:
                    ctry_ids.append(v["id"])
                if fp == "primaryLocation" and desc.startswith("Singapore"):
                    loc_ids.append(v["id"])
                if isinstance(v, dict) and "values" in v:
                    walk([v])

    walk(d0j.get("facets", []))
    d = None
    if loc_ids:
        d = post({"appliedFacets": {"locations": loc_ids}, "limit": 100, "offset": 0, "searchText": search})
    if (d is None or d["status"] != 200) and ctry_ids:
        d = post({"appliedFacets": {"Location_Country": ctry_ids}, "limit": 100, "offset": 0,
                  "searchText": search})
    if d is None:
        rec["error"] = f"no SG facet; total={d0j.get('total')}"
    elif d["status"] != 200:
        rec["error"] = f"HTTP {d['status']}: {d['body'][:200]}"
    else:
        dj = json.loads(d["body"])
        rec["total_sg"] = dj.get("total")
        for j in dj.get("jobPostings", []):
            rec["jobs"].append({"title": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
    res[label] = rec
    print(label, rec.get("total_sg"), rec["error"] or "", "jobs=", len(rec["jobs"]))


sr("NCS3", "ncs_smartrecruiters")

workday("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc_workday")
workday("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon_workday")

# ByteDance own API
r = get("https://jobs.bytedance.com/api/v1/search/job/posts?keyword=graduate&limit=30",
        headers={"Content-Type": "application/json",
                 "Referer": "https://jobs.bytedance.com/en/position"})
res["bytedance_api_get"] = {"status": r["status"], "body": r["body"][:800], "error": r.get("error")}
print("bytedance", r["status"], r.get("error") or r["body"][:120])

json.dump(res, open(OUT, "w"), indent=1)
print("wrote", OUT)
