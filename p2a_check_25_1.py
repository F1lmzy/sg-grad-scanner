#!/usr/bin/env python3
"""Phase-2A checks for the first 15 registered leads: API where known, else HTTP fetch.
Writes RUN_DIR/p2a-results.json and per-company check payloads RUN_DIR/check-<n>.json.
Usage: p2a_check.py RUN_DIR
"""
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def req(url, headers=None, data=None, timeout=35, method=None):
    h = {"User-Agent": UA, "Accept": "text/html,application/json,*/*"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:2000]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


def norm(s):
    return "".join(ch.lower() for ch in s if ch.isalnum())


results = {}


def record(label, company, roles, ok, err, detail):
    results[label] = {"company": company, "success": ok, "error": err,
                      "detail": detail, "roles": roles}


# --- 1. NCS (SmartRecruiters NCS3) ---
def ncs():
    code, body = req("https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100")
    hits, total = [], None
    if code == 200:
        try:
            d = json.loads(body)
            total = d.get("totalFound")
            for p in d.get("content", []):
                loc = p.get("location") or {}
                if "singapore" in norm(str(loc.get("country", "")) + str(loc.get("city", ""))):
                    hits.append({"id": p.get("id"), "title": p.get("name"),
                                 "released": p.get("releasedDate")})
        except Exception as e:  # noqa
            record("ncs", "NCS Group", [], False, f"parse error: {e}", "")
            return
        record("ncs", "NCS Group", [], True, None,
               f"SmartRecruiters NCS3 HTTP 200, totalFound={total}, singapore_rows={len(hits)}")
    else:
        record("ncs", "NCS Group", [], False, f"HTTP {code}: {str(body)[:150]}", "")


# --- 2/3. Greenhouse boards ---
def gh(slug, company, label):
    code, body = req(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    if code != 200:
        record(label, company, [], False, f"HTTP {code}: {str(body)[:150]}", "")
        return
    try:
        jobs = json.loads(body).get("jobs", [])
    except Exception as e:  # noqa
        record(label, company, [], False, f"parse error: {e}", "")
        return
    sg = [j["title"] for j in jobs if "singapore" in str(j.get("location", {})).lower()]
    record(label, company, [], True, None,
           f"greenhouse board HTTP 200, open={len(jobs)}, singapore={len(sg)}")


# --- 6/15. Phenom ---
def phenom(url, company, label):
    code, body = req(url, headers={"Accept": "text/html"})
    ok = code == 200 and len(body) > 5000
    title_hit = "job" in body.lower()
    record(label, company, [], ok,
           None if ok else f"HTTP {code}: {str(body)[:150]}",
           f"phenom render HTTP {code}, bytes={len(body)}, json_api={'/widgets' in body or 'jobs' in body.lower()}")


# --- 7. Workday PwC ---
def workday(tenant, wd, site, company, label, queries):
    base = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{tenant}.{wd}.myworkdayjobs.com/en-US/{site}"}
    seen, total = [], None
    for q in queries:
        code, body = req(base + "/jobs",
                         headers=hdr,
                         data=json.dumps({"appliedFacets": {}, "limit": 20,
                                          "offset": 0, "searchText": q}).encode())
        if code != 200:
            record(label, company, [], False, f"HTTP {code}: {str(body)[:150]}", "")
            return
        try:
            d = json.loads(body)
        except Exception as e:  # noqa
            record(label, company, [], False, f"parse error: {e}", "")
            return
        total = d.get("total", total)
        for j in d.get("jobPostings", []):
            if "singapore" in str(j.get("locationsText", "")).lower():
                seen.append(f"{j.get('title')} | {j.get('externalPath')} | {j.get('postedOn')}")
    record(label, company, [], True, None,
           f"workday CXS HTTP 200 (site {site}), total={total}, sg_rows={len(set(seen))}",
           )


# --- plain web fetch ---
def web(url, company, label):
    code, body = req(url, headers={"Accept": "text/html"})
    ok = code == 200
    record(label, company, [], ok,
           None if ok else f"HTTP {code}: {str(body)[:150]}",
           f"HTTP {code}, bytes={len(body)}")


ncs()
gh("govtech", "GovTech Singapore", "govtech")
gh("maybellquantum", "Maybell Quantum", "maybell")

# TikTok
code, body = req("https://careers.tiktok.com/api/v1/public/supplier/search/job/posts",
                 headers={"Content-Type": "application/json",
                          "website-path": "/en",
                          "Referer": "https://careers.tiktok.com/search?location=Singapore"},
                 data=json.dumps({"keyword": "graduate", "limit": 30, "offset": 0,
                                  "job_category_id_list": [], "location_code_list": ["CT_163"]}).encode())
record("tiktok", "TIKTOK PTE. LTD.", [], False if code != 200 else True,
       None if code == 200 else f"HTTP {code}: {str(body)[:200]}",
       f"supplier search API HTTP {code}, bytes={len(body)}")

web("https://www.aiper.com/pages/careers", "AIPER GLOBAL PTE. LTD.", "aiper")
phenom("https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D",
       "HCLTech", "hcltech")
workday("pwc", "wd3", "Global_Campus_Careers", "PwC Singapore", "pwc",
        ["Singapore graduate", "Singapore associate", "Singapore"])
web("https://www.talentsis.com/", "TALENTSIS PTE. LTD.", "talentsis")
web("https://jobs.arup.com/search/?q=&locationsearch=Singapore", "ARUP SINGAPORE PRIVATE LIMITED", "arup")
web("https://www.augmentus.tech/careers/", "AUGMENTUS PTE. LTD.", "augmentus")
web("https://www.avetics.com/careers", "AVETICS GLOBAL PTE. LTD.", "avetics")
web("https://www.bit.com/sg/careers-students", "BIT Official", "bit")
web("https://bwoffshore.csod.com/ux/ats/careersite/1/home?c=bwoffshore", "BW Offshore", "bwoffshore")

# ByteDance
code, body = req("https://jobs.bytedance.com/api/v1/search/job/posts",
                 headers={"Content-Type": "application/json",
                          "Referer": "https://jobs.bytedance.com/en/position"},
                 data=json.dumps({"keyword": "graduate", "limit": 30, "offset": 0,
                                  "city_list": ["Singapore"], "job_category_id_list": [],
                                  "portal_type": 6}).encode())
record("bytedance", "BYTEDANCE PTE. LTD.", [], code == 200,
       None if code == 200 else f"HTTP {code}: {str(body)[:200]}",
       f"bytedance search API HTTP {code}, bytes={len(body)}")

web("https://careers.rtx.com/global/en/job/01847809/Operations-Engineering-Associate",
    "Collins Aerospace", "rtx")

with open(os.path.join(RUN, "p2a-results.json"), "w") as fh:
    json.dump(results, fh, indent=1, sort_keys=True)

n = 0
for label, r in results.items():
    n += 1
    payload = {"company": r["company"], "roles": [], "success": r["success"], "error": r["error"]}
    with open(os.path.join(RUN, f"check-{n:02d}-{label}.json"), "w") as fh:
        json.dump(payload, fh, indent=1)

for label, r in results.items():
    print(f"{label:12s} ok={r['success']} {r['detail'][:110]} {('ERR=' + str(r['error'])[:80]) if r['error'] else ''}")
