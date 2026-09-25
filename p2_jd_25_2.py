#!/usr/bin/env python3
import json, re, sys, urllib.request, urllib.error, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def req(url, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9"}
    if data is not None: h["Content-Type"] = "application/json"
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:300]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"
def text(h):
    t = re.sub(r"<[^>]+>", " ", h); t = re.sub(r"&amp;", "&", t); return re.sub(r"\s+", " ", t)

out = {}
# Rockwell firmware search
base = "https://rockwellautomation.wd1.myworkdayjobs.com/wday/cxs/rockwellautomation/External_Rockwell_Automation/jobs"
for q in ["Singapore firmware", "Singapore associate engineer", "associate firmware"]:
    c, b = req(base, data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q}).encode())
    rows = []
    if c == 200:
        d = json.loads(b)
        rows = [{"t": j["title"], "l": j.get("locationsText"), "p": j.get("postedOn"), "u": j.get("externalPath")} for j in d.get("jobPostings", [])]
    out[f"rockwell:{q}"] = {"http": c, "total": (json.loads(b).get("total") if c == 200 else None), "rows": rows}

# GF backgrind + associate engineer family
c, b = req("https://careers.gf.com/api/pcsx/position_details?position_id=563980768904238&domain=globalfoundries.com&hl=en")
if c == 200:
    d = json.loads(b).get("data", {})
    out["gf_backgrind"] = {"title": d.get("name"), "posted": d.get("postedTs"),
                           "loc": [x.get("name") if isinstance(x, dict) else str(x) for x in (d.get("locations") or [])],
                           "jd": text(json.dumps(d.get("job_description") or d.get("description") or ""))[:3000],
                           "keys": list(d.keys())}
c, b = req("https://careers.gf.com/api/pcsx/search?domain=globalfoundries.com&query=associate%20engineer&start=0&location=Singapore&sort_by=relevance")
if c == 200:
    d = json.loads(b)
    out["gf_assoc_search"] = [{"name": p.get("name"), "id": p.get("id"), "posted": p.get("postedTs")} for p in d.get("data", {}).get("positions", [])][:40]

# Keppel + NTU + Maybell long JD
for k, url in {
    "keppel_ds": "https://keppel.wd3.myworkdayjobs.com/wday/cxs/keppel/KeppelCareers/job/Singapore/Data-Scientist--AI-ML-Predictive-Maintenance-Platform_10016034",
    "ntu_ra": "https://ntu.wd3.myworkdayjobs.com/wday/cxs/ntu/Careers/job/NTU-Main-Campus-Singapore/Research-Associate--Robot-Learning---Manipulation-_R00025849",
}.items():
    c, b = req(url)
    if c == 200:
        d = json.loads(b).get("jobPostingInfo", {})
        jd = text(d.get("jobDescription") or "")
        out[k] = {"title": d.get("title"), "start": d.get("startDate"), "len": len(jd), "tail": jd[-2500:]}
c, b = req("https://boards-api.greenhouse.io/v1/boards/maybellquantum/jobs/5433462008")
d = json.loads(b)
out["maybell"] = {"title": d.get("title"), "qual": text(d.get("content", ""))[-1800:]}

json.dump(out, open(sys.argv[1], "w"), indent=1)
print(json.dumps(out, indent=1)[:9000])
