#!/usr/bin/env python3
"""Fetch JDs / probe: Workday detail, GF detail, greenhouse maybell JD, shopee API, manual-lookup sites."""
import json, re, sys, urllib.request, urllib.error, ssl

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

def req(url, data=None, headers=None, timeout=45, method=None):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9"}
    if data is not None: h["Content-Type"] = "application/json"
    if headers: h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        rr = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return rr.getcode(), rr.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:300]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"

def text(html):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)

out = {}

WD = [
    ("dbs", "wd3", "DBS_Careers", "/job/Singapore---East/Associate--Access-Management-Developer--Information-Security-Services--Group-Technology_WD89020"),
    ("gunvor", "wd3", "Gunvor_Careers", "/job/Singapore/Software-Engineer_JR102828-1"),
    ("gunvor", "wd3", "Gunvor_Careers", "/job/Singapore/Junior-Operator_JR102745-2"),
    ("dxctechnology", "wd1", "DXCJobs", "/job/SGP---SINGAPORE/Public-Cloud-Engineer_51588501"),
    ("keppel", "wd3", "KeppelCareers", "/job/Singapore/Data-Scientist--AI-ML-Predictive-Maintenance-Platform_10016034"),
    ("ntu", "wd3", "Careers", "/job/NTU-Main-Campus-Singapore/Research-Associate--Robot-Learning---Manipulation-_R00025849"),
    ("pwc", "wd3", "Global_Campus_Careers", "/job/Singapore/Risk-Services---Risk-AI-Services-Associate--July-2027-Intake-_741174WD"),
    ("rockwellautomation", "wd1", "External_Rockwell_Automation", None),
]
for tenant, wd, site, path in WD:
    if path is None: continue
    c, b = req(f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{path}")
    if c == 200 and b.strip().startswith("{"):
        d = json.loads(b).get("jobPostingInfo", {})
        out[f"wd:{tenant}:{path}"] = {
            "http": c, "title": d.get("title"), "loc": d.get("location"), "start": d.get("startDate"),
            "posted": d.get("postedOn"), "timeType": d.get("timeType"), "jd": text(d.get("jobDescription") or "")[:3000]}
    else:
        out[f"wd:{tenant}:{path}"] = {"http": c, "raw": b[:200]}

# GF backgrind detail
c, b = req("https://careers.gf.com/api/pcsx/position_details?position_id=563980768904238&domain=globalfoundries.com&hl=en")
out["gf_backgrind"] = {"http": c, "raw": b[:2500]}

# greenhouse maybell job detail (already have body in sweep1 but re-fetch title/updated)
c, b = req("https://boards-api.greenhouse.io/v1/boards/maybellquantum/jobs/5433462008")
if c == 200:
    d = json.loads(b)
    out["maybell_junior_mech"] = {"http": c, "title": d.get("title"), "loc": d.get("location"),
        "updated": d.get("updated_at"), "jd": text(d.get("content") or "")[:3000]}
else:
    out["maybell_junior_mech"] = {"http": c, "raw": b[:200]}

# shopee API probes
for u, payload in [
    ("https://ats.workatsea.com/ats/api/v1/user/job/list/", {"page": 1, "limit": 50, "city": "Singapore"}),
    ("https://careers.shopee.sg/api/v1/job/list", {"page": 1, "limit": 50}),
]:
    c, b = req(u, data=json.dumps(payload).encode())
    out[f"shopee:{u}"] = {"http": c, "raw": b[:400]}

# manual-lookup site probes (HTTP + DNS note)
for k, u in {
    "infineon_jobs": "https://jobs.infineon.com/careers",
    "infineon_search_sg": "https://jobs.infineon.com/careers/search/?q=&locationsearch=Singapore",
    "xiaomi_careers": "https://careers.xiaomi.com/",
    "gs_positions": "https://higher.gs.com/results?LOCATION=Singapore&page=1",
    "amph_fci": "https://www.amphenol-fci.com/careers",
    "bit_careers": "https://www.bit.com/sg/careers",
    "astar_search": "https://careers.a-star.edu.sg/search/?q=junior",
    "beconsulting": "https://www.abeam.com/sg/en/careers",
    "exeo": "https://www.exeo-global.com/careers",
    "avensys": "https://www.avensys.com/careers/",
    "blackscore": "https://blackscore.co/careers",
    "airetec": "https://www.airetec.com.sg/careers",
    "bigpoint": "https://www.bigpoint.net/jobs",
    "ilaser": "https://www.ilaser.com.sg/careers",
    "searchpersonnel": "https://www.searchpersonnel.com.sg/job-search/?keyword=engineer",
    "arup": "https://jobs.arup.com/search/?q=&locationsearch=Singapore",
    "hcltech_sg": "https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22%3A%5B%22Singapore%22%5D%7D",
}.items():
    c, b = req(u)
    out[k] = {"http": c, "len": len(b), "text": text(b)[:1200] if c == 200 else b[:200]}

json.dump(out, open(sys.argv[1], "w"), indent=1)
for k, v in out.items():
    print(k, "| http", v.get("http"), "|", (v.get("title") or v.get("raw", "") or "")[:90])
