#!/usr/bin/env python3
"""Parse api_browser.json captured by scan_p2a_run5b.mjs (argv[1]=file)."""
import json
import re
import sys

raw = json.load(open(sys.argv[1]))
seen = {}
for r in raw.get("lifeattiktok", []):
    code = r.get("code")
    if code and code not in seen:
        seen[code] = r
print("TIKTOK/lifeattiktok unique codes:", len(seen))
for code, r in sorted(seen.items()):
    print(f"  {code} | {r.get('id')} | {r.get('t')} | {r.get('city','')[:80]}")

for key in ("hcltech_grad", "hcltech_sg", "exyte_sg", "astar_sg"):
    rec = raw.get(key, {})
    print(f"\n== {key} status={rec.get('status')} err={rec.get('error')}")
    rows = rec.get("rows", [])
    for t in rows[:40]:
        print("   ", t[:220])
