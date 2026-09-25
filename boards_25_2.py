#!/usr/bin/env python3
"""Consolidated Phase-2 board sweep for the 25 Sep 16:00 SGT cron run.

Enumerates every enumerable own-portal board (JSON API where known, HTML parse
otherwise) and writes RUN_DIR/boards.json. Prints a compact per-board summary.
Usage: boards_25_2.py RUN_DIR
"""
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

out = {}


def get(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, headers=h)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:600]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def post(url, payload, headers=None, timeout=45):
    h = {"User-Agent": UA, "Content-Type": "application/json",
         "Accept": "application/json"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=h,
                               method="POST")
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:600]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def txt(html):
    t = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"&amp;", "&", t)
    t = re.sub(r"&nbsp;?", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def sf_board(label, base, query="", extra=""):
    """SuccessFactors / Taleo-style HTML search board: pull job links."""
    url = f"{base}/search/?q={query}&locationsearch=Singapore&num=100{extra}"
    code, body = get(url)
    jobs = []
    if code == 200:
        for m in re.finditer(r'href="([^"]*?/job/[^"]+?/(\d+)/?)"[^>]*>(.*?)</a>',
                             body, flags=re.S | re.I):
            jobs.append({"path": m.group(1), "id": m.group(2),
                         "title": txt(m.group(3))[:120]})
    out[label] = {"url": url, "http": code, "n": len(jobs), "jobs": jobs,
                  "head": None if jobs else txt(body)[:300]}
    return jobs


# ---------- Eightfold (GlobalFoundries, Infineon) ----------
def eightfold(label, host, domain, sort="timestamp", pages=6):
    rows, total = [], None
    for start in range(0, pages * 10, 10):
        url = (f"https://{host}/api/pcsx/search?domain={domain}&query=&start={start}"
               f"&num=10&sort_by={sort}&location=Singapore")
        code, body = get(url)
        if code != 200 or not body.strip().startswith("{"):
            out[label] = {"http": code, "error_head": body[:200], "rows": rows,
                          "total": total}
            return
        d = json.loads(body).get("data") or {}
        total = d.get("count", total)
        pos = d.get("positions") or []
        if not pos:
            break
        for p in pos:
            loc = p.get("locations") or []
            rows.append({"t": p.get("name"), "id": p.get("id"),
                         "posted": p.get("postedTs"),
                         "loc": [x.get("name") if isinstance(x, dict) else x
                                 for x in loc],
                         "url": p.get("positionUrl")})
        if len(rows) >= (total or 0):
            break
    out[label] = {"http": 200, "total": total, "n": len(rows), "rows": rows}


# ---------- SmartRecruiters ----------
def smartrecruiters(label, co, cap=1200):
    jobs, total = [], None
    off, http = 0, None
    while True:
        code, body = get(f"https://api.smartrecruiters.com/v1/companies/{co}"
                         f"/postings?limit=100&offset={off}")
        http = code
        if code != 200 or not body.strip().startswith("{"):
            break
        d = json.loads(body)
        total = d.get("totalFound", total)
        c = d.get("content", [])
        if not c:
            break
        for j in c:
            loc = j.get("location") or {}
            jobs.append({"id": j.get("id"), "name": j.get("name"),
                         "city": loc.get("city"), "country": loc.get("country"),
                         "released": j.get("releasedDate"),
                         "type": (j.get("typeOfEmployment") or {}).get("label"),
                         "exp": (j.get("experienceLevel") or {}).get("label"),
                         "dept": (j.get("department") or {}).get("label")})
        off += 100
        if len(jobs) >= min(total or 0, cap):
            break
    out[label] = {"http": http, "totalFound": total, "n": len(jobs), "jobs": jobs}


# ---------- Workday CXS ----------
def workday(label, tenant, wd, site, searches):
    base = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{tenant}.{wd}.myworkdayjobs.com/en-US/{site}"}
    rows, total, http = [], None, None
    for q in searches:
        code, body = post(base + "/jobs",
                          {"appliedFacets": {}, "limit": 20, "offset": 0,
                           "searchText": q}, headers=hdr)
        http = code
        if code != 200 or not body.strip().startswith("{"):
            out[label] = {"http": code, "error_head": body[:200]}
            return
        d = json.loads(body)
        total = d.get("total", total)
        for j in d.get("jobPostings", []):
            if "singapore" in str(j.get("locationsText", "")).lower():
                rows.append({"t": j.get("title"), "path": j.get("externalPath"),
                             "posted": j.get("postedOn"),
                             "loc": j.get("locationsText")})
    out[label] = {"http": http, "total": total, "n": len(rows), "rows": rows}


# ---------- Phenom ----------
def phenom(label, host, query="", country="Singapore"):
    import urllib.parse
    facet = urllib.parse.quote(json.dumps({"custCountryRegion": [country]}))
    url = (f"https://{host}/search/?q={query}&locationsearch=&searchResultView=LIST"
           f"&facetFilters={facet}&pageNumber=0")
    code, body = get(url)
    jobs = []
    if code == 200:
        for m in re.finditer(r'href="(/global/en/job/[^"]+|/job/[^"]+)"[^>]*>(.*?)</a>',
                             body, flags=re.S | re.I):
            jobs.append({"path": m.group(1), "title": txt(m.group(2))[:120]})
    out[label] = {"url": url, "http": code, "n": len(jobs), "jobs": jobs[:60],
                  "head": txt(body)[:400] if not jobs else None}


# ================= run =================
eightfold("globalfoundries", "careers.gf.com", "globalfoundries.com")
eightfold("infineon", "jobs.infineon.com", "infineon.com", pages=3)
smartrecruiters("ncs", "NCS3")

sf_board("singtel", "https://groupcareers.singtel.com")
sf_board("synapxe", "https://careers-public-healthtech-jobs.synapxe.sg")
sf_board("ey", "https://careers.ey.com/ey")
sf_board("arup", "https://jobs.arup.com")
sf_board("kpmg", "https://careers.kpmg.com.sg")
sf_board("astar", "https://careers.a-star.edu.sg/default")

workday("rockwell", "rockwellautomation", "wd1", "External_Rockwell_Automation",
        ["Singapore engineer", "Singapore associate", "firmware"])
workday("dbs", "dbs", "wd3", "DBS_Careers",
        ["Access Management Developer", "Singapore associate engineer"])
workday("mbs", "marinabaysands", "wd102", "External",
        ["Singapore analyst", "Singapore associate"])
workday("pwc", "pwc", "wd3", "Global_Campus_Careers",
        ["Singapore associate", "Singapore graduate"])
workday("accenture", "accenture", "wd103", "AccentureCareers",
        ["Singapore software engineer", "Singapore associate"])
workday("ntu", "ntu", "wd3", "Careers", ["Singapore research engineer"])

phenom("exyte", "careers.exyte.net")
phenom("hcltech", "careers.hcltech.com")
phenom("rtx", "careers.rtx.com", query="Singapore")
phenom("applied", "jobs.appliedmaterials.com", query="graduate")

# Shopee own ATS
code, body = get("https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=50&offset=0&city_id=25")
out["shopee"] = {"http": code, "head": body[:300] if code != 200 else "ok",
                 "raw_len": len(body)}
if code == 200 and body.strip().startswith("{"):
    d = json.loads(body)
    data = d.get("data") or {}
    jobs = data.get("jobs") or data.get("list") or []
    out["shopee"] = {"http": code, "total": data.get("total"),
                     "n": len(jobs),
                     "rows": [{"id": j.get("job_id"), "name": j.get("job_name"),
                               "dept": j.get("department_name"),
                               "level": j.get("level_name"),
                               "city": j.get("city_name"),
                               "date": j.get("update_time")} for j in jobs]}

# TikTok / ByteDance
code, body = post("https://careers.tiktok.com/api/v1/public/supplier/search/job/posts",
                  {"keyword": "graduate", "limit": 30, "offset": 0,
                   "job_category_id_list": [], "location_code_list": ["CT_163"]},
                  headers={"website-path": "/en",
                           "Referer": "https://careers.tiktok.com/search?location=Singapore"})
out["tiktok"] = {"http": code, "head": body[:300] if code != 200 else body[:1500]}
code, body = post("https://jobs.bytedance.com/api/v1/search/job/posts",
                  {"keyword": "graduate", "limit": 30, "offset": 0,
                   "city_list": ["Singapore"], "job_category_id_list": [],
                   "portal_type": 6},
                  headers={"Referer": "https://jobs.bytedance.com/en/position"})
out["bytedance"] = {"http": code, "head": body[:300] if code != 200 else body[:1500]}

# Goldman Sachs
code, body = get("https://higher.gs.com/api/v1/jobs?LOCATION=Singapore&limit=50")
out["goldman"] = {"http": code, "head": body[:600]}

# plain own-portal pages (2A/2B manual leads)
pages = {
    "h2games": "https://www.h2games.com/jobs",
    "talentsis": "https://www.talentsis.com/",
    "aiper": "https://www.aiper.com/pages/careers",
    "avetics": "https://www.avetics.com/careers",
    "bwoffshore": "https://bwoffshore.csod.com/ux/ats/careersite/1/home?c=bwoffshore",
    "bit": "https://www.bit.com/sg/careers-students",
    "augmentus": "https://www.augmentus.tech/careers/",
    "amphenol": "https://www.amphenol-cs.com/company/careers.html",
}
for k, u in pages.items():
    code, body = get(u)
    links = re.findall(r'href="([^"]*(?:job|career|position|vacanc)[^"]*)"', body,
                       flags=re.I)
    out[k] = {"http": code, "len": len(body), "text": txt(body)[:1200],
              "links": sorted(set(links))[:30]}

json.dump(out, open(os.path.join(RUN, "boards.json"), "w"), indent=1)
print("WROTE boards.json")
for k, v in out.items():
    if isinstance(v, dict):
        print(f"{k:16s} http={v.get('http')} n={v.get('n') or v.get('total') or v.get('totalFound') or '-'}")
