#!/usr/bin/env python3
"""Fetch Workday CXS job details for candidate reqs. argv[1]=out json."""
import json, sys, urllib.request, urllib.error, re

OUT = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
JOBS = [
    ("dxc_51587720", "dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs",
     "/job/SGP---SINGAPORE/Analyst-II-Software-Engineering_51587720"),
    ("alcon_49581", "alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon",
     "/job/Singapore---MTO-AML/Associate--Automation---Control-Engineering_R-2026-49581-1"),
    ("kla_2638456", "kla.wd1.myworkdayjobs.com", "kla", "Search",
     "/job/Singapore-Singapore/System-Design-Engineer_2638456"),
    ("kla_2638553", "kla.wd1.myworkdayjobs.com", "kla", "Search",
     "/job/Singapore-Singapore/Electrical-Design-Engineer--R-D-_2638553"),
]

out = {}
for label, host, tenant, site, path in JOBS:
    url = f"https://{host}/wday/cxs/{tenant}/{site}{path}"
    hdr = {"Accept": "application/json", "User-Agent": UA,
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"url": url, "status": None, "error": None, "title": None, "posted": None,
           "location": None, "start": None, "text": ""}
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=45)
        rec["status"] = r.status
        d = json.loads(r.read().decode())
        ji = d.get("jobPostingInfo", {})
        rec["title"] = ji.get("title")
        rec["posted"] = ji.get("postedOn")
        rec["location"] = ji.get("location")
        rec["start"] = ji.get("startDate")
        txt = re.sub(r'<[^>]+>', ' ', ji.get("jobDescription") or "")
        txt = re.sub(r'&nbsp;', ' ', txt)
        rec["text"] = re.sub(r'\s+', ' ', txt)[:7000]
    except urllib.error.HTTPError as e:
        rec["status"] = e.code
        rec["error"] = e.read().decode(errors="ignore")[:200]
    except Exception as e:
        rec["error"] = str(e)[:200]
    out[label] = rec
    print(label, rec["status"], rec["title"], rec["location"], rec["posted"], rec["error"] or "")
json.dump(out, open(OUT, "w"), indent=1)
