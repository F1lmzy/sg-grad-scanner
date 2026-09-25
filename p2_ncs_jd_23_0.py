#!/usr/bin/env python3
"""Full NCS req JD text (all sections) + check prior-run shopee classification."""
import json
import re
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
r = urllib.request.Request(
    "https://api.smartrecruiters.com/v1/companies/NCS3/postings/6000000001428909",
    headers={"User-Agent": UA, "Accept": "application/json"})
d = json.loads(urllib.request.urlopen(r, timeout=45).read().decode())
jd = d.get("jobAd") or {}
secs = jd.get("sections") or {}
for k, v in secs.items():
    t = v.get("text") or ""
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"&#xa0;", " ", t)
    t = re.sub(r"&amp;", "&", t)
    t = re.sub(r"\s+", " ", t).strip()
    print(f"\n### {k} ###\n{t[:2600]}")
print("\n--- postingUrl:", d.get("postingUrl"))
print("--- applyUrl:", d.get("applyUrl"))
print("--- id:", d.get("id"), "| uuid:", d.get("uuid"), "| ref:", d.get("refNumber"))
print("--- released:", d.get("releasedDate"), "| updated:", d.get("updatedOn"))
print("--- visibility:", json.dumps(d.get("visibility")))
