#!/usr/bin/env python3
"""Show all rows whose title matches a keyword across fix sources."""
import glob
import json
import re
import sys

RUN = sys.argv[1]
kw = re.compile(sys.argv[2], re.I)
fix = json.load(open(RUN + "/phase2_fix.json"))
for label, rec in fix.items():
    jobs = rec.get("jobs") or []
    hit = [j for j in jobs if kw.search(j.get("title") or "")]
    if hit:
        print(f"\n===== {label} ({len(hit)}/{len(jobs)}) =====")
        for j in hit:
            print(f"   {j.get('title')[:100]} | {j.get('loc')} | {j.get('posted')} | {j.get('path')}")
