#!/usr/bin/env python3
"""Workday CXS enumeration v2: searchText-based, paginated."""
import json, sys, urllib.request, urllib.error, ssl, time

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

def post(url, payload, timeout=40):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
        headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=CTX)
        return r.getcode(), json.loads(r.read().decode(errors="ignore"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"

TARGETS = [
    ("dxctechnology", "wd1", "DXCJobs"),
    ("equinix", "wd1", "External"),
    ("gunvor", "wd3", "Gunvor_Careers"),
    ("harbourvest", "wd5", "HVP"),
    ("rockwellautomation", "wd1", "External_Rockwell_Automation"),
    ("rakuten", "wd1", "RakutenVikiSingapore"),
    ("keppel", "wd3", "KeppelCareers"),
    ("marinabaysands", "wd102", "External"),
    ("accenture", "wd103", "AccentureCareers"),
    ("dbs", "wd3", "DBS_Careers"),
    ("pwc", "wd3", "Global_Campus_Careers"),
    ("ntu", "wd3", "Careers"),
]

out = {}
for tenant, wd, site in TARGETS:
    base = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
    rows_by_q = {}
    for q in ["Singapore graduate", "Singapore associate", "Singapore junior", "Singapore engineer", "Singapore"]:
        rows, total = [], None
        for off in range(0, 120, 20):
            c, d = post(f"{base}/jobs", {"appliedFacets": {}, "limit": 20, "offset": off, "searchText": q})
            if c != 200 or not isinstance(d, dict):
                rows_by_q[q] = {"http": c, "raw": str(d)[:150]}
                rows = None
                break
            total = d.get("total", total)
            js = d.get("jobPostings", [])
            for j in js:
                rows.append({"title": j.get("title"), "loc": j.get("locationsText"),
                             "posted": j.get("postedOn"),
                             "url": f"https://{tenant}.{wd}.myworkdayjobs.com/en-US/{site}{j.get('externalPath','')}"})
            if len(js) < 20 or len(rows) >= (total or 0):
                break
        if rows is not None:
            rows_by_q[q] = {"total": total, "n": len(rows), "rows": rows}
        time.sleep(0.3)
    out[f"{tenant}/{site}"] = rows_by_q

json.dump(out, open(sys.argv[1], "w"), indent=1)
for k, v in out.items():
    summ = {q: (d.get("total") if isinstance(d, dict) else d) for q, d in v.items()}
    print(k, summ)
