#!/usr/bin/env python3
"""Probe JSON endpoints for JS boards."""
import json, re, sys, urllib.request, urllib.error, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

def call(url, data=None, headers=None, method=None, timeout=35):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9", "Accept-Language": "en-US,en;q=0.9"}
    if data is not None: h["Content-Type"] = "application/json"
    if headers: h.update(headers)
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method), timeout=timeout, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"

probes = [
    ("tiktok_api", "https://careers.tiktok.com/api/v1/search/job/posts",
     json.dumps({"keyword": "graduate", "limit": 20, "offset": 0, "job_category_id_list": [], "location_code_list": ["CT_163"]}).encode(), None),
    ("tiktok_api2", "https://careers.tiktok.com/api/v1/search/job/posts",
     json.dumps({"keyword": "2027", "limit": 20, "offset": 0}).encode(), None),
    ("bd_api", "https://jobs.bytedance.com/api/v1/search/job/posts",
     json.dumps({"keyword": "graduate", "limit": 20, "offset": 0, "location_code_list": ["CT_163"]}).encode(), None),
    ("shopee_1", "https://ats.workatsea.com/ats/api/v1/user/job/list", json.dumps({"page": 1, "limit": 20, "city": "Singapore"}).encode(), None),
    ("shopee_2", "https://careers.shopee.sg/api/v1/user/job/list", json.dumps({"page": 1, "limit": 20}).encode(), None),
    ("shopee_3", "https://careers.shopee.sg/api/v1/job/search?keyword=graduate", None, None),
    ("shopee_4", "https://ats.workatsea.com/ats/api/v1/user/job/search", json.dumps({"page": 1, "limit": 20}).encode(), None),
    ("shopee_5", "https://careers.shopee.sg/api/v1/user/job/list?page=1&limit=20&city=Singapore", None, None),
    ("infineon_1", "https://jobs.infineon.com/api/jobs?location=Singapore", None, None),
    ("infineon_2", "https://jobs.infineon.com/search/?q=&locationsearch=Singapore&searchResultView=LIST", None, None),
    ("infineon_3", "https://www.infineon.com/cms/en/careers/jobsearch/?search=Singapore", None, None),
    ("gs_1", "https://higher.gs.com/api/v1/search?location=Singapore", None, None),
    ("astar_sf", "https://careers.a-star.edu.sg/search/?q=junior&locationsearch=", None, None),
    ("sg_sf_singtel", "https://groupcareers.singtel.com/search/?q=Associate%20Engineer&location=Singapore", None, None),
    ("sg_sf_synapxe", "https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc", None, None),
    ("sg_sf_ey", "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc", None, None),
    ("sg_sf_socgen", "https://careers.societegenerale.com/rechercher?country=Singapore", None, None),
    ("phenom_cisco", "https://careers.cisco.com/widgets", None, {"Referer": "https://careers.cisco.com/"}),
    ("phenom_hcl", "https://careers.hcltech.com/widgets", None, {"Referer": "https://careers.hcltech.com/"}),
    ("phenom_rtx", "https://careers.rtx.com/widgets", None, {"Referer": "https://careers.rtx.com/"}),
    ("phenom_exyte", "https://careers.exyte.net/widgets", None, {"Referer": "https://careers.exyte.net/"}),
    ("phenom_tuv", "https://jobs.tuvsud.com/widgets", None, {"Referer": "https://jobs.tuvsud.com/"}),
    ("phenom_roche", "https://careers.roche.com/widgets", None, {"Referer": "https://careers.roche.com/"}),
    ("bit_careers", "https://www.bit.com/sg/careers", None, None),
    ("arup_browser_needed", "https://jobs.arup.com/search/?q=&locationsearch=Singapore", None, None),
    ("amphenol_2", "https://www.amphenol-cs.com/careers", None, None),
]
out = {}
for name, url, data, hdr in probes:
    c, b = call(url, data, hdr)
    out[name] = {"http": c, "len": len(b), "head": re.sub(r"\s+", " ", b)[:500]}
    print(f"{name}: http={c} len={len(b)} :: {out[name]['head'][:160]}")
json.dump(out, open(sys.argv[1], "w"), indent=1)
