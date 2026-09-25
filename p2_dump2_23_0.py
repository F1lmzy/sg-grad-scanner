#!/usr/bin/env python3
"""Print selected source rows fully."""
import json
import sys

RUN = sys.argv[1]
srcs = sys.argv[2].split(",")
d = json.load(open(RUN + "/phase2_api.json"))["sources"]
for src in srcs:
    rec = d.get(src) or {}
    print(f"\n===== {src} status={rec.get('status')} rows={len(rec.get('jobs') or [])} err={rec.get('error')}")
    for j in (rec.get("jobs") or []):
        print("   ", (j.get("title") or "")[:120], "|", (j.get("path") or j.get("id") or "")[:100])
