#!/usr/bin/env python3
"""Phase-2B enumeration of registered manual-lookup lead boards."""
import json
import os
import re
import ssl
import sys
import urllib.error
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
        return e.code, e.read().decode(errors="ignore")[:600]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}

# --- Infineon (Eightfold pcsx) ---
code, body = req("https://jobs.infineon.com/api/pcsx/search?domain=infineon.com&query=&location=Singapore&start=0&num=100&sort_by=timestamp",
                 headers={"Accept": "application/json"})
inf = {"http": code}
if code == 200:
    try:
        d = json.loads(body)
        rows = (d.get("data") or {}).get("positions") or []
        inf["count"] = (d.get("data") or {}).get("count")
        inf["titles"] = [{"t": r.get("name"), "loc": r.get("location"), "id": r.get("id")} for r in rows]
    except Exception as e:  # noqa
        inf["error"] = f"parse {e}"
else:
    inf["error"] = str(body)[:200]
out["infineon"] = inf

# --- Accenture (Workday CXS) ---
base = "https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers"
hdr = {"Content-Type": "application/json", "Accept": "application/json",
       "Referer": "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers"}
acc = {"http": None, "rows": []}
for q in ["Singapore graduate", "Singapore associate", "Singapore engineer"]:
    code, body = req(base + "/jobs", headers=hdr,
                     data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0,
                                      "searchText": q}).encode())
    acc["http"] = code
    if code != 200:
        acc["error"] = str(body)[:200]
        break
    d = json.loads(body)
    for j in d.get("jobPostings", []):
        if "singapore" in str(j.get("locationsText", "")).lower():
            acc["rows"].append({"t": j.get("title"), "p": j.get("externalPath"),
                                "posted": j.get("postedOn")})
out["accenture"] = acc

# --- Applied Materials (Radancy) ---
code, body = req("https://jobs.appliedmaterials.com/api/jobs?keywords=&location=Singapore&page=1&limit=100&sortBy=relevance")
am = {"http": code}
if code == 200:
    try:
        d = json.loads(body)
        jobs = d.get("jobs") or []
        am["count"] = len(jobs)
        am["titles"] = [{"t": j.get("title"), "loc": j.get("location"), "id": j.get("id") or j.get("jobId")}
                        for j in jobs]
    except Exception as e:  # noqa
        am["error"] = f"parse {e} raw={str(body)[:150]}"
else:
    am["error"] = str(body)[:200]
out["applied_materials"] = am

# --- A*STAR (SF) ---
code, body = req("https://careers.a-star.edu.sg/search/?q=junior&locationsearch=")
ast = {"http": code, "bytes": len(body or "")}
ast["titles_found"] = sorted(set(re.findall(r"Junior[A-Za-z ,()\-]{0,60}", body or "")))[:20]
out["astar"] = ast

# --- JPMorgan (Oracle Cloud recruiting API) ---
jurl = ("https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
        "?onlyData=true&expand=requisitionList.secondaryLocations,flexFieldsFacet.values"
        "&finder=findReqs;siteNumber=CX_1001,facetsList=LOCATIONS%3BWORK_LOCATIONS%3BWORKPLACE_TYPES%3B"
        "TITLES%3BCATEGORIES%3BORGANIZATIONS%3BPOSTING_DATES%3BFLEX_FIELDS,limit=100,"
        "locationId=300000000404501,keyword=Singapore,sortBy=POSTING_DATES_DESC")
code, body = req(jurl, headers={"Accept": "application/json"})
jp = {"http": code}
if code == 200:
    try:
        d = json.loads(body)
        items = (d.get("items") or [{}])[0]
        reqs = items.get("requisitionList") or []
        jp["count"] = items.get("TotalJobsCount")
        jp["titles"] = [{"t": r.get("Title"), "id": r.get("Id")} for r in reqs]
    except Exception as e:  # noqa
        jp["error"] = f"parse {e} raw={str(body)[:150]}"
else:
    jp["error"] = str(body)[:200]
out["jpmorgan"] = jp

# --- ABeam (JazzHR applytojob) ---
code, body = req("https://abeamconsultingsingapore.applytojob.com/apply/")
ab = {"http": code, "bytes": len(body or "")}
ab["titles"] = sorted(set(re.findall(r'class="job-title"[^>]*>\s*([^<]{3,90})', body or "")))[:30]
if not ab["titles"]:
    ab["titles"] = sorted(set(re.findall(r"<a[^>]*>\s*([A-Z][A-Za-z0-9 ,()\-/&]{6,80})\s*</a>", body or "")))[:30]
out["abeam"] = ab

json.dump(out, open(os.path.join(RUN, "p2b-enum.json"), "w"), indent=1, sort_keys=True)
for k, v in out.items():
    print(k, json.dumps(v, ensure_ascii=False)[:600], "\n")
