#!/usr/bin/env python3
"""Page Accenture 'Singapore' keyword results and filter entry-band target titles."""
import json
import os
import re
import ssl
import sys
import urllib.request

RUN = sys.argv[1]
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
base = "https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers"
hdr = {"Content-Type": "application/json", "Accept": "application/json",
       "User-Agent": "Mozilla/5.0", "Referer": "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers"}


def post(payload, off):
    r = urllib.request.Request(base + "/jobs",
                               data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": off,
                                                "searchText": payload}).encode(), headers=hdr)
    return json.loads(urllib.request.urlopen(r, timeout=40, context=CTX).read())


rows, total = [], None
for off in range(0, 240, 20):
    d = post("Singapore", off)
    total = d.get("total", total)
    js = d.get("jobPostings", [])
    if not js:
        break
    for j in js:
        rows.append({"t": j.get("title"), "p": j.get("postedOn"), "x": j.get("externalPath")})
    if off + 20 >= (total or 0):
        break

json.dump({"total": total, "rows": rows}, open(os.path.join(RUN, "accenture-sg.json"), "w"), indent=1)
ENTRY = re.compile(r"junior|graduate|entry|associate|analyst|trainee|fresh", re.I)
TG = re.compile(r"software|engineer|developer|data|machine learning|\bai\b|quant|robotic|embedded|"
                r"electronic|electrical|algorithm|cloud|devops|platform|backend|front|full.?stack|"
                r"cyber|network|technology|tech", re.I)
print("total", total, "rows", len(rows))
for r in rows:
    if ENTRY.search(r["t"] or "") and TG.search(r["t"] or ""):
        print("  ", r["p"], "|", r["t"], "|", r["x"])
