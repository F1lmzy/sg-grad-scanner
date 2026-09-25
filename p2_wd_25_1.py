#!/usr/bin/env python3
"""Workday CXS enumeration: probe tenant/site pairs, pull SG postings."""
import json, sys, urllib.request, urllib.error, ssl

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

def post(url, payload, timeout=40):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
        headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=CTX).getcode(), json.loads(
            urllib.request.urlopen(req, timeout=timeout, context=CTX).read().decode(errors="ignore"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"

TARGETS = [
    ("dxctechnology", "wd1", "dxctechnology", "DXCJobs"),
    ("equinix", "wd1", "equinix", "External"),
    ("gunvor", "wd3", "gunvor", "Gunvor_Careers"),
    ("harbourvest", "wd5", "harbourvest", "HVP"),
    ("rockwellautomation", "wd1", "rockwellautomation", "External_Rockwell_Automation"),
    ("rakuten", "wd1", "rakuten", "RakutenVikiSingapore"),
    ("keppel", "wd3", "keppel", "KeppelCareers"),
    ("marinabaysands", "wd102", "marinabaysands", "External"),
    ("accenture", "wd103", "accenture", "AccentureCareers"),
    ("dbs", "wd3", "dbs", "DBS_Careers"),
    ("dbs", "wd3", "dbs", "Careers"),
    ("dbs", "wd3", "dbs", "External"),
    ("dbs", "wd3", "dbs", "DBS"),
    ("asml", "wd3", "asml", "ASML"),
    ("asml", "wd3", "asml", "External"),
    ("asml", "wd3", "asml", "Careers"),
    ("pwc", "wd3", "pwc", "Global_Campus_Careers"),
    ("pwc", "wd3", "pwc", "Global_Experienced_Careers"),
    ("ntu", "wd3", "ntu", "Careers"),
]

out = {}
for tenant, wd, tn, site in TARGETS:
    base = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tn}/{site}"
    code, d = post(f"{base}/jobs", {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if code != 200 or not isinstance(d, dict):
        out[f"{tenant}/{site}"] = {"http": code, "raw": str(d)[:150]}
        continue
    sg_ids, sg_loc = [], []
    def walk(fs):
        for f in fs or []:
            for v in f.get("values", []) or []:
                desc = v.get("descriptor", "")
                if f.get("facetParameter") == "Location_Country" and "Singapore" in desc:
                    sg_ids.append(v["id"])
                if f.get("facetParameter") == "primaryLocation" and desc.startswith("Singapore"):
                    sg_loc.append(v["id"])
                if isinstance(v, dict) and v.get("values"):
                    walk([v])
    walk(d.get("facets", []))
    rows, total = [], d.get("total")
    payload = {"appliedFacets": ({"locations": sg_loc} if sg_loc else {"Location_Country": sg_ids}),
               "limit": 20, "offset": 0, "searchText": ""}
    if not (sg_loc or sg_ids):
        payload["searchText"] = "Singapore"
    else:
        for off in range(0, 200, 20):
            payload["offset"] = off
            c, dd = post(f"{base}/jobs", payload)
            if c != 200 or not isinstance(dd, dict): break
            js = dd.get("jobPostings", [])
            total = dd.get("total", total)
            for j in js:
                rows.append({"title": j.get("title"), "loc": j.get("locationsText"),
                             "posted": j.get("postedOn"), "path": j.get("externalPath"),
                             "url": f"https://{tenant}.{wd}.myworkdayjobs.com/en-US/{site}{j.get('externalPath','')}"})
            if len(rows) >= (total or 0) or not js: break
    out[f"{tenant}/{site}"] = {"http": code, "site_total": total, "sg_facet": bool(sg_loc or sg_ids),
                               "n_sg": len(rows), "rows": rows}

json.dump(out, open(sys.argv[1], "w"), indent=1)
for k, v in out.items():
    print(f"{k}: http={v.get('http')} total={v.get('site_total')} n={v.get('n_sg')} raw={v.get('raw','')[:60]}")
