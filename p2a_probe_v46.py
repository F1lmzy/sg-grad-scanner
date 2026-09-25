#!/usr/bin/env python3
"""Phase 2A probes for the first 15 registered leads. Print raw structured results."""
import json
import urllib.request
import urllib.error

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Firefox/128.0"}
OUT = {}


def get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            return {"status": r.status, "len": len(body), "body": body}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": f"HTTP {e.code}"}
    except Exception as e:
        return {"status": None, "error": f"{type(e).__name__}: {e}"}


def post(url, payload, headers=None, timeout=30):
    data = json.dumps(payload).encode()
    hdr = {**UA, "Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"status": r.status, "body": r.read().decode("utf-8", "replace")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": f"HTTP {e.code}: {e.read()[:200].decode('utf-8','replace')}"}
    except Exception as e:
        return {"status": None, "error": f"{type(e).__name__}: {e}"}


def workday(host, tenant, site, search):
    return post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": search})


def has(res, *needles):
    if not res or not res.get("body"):
        return False
    low = res["body"].lower()
    return all(n.lower() in low for n in needles)


# 1 BlackRock
r = get("https://careers.blackrock.com/students-and-graduates-apac")
OUT["blackrock"] = {"url": r.get("status"), "aladdin": has(r, "aladdin"),
                    "grad_analyst": has(r, "graduate analyst"), "err": r.get("error"), "len": r.get("len")}

# 2 Equinix workday
OUT["equinix"] = workday("equinix.wd1.myworkdayjobs.com", "equinix", "External", "Facility Engineer")

# 3 Avetics
r = get("https://www.avetics.com/careers")
OUT["avetics"] = {"status": r.get("status"), "len": r.get("len"), "err": r.get("error"),
                  "techpm": has(r, "technical program manager")}

# 4 DBS workday - probe candidates
dbs = {}
for site in ("DBS_Careers", "External", "DBS"):
    dbs[site] = workday("dbs.wd3.myworkdayjobs.com", "dbs", site, "Access Management Developer")
OUT["dbs"] = dbs

# 5 EY successfactors
r = get("https://careers.ey.com/ey/search/?q=DevOps+Engineer&locationsearch=Singapore")
OUT["ey"] = {"status": r.get("status"), "len": r.get("len"), "err": r.get("error"),
             "devops": has(r, "devops engineer")}

# 6 GlobalFoundries eightfold
r = get("https://careers.gf.com/careers?start=0&location=Singapore&pid=&job_category=&s=1")
OUT["globalfoundries"] = {"status": r.get("status"), "len": r.get("len"), "err": r.get("error"),
                          "cfm": has(r, "cfm"), "associate_eng": has(r, "associate engineer")}

# 7 H2 Games
r = get("https://www.h2games.com/jobs")
OUT["h2games"] = {"status": r.get("status"), "len": r.get("len"), "err": r.get("error"),
                  "fullstack": has(r, "full-stack"), "graduate": has(r, "graduate")}

# 8 Marina Bay Sands workday
mbs = {}
for tenant, site in (("marinabaysands", "External"), ("marinabaysands", "MBS_External")):
    mbs[f"{tenant}/{site}"] = workday("marinabaysands.wd102.myworkdayjobs.com", tenant, site, "Campaign Analytics")
OUT["mbs"] = mbs

# 9 Shopee workatsea API
sp = post("https://ats.workatsea.com/ats/api/v1/user/job/list/", {"page": 1, "limit": 50, "keyword": "2027 Graduate"})
OUT["shopee"] = {"status": sp.get("status"), "err": sp.get("error"),
                 "search_backend": has(sp, "back-engineer", "search"), "len": len(sp.get("body") or "")}
if sp.get("body"):
    OUT["shopee"]["snippet"] = sp["body"][:300]

# 10 Singtel successfactors
r = get("https://groupcareers.singtel.com/search/?q=Associate%20Engineer&location=Singapore")
OUT["singtel"] = {"status": r.get("status"), "len": r.get("len"), "err": r.get("error"),
                  "associate": has(r, "associate engineer")}

# 11 GovTech greenhouse (Layer-1 timed out)
r = get("https://boards-api.greenhouse.io/v1/boards/govtech/jobs")
OUT["govtech"] = {"status": r.get("status"), "err": r.get("error"),
                  "len": r.get("len"), "tap": has(r, "technology associate programme")}

# 12 TikTok
r = get("https://careers.tiktok.com/api/v1/search/job/posts",
        headers={"Content-Type": "application/json"})
OUT["tiktok_plain"] = {"status": r.get("status"), "err": r.get("error"), "len": r.get("len")}
tt = post("https://careers.tiktok.com/api/v1/search/job/posts",
          {"keyword": "Graduate", "limit": 20, "offset": 0,
           "job_category_id_list": [], "location_code_list": ["CT_161"], "subject_id_list": []})
OUT["tiktok"] = {"status": tt.get("status"), "err": tt.get("error"), "len": len(tt.get("body") or ""),
                 "fund_safety": has(tt, "fund safety"), "transaction": has(tt, "live transaction")}
if tt.get("body"):
    OUT["tiktok"]["snippet"] = tt["body"][:300]

# 13 AIPER
r = get("https://www.aiper.com/pages/careers")
OUT["aiper"] = {"status": r.get("status"), "len": r.get("len"), "err": r.get("error"),
                "embedded": has(r, "embedded engineer"), "algorithm": has(r, "algorithm engineer")}

# 14 NCS smartrecruiters
r = get("https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&q=AI%20Software%20Engineer%20Nucleus")
OUT["ncs"] = {"status": r.get("status"), "err": r.get("error"), "len": r.get("len"),
              "nucleus": has(r, "nucleus"), "snippet": (r.get("body") or "")[:400]}

# 15 Goldman Sachs
r = get("https://higher.gs.com/api/v1/jobs?LOCATION=Singapore&limit=20")
OUT["gs_api"] = {"status": r.get("status"), "err": r.get("error"), "len": r.get("len")}
r2 = get("https://higher.gs.com/results?LOCATION=Singapore")
OUT["goldman"] = {"status": r2.get("status"), "len": r2.get("len"), "err": r2.get("error"),
                  "risk_metrics": has(r2, "risk, metrics")}

with open("/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn/p2a_probe.json", "w") as fh:
    json.dump(OUT, fh, indent=1)
print("ok", len(OUT))
