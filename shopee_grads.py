#!/usr/bin/env python3
import urllib.request, json, time

def get(offset):
    u = f"https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=100&offset={offset}"
    req = urllib.request.Request(u, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0",
        "Accept": "application/json",
        "Origin": "https://careers.shopee.sg",
        "Referer": "https://careers.shopee.sg/",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

total = None
alljobs = {}
offset = 0
while True:
    d = get(offset)
    data = d["data"]
    if total is None:
        total = data.get("total_count")
        print("TOTAL", total)
    jobs = data.get("job_list", [])
    if not jobs:
        break
    for j in jobs:
        if ("graduate" in j.get("job_name", "").lower()) or ("2027" in j.get("job_name", "")):
            alljobs[j.get("job_id")] = j
    offset += len(jobs)
    print("offset", offset)
    if offset >= (total or 0) or len(jobs) < 100:
        break
    time.sleep(0.3)

print("== GRADUATE ROLES ==")
for j in alljobs.values():
    emp = j.get("employment_id")
    name = j.get("job_name", "")
    print("|", name, "|", j.get("job_id"), "| region", j.get("region_id"), "city", j.get("city_id"), "| emp", emp, "| post_type", j.get("post_type"))