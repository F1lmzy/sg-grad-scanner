#!/usr/bin/env python3
"""Fetch Shopee job detail pages through webtools render; print Level + requirements."""
import json, re, subprocess, sys

RUN = sys.argv[1]
IDS = sys.argv[2:]
out = {}
for j in IDS:
    p = f"{RUN}/shd_{j}.json"
    subprocess.run(["python3", "/home/kavin/jobscan/webtools.py", "fetch", "--url",
                    f"https://careers.shopee.sg/job-detail/{j}/1", "--out", p],
                   capture_output=True, timeout=180)
    try:
        d = json.load(open(p))
    except Exception as e:
        print(f"== {j} FETCH-FAIL {e}")
        continue
    t = d.get("text") or ""
    lvl = re.search(r"Level\s*([A-Za-z ()]+?)\s*Location", t)
    loc = re.search(r"Location\s*([A-Za-z ]+)", t)
    reqs = ""
    m = re.search(r"Requirements:(.{0,700})", t, re.S)
    if m:
        reqs = m.group(1)
    out[j] = {"status": d.get("http_status"), "title": t.split("How We Hire Jobs English")[-1][:90],
              "level": lvl.group(1).strip() if lvl else None,
              "loc": loc.group(1).strip() if loc else None,
              "reqs": re.sub(r"\s+", " ", reqs)[:600]}
    print(f"== {j} http={d.get('http_status')} level={out[j]['level']!r} loc={out[j]['loc']!r}")
    print("   reqs:", out[j]["reqs"][:500])
json.dump(out, open(f"{RUN}/shopee_details.json", "w"), indent=1)
