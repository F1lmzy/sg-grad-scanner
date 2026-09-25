#!/usr/bin/env python3
"""Analyse gf2.json (argv[1])."""
import json
import re
import sys

d = json.load(open(sys.argv[1]))
print("GF total:", d.get("gf_total"), "rows:", len(d.get("gf_rows", [])))
kw = re.compile(r"assoc|associate|junior|graduate|entry|engineer i\b|technician|new college|fresh", re.I)
for r in d.get("gf_rows", []):
    if kw.search(r["text"]):
        print("  ", r["text"][:150], "|", r["href"].split("/")[-1])

for key in ("astar_all", "astar_grad", "ey_all", "hcltech_25722", "bit_students"):
    rec = d.get(key, {})
    print("\n" + "=" * 25, key, rec.get("status"))
    print(rec.get("text", "")[:2600])
