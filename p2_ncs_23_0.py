#!/usr/bin/env python3
"""Disambiguate NCS req ids in the SmartRecruiters NCS3 posting list."""
import json
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
seen = {}
offset = 0
while offset < 700:
    r = urllib.request.Request(
        f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={offset}",
        headers={"User-Agent": UA, "Accept": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=45).read().decode())
    c = d.get("content", [])
    if not c:
        break
    for p in c:
        t = p.get("name") or ""
        if "Nucleus" in t or "Graduate Programme" in t:
            seen[p.get("id")] = (t, p.get("releasedDate"),
                                 (p.get("typeOfEmployment") or {}).get("label"),
                                 (p.get("experienceLevel") or {}).get("label"),
                                 json.dumps(p.get("location"))[:60])
    offset += 100
for k, v in sorted(seen.items()):
    print(k, "|", v[0][:80], "| released", v[1], "|", v[2], "|", v[3], "|", v[4])
print("total graduate-programme postings:", len(seen))
