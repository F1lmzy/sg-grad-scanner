#!/usr/bin/env python3
"""Page Infineon Eightfold SG board, filter entry-band engineering titles."""
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
rows = []
total = None
for start in range(0, 200, 10):
    url = (f"https://jobs.infineon.com/api/pcsx/search?domain=infineon.com&query=&start={start}"
           f"&num=10&sort_by=timestamp&location=Singapore&filter_include_remote=1")
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        resp = urllib.request.urlopen(r, timeout=35, context=CTX)
        d = json.loads(resp.read().decode(errors="ignore"))
    except Exception as e:  # noqa
        print("ERR", start, e)
        break
    data = d.get("data") or {}
    total = data.get("count", total)
    pos = data.get("positions") or []
    if not pos:
        break
    for p in pos:
        rows.append({"t": p.get("name"), "id": p.get("id"),
                     "loc": ((p.get("location") or {}).get("city") if isinstance(p.get("location"), dict) else p.get("location")),
                     "posted": p.get("postedTs")})
    if len(rows) >= (total or 0):
        break
os.makedirs(RUN, exist_ok=True)
json.dump({"total": total, "rows": rows}, open(os.path.join(RUN, "infineon-sg.json"), "w"), indent=1)
ENTRY = re.compile(r"graduate|junior|entry|trainee|associate|fresh", re.I)
print("total", total, "rows", len(rows))
for r in rows:
    if ENTRY.search(r["t"] or ""):
        print("   ", r["t"], "|", r["id"], "|", r["posted"])
