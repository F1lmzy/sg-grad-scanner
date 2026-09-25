#!/usr/bin/env python3
import glob
import json
import re

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-4ab2uuv9"
blob = "\n".join(open(p, encoding="utf-8", errors="replace").read()
                 for p in ["/home/kavin/obsidian-vault/Master_List.md"] +
                 sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")))
d = json.load(open(RUN + "/phase2a_api3.json"))
jobs = d["gf"]["jobs"]
print("GF", len(jobs), "err", d["gf"]["error"])
BAND = re.compile(r"associate|assoc|graduate|junior|entry|engineer|technician", re.I)
BAD = re.compile(r"principal|senior|sr\.|staff|manager|director|lead", re.I)
for j in jobs:
    t = j["name"] or ""
    if not BAND.search(t) or BAD.search(t):
        continue
    inb = t in blob
    print(f"{'TRACKED' if inb else 'CAND   '} | {j['id']} | {j['posted']} | {j['loc']} | {t}")
