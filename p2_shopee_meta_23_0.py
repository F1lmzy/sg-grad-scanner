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
out = {}
for k, v in data.items():
    lst = v if isinstance(v, list) else (v.get("list") if isinstance(v, dict) else None)
    if isinstance(lst, list) and lst and isinstance(lst[0], dict):
        out[k] = {str(it.get("id")): (it.get("name") or it.get("value") or it.get("en_name")
                                     or it.get("title")) for it in lst}
json.dump(out, open(sys.argv[1] + "/shopee_meta.json", "w"), indent=1)
for k in out:
    if len(out[k]) < 60:
        print(k, json.dumps(out[k])[:900])
