#!/usr/bin/env python3
"""Targeted parses: NCS newest SG rows, Shopee ATS SG walk, Accenture SG rows."""
import json
import os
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


def get(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    try:
        resp = urllib.request.urlopen(urllib.request.Request(url, headers=h),
                                      timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def post(url, payload, headers=None, timeout=60):
    h = {"User-Agent": UA, "Content-Type": "application/json",
         "Accept": "application/json"}
    if headers:
        h.update(headers)
    try:
        resp = urllib.request.urlopen(
            urllib.request.Request(url, data=json.dumps(payload).encode(),
                                   headers=h, method="POST"),
            timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


out = {}

# ---- NCS full board, newest first ----
jobs, off = [], 0
while True:
    code, body = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}")
    if code != 200 or not body.strip().startswith("{"):
        break
    d = json.loads(body)
    c = d.get("content", [])
    if not c:
        break
    for j in c:
        loc = j.get("location") or {}
        if (loc.get("country") or "").lower() not in ("sg", "singapore"):
            continue
        jobs.append({"id": j.get("id"), "name": j.get("name"),
                     "released": j.get("releasedDate"), "ref": j.get("refNumber"),
                     "type": (j.get("typeOfEmployment") or {}).get("label"),
                     "exp": (j.get("experienceLevel") or {}).get("label"),
                     "dept": (j.get("department") or {}).get("label")})
    off += 100
    if off > 900:
        break
jobs.sort(key=lambda j: (j.get("released") or ""), reverse=True)
out["ncs_sg"] = {"n": len(jobs), "newest": jobs[:40]}

# ---- Shopee ATS walk (Singapore = city_id 25) ----
rows, off, total = [], 0, None
while off < 3000:
    code, body = get(f"https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=50&offset={off}")
    if code != 200 or not body.strip().startswith("{"):
        out["shopee_err"] = {"off": off, "http": code, "head": body[:200]}
        break
    d = json.loads(body)
    data = d.get("data") or {}
    total = data.get("total", total)
    lst = data.get("job_list") or []
    if not lst:
        break
    for j in lst:
        if j.get("city_id") == 25:
            rows.append({"job_id": j.get("job_id"), "name": j.get("job_name"),
                         "dept": j.get("department_id"),
                         "level": j.get("job_level_id") or j.get("level_id"),
                         "type": j.get("employment_id"),
                         "updated": j.get("update_time") or j.get("updated_at")})
    off += 50
out["shopee_sg"] = {"total_list": total, "n": len(rows),
                    "rows": rows[:400],
                    "keys": sorted((json.loads(body).get("data", {}).get("job_list") or [{}])[0].keys())}

# ---- Accenture SG rows ----
code, body = post("https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers/jobs",
                  {"appliedFacets": {}, "limit": 20, "offset": 0,
                   "searchText": "Singapore"},
                  headers={"Referer": "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers"})
acc = []
if code == 200 and body.strip().startswith("{"):
    d = json.loads(body)
    total_acc = d.get("total")
    off = 0
    while off < 2000:
        c2, b2 = post("https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers/jobs",
                      {"appliedFacets": {}, "limit": 20, "offset": off,
                       "searchText": "Singapore"},
                      headers={"Referer": "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers"})
        if c2 != 200:
            break
        dd = json.loads(b2)
        ps = dd.get("jobPostings", [])
        if not ps:
            break
        for j in ps:
            acc.append({"t": j.get("title"), "path": j.get("externalPath"),
                        "posted": j.get("postedOn")})
        off += 20
        if off >= (total_acc or 0):
            break
out["accenture_sg"] = {"total": total_acc, "n": len(acc), "rows": acc}

json.dump(out, open(os.path.join(RUN, "parsed.json"), "w"), indent=1)
print("NCS SG rows:", out["ncs_sg"]["n"])
for j in out["ncs_sg"]["newest"][:18]:
    print("  ", j["released"], "|", j["ref"], "|", j["name"], "|", j["type"], "|", j["exp"])
print("SHOPEE SG rows:", out["shopee_sg"]["n"], "of list total", out["shopee_sg"]["total_list"])
print("  keys:", out["shopee_sg"]["keys"])
print("ACCENTURE rows:", out["accenture_sg"]["n"], "of", out["accenture_sg"]["total"])
