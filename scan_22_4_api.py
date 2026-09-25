#!/usr/bin/env python3
"""sg-grad-scanner v4.6 run 2026-09-22-4 Phase-2 enumeration (own-ATS APIs).

Sources: NCS SmartRecruiters full walk, TikTok careers API, NTU/DXC/Alcon/KLA
Workday CXS Singapore searches, ByteDance API probe.
Writes JSON to argv[1]; prints human summary.
"""
import json
import re
import sys
import urllib.error
import urllib.request

OUT = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

GRAD = re.compile(r"graduate|fresh grad|entry level|entry-level|junior|associate|trainee|"
                  r"no experience|new college|apprentice", re.I)
BAD = re.compile(r"intern|internship|co-op|attachment|part[- ]time|contract|temporary|"
                 r"apprentice program", re.I)

res = {}


def get(url, headers=None, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9,*/*;q=0.8"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return {"status": r.status, "body": r.read().decode("utf-8", "ignore")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "body": e.read().decode("utf-8", "ignore")[:600]}
    except Exception as e:  # noqa
        return {"status": None, "body": "", "error": f"{type(e).__name__}: {e}"[:200]}


# ---------- NCS SmartRecruiters full walk ----------
def ncs():
    rec = {"status": None, "total": None, "sg": [], "error": None}
    offset = 0
    while offset < 1000:
        r = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={offset}")
        if r["status"] != 200:
            rec["error"] = f"HTTP {r['status']} at offset {offset}: {r['body'][:200]}"
            break
        d = json.loads(r["body"])
        rec["total"] = d.get("totalFound")
        content = d.get("content", [])
        if not content:
            break
        for p in content:
            loc = p.get("location") or {}
            ctry = (loc.get("country") or "").lower()
            city = (loc.get("city") or "").lower()
            if "singapore" in ctry or "singapore" in city:
                rec["sg"].append({"title": p.get("name"), "id": p.get("id"),
                                  "released": p.get("releasedDate"),
                                  "exp": (p.get("experienceLevel") or {}).get("label")})
        offset += 100
    res["ncs"] = rec
    print("NCS: total", rec["total"], "sg", len(rec["sg"]), rec["error"] or "")


# ---------- Workday CXS ----------
def workday(host, tenant, site, label, search=""):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "site": site, "error": None, "total_sg": None, "jobs": []}

    def post(payload):
        return get(base + "/jobs", headers=hdr, data=json.dumps(payload).encode())

    d0 = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": search})
    if d0["status"] != 200:
        rec["error"] = f"HTTP {d0['status']}: {d0['body'][:200]}"
        res[label] = rec
        print(label, "ERR", d0["status"], d0["body"][:100])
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
    total = None
    jobs = []
    offset = 0
    facet_key = "locations" if loc_ids else "Location_Country"
    facet_vals = loc_ids or ctry_ids
    if not facet_vals:
        rec["error"] = f"no SG facet; total={d0j.get('total')}"
        res[label] = rec
        print(label, "NO SG FACET", d0j.get("total"))
        return
    while offset < 400:
        d = post({"appliedFacets": {facet_key: facet_vals}, "limit": 20,
                  "offset": offset, "searchText": search})
        if d["status"] != 200:
            rec["error"] = f"HTTP {d['status']} at offset {offset}"
            break
        dj = json.loads(d["body"])
        total = dj.get("total")
        posts = dj.get("jobPostings", [])
        if not posts:
            break
        for j in posts:
            jobs.append({"title": j.get("title"), "loc": j.get("locationsText"),
                         "path": j.get("externalPath"), "posted": j.get("postedOn")})
        offset += 20
    rec["total_sg"] = total
    rec["jobs"] = jobs
    res[label] = rec
    print(label, "sg_total", total, "walked", len(jobs), rec["error"] or "")


# ---------- TikTok own API ----------
def tiktok():
    rec = {"variants": []}
    url = "https://careers.tiktok.com/api/v1/search/job/posts"
    payload = {"keyword": "graduate", "limit": 50, "offset": 0,
               "job_category_id_list": [], "location_code_list": ["CT_163"],
               "subject_id_list": [], "recruitment_id_list": []}
    for host in ("careers.tiktok.com", "lifeattiktok.com", "jobs.bytedance.com"):
        u = f"https://{host}/api/v1/search/job/posts"
        r = get(u, headers={"Content-Type": "application/json",
                            "Referer": f"https://{host}/"},
                data=json.dumps(payload).encode())
        entry = {"host": host, "status": r["status"], "error": r.get("error"),
                 "n": None, "titles": [], "body_head": r["body"][:200]}
        if r["status"] == 200:
            try:
                d = json.loads(r["body"])
                data = (d.get("data") or {})
                lst = data.get("job_post_list") or data.get("jobs") or []
                entry["n"] = len(lst)
                for j in lst:
                    entry["titles"].append({
                        "title": j.get("title"),
                        "code": (j.get("job_code") or j.get("code")),
                        "loc": [c.get("name") for c in (j.get("city_list") or [])],
                        "id": j.get("id"),
                    })
            except Exception as e:  # noqa
                entry["error"] = f"parse: {e}"[:150]
        rec["variants"].append(entry)
    res["tiktok"] = rec
    for v in rec["variants"]:
        print("TikTok", v["host"], v["status"], v["n"], v["error"] or "", v["body_head"][:80])


ncs()
workday("ntu.wd3.myworkdayjobs.com", "ntu", "Careers", "ntu_workday", search="engineer")
workday("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc_workday")
workday("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon_workday")
tiktok()

json.dump(res, open(OUT, "w"), indent=1)
print("wrote", OUT)
