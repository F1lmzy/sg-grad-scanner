#!/usr/bin/env python3
import json
import re
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/shopee_tt.json"))

for b in d["bodies"]:
    if "job/list" in b["url"]:
        j = json.loads(b["body"])
        data = j.get("data") or j
        jobs = data.get("job_list") or data.get("list") or data.get("jobs") or []
        print("SHOPEE keys", list(data)[:20], "n=", len(jobs))
        if jobs:
            print("sample keys", list(jobs[0])[:40])
        for x in jobs:
            loc = json.dumps(x.get("location") or x.get("city_list") or x.get("workplace") or "")[:80]
            print(f"  {x.get('id')} | {loc} | {x.get('job_name') or x.get('title')} | {x.get('job_category') or ''}")

for b in d["bodies"]:
    if "search/job/posts" in b["url"]:
        j = json.loads(b["body"])
        data = j.get("data") or {}
        posts = data.get("job_post_list") or []
        print("TIKTOK n=", len(posts), "total", data.get("count") or data.get("total"))
        for p in posts:
            cities = [c.get("name") for c in (p.get("city_list") or [])]
            print(f"  {p.get('code') or p.get('job_code')} | {cities} | {p.get('title')} | {p.get('job_category') or ''}")
