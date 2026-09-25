#!/usr/bin/env python3
"""Phase-2 fixups: robust Workday walk, Phenom retry, SF date-sorted first page,
KPMG site discovery. Usage: p2_fix_23_0.py <RUN_DIR>"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
out = {}


def fetch(url, headers=None, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:200]


def wd(label, host, tenant, site, cap=400):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "site": site, "jobs": [], "total": None, "mode": None, "error": None}

    def post(payload):
        return fetch(base + "/jobs", headers=hdr, data=json.dumps(payload).encode())

    st, body = post({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Singapore"})
    mode = "searchText"
    if st != 200:
        rec["error"] = f"HTTP {st} searchText: {body[:150]}"
        rec["status"] = st
        out[label] = rec
        print(f"[{label}] FAIL {rec['error']}")
        return rec
    d0 = json.loads(body)
    total = d0.get("total")
    rec["total"] = total
    rec["status"] = st
    rec["mode"] = mode
    if total:
        for j in d0.get("jobPostings", []):
            rec["jobs"].append({"title": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
    offset = 20
    while total and len(rec["jobs"]) < min(total, cap):
        st, body = post({"appliedFacets": {}, "limit": 20, "offset": offset,
                         "searchText": "Singapore"})
        if st != 200:
            rec["error"] = f"HTTP {st} at offset {offset}"
            break
        dj = json.loads(body)
        posts = dj.get("jobPostings", [])
        if not posts:
            break
        for j in posts:
            rec["jobs"].append({"title": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
        offset += 20
    out[label] = rec
    print(f"[{label}] status={st} total={total} rows={len(rec['jobs'])} err={rec['error']}")
    return rec


print("--- Workday (searchText=Singapore fallback walk) ---")
wd("wd_mbs", "marinabaysands.wd102.myworkdayjobs.com", "marinabaysands", "External", 400)
wd("wd_dxc", "dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", 200)
wd("wd_kla", "kla.wd1.myworkdayjobs.com", "kla", "Search", 200)
wd("wd_keppel", "keppel.wd3.myworkdayjobs.com", "keppel", "KeppelCareers", 300)
wd("wd_rakuten", "rakuten.wd1.myworkdayjobs.com", "rakuten", "RakutenVikiSingapore", 60)
wd("wd_asml", "asml.wd3.myworkdayjobs.com", "asml", "ASML", 100)

print("--- Phenom retries ---")
for label, host, lang in (("hcltech", "careers.hcltech.com", "en_global"),
                          ("tuvsud", "jobs.tuvsud.com", "en_US"),
                          ("roche", "careers.roche.com", "en_global"),
                          ("cisco", "careers.cisco.com", "en_global")):
    for tag, sel, pid in (("sg", {"country": ["Singapore"]}, "page20"),
                          ("all", {}, "page20"),
                          ("sg11", {"country": ["Singapore"]}, "page11")):
        payload = {"lang": lang, "deviceType": "desktop", "country": "global",
                   "pageName": "search-results", "ddoKey": "refineSearch", "sortBy": "",
                   "subsearch": "", "from": 0, "jobs": True, "counts": True,
                   "all_fields": ["category", "country", "state", "city", "type"],
                   "size": 100, "clicks": 0, "isSliderEnable": False, "pageId": pid,
                   "siteType": "external", "keywords": "", "global": False,
                   "selected_fields": sel, "sort": [{"order": "desc", "field": "dateCreated"}],
                   "locationData": {}}
        st, body = fetch(f"https://{host}/widgets",
                         headers={"Content-Type": "application/json",
                                  "Referer": f"https://{host}/search/?q="},
                         data=json.dumps(payload).encode())
        rec = {"status": st, "total": None, "jobs": [], "error": None, "sel": sel, "pageId": pid}
        try:
            j = json.loads(body)
            data = j.get("refineSearch") or j.get("data") or {}
            rec["total"] = data.get("totalHits")
            jl = data.get("jobs") or (data.get("data") or {}).get("jobs") or []
            for x in jl:
                rec["jobs"].append({"title": x.get("title"), "city": x.get("city"),
                                    "country": x.get("country"), "id": x.get("jobId"),
                                    "posted": x.get("postedDate"), "type": x.get("type")})
            if not rec["jobs"] and st != 200:
                rec["error"] = f"HTTP {st}"
        except Exception as e:  # noqa
            rec["error"] = f"nonjson: {body[:160]}"
        out[f"phenom_{label}_{tag}"] = rec
        print(f"[phenom_{label}_{tag}] status={st} total={rec['total']} rows={len(rec['jobs'])} "
              f"err={rec['error']}")
        if rec["jobs"]:
            break

print("--- SF date-sorted first pages ---")
for label, url in {
    "singtel_new": "https://groupcareers.singtel.com/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc&num=25",
    "synapxe_new": "https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc&num=25",
    "gic_new": "https://careers.gic.com.sg/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc&num=25",
    "ey_new": "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc&num=25",
    "arup_new": "https://jobs.arup.com/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc&num=25",
    "kpmg_search": "https://careers.kpmg.com.sg/search/?q=&locationsearch=Singapore",
    "kpmg_root": "https://careers.kpmg.com.sg/",
}.items():
    st, body = fetch(url)
    titles = re.findall(r'class="jobTitle-link"[^>]*>(.*?)</a>', body, re.S)
    rows = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t)).strip()[:120] for t in titles]
    links = re.findall(r'href="(/job/[^"]+)"', body)
    out["sf_" + label] = {"status": st, "bodylen": len(body), "titles": rows[:40],
                          "links": links[:40]}
    print(f"[{label}] status={st} len={len(body)} rows={len(rows)}")
    for t in rows[:25]:
        print("    ", t)
    for l in links[:10]:
        print("     L", l)

json.dump(out, open(os.path.join(RUN, "phase2_fix.json"), "w"), indent=1)
print("wrote phase2_fix.json")
