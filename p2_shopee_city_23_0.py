#!/usr/bin/env python3
import json
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
r = urllib.request.Request(
    "https://ats.workatsea.com/ats/api/v1/user/meta/slice/?flags=2147851120&from_career=true",
    headers={"User-Agent": UA, "Referer": "https://careers.shopee.sg/"})
d = json.loads(urllib.request.urlopen(r, timeout=45).read().decode())
data = d.get("data") or d
for it in data.get("flat_locations", []):
    if it.get("city_id") in (25, 31, 34, 17, 21, 29, 2, 10):
        print(it.get("city_id"), it.get("city_name"), "|", it.get("region_name"))
