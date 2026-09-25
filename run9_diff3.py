#!/usr/bin/env python3
import glob
import json
import re
import sys

RUN = sys.argv[1]
blob = "\n".join(open(p, encoding="utf-8", errors="replace").read()
                 for p in ["/home/kavin/obsidian-vault/Master_List.md"] +
                 sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")))
d = json.load(open(RUN + "/phase2a_api2.json"))

ncs = d["ncs_sg"]["rows"]
print("== NCS rows", len(ncs))
BAND = re.compile(r"graduate|junior|entry|associate|trainee|fresh|software engineer|data engineer|"
                  r"data scientist|machine learning|ai |engineer", re.I)
for r in ncs:
    t = r["title"]
    if not BAND.search(t):
        continue
    jid = r["id"]
    if jid in blob or (len(t) > 12 and t in blob):
        continue
    print(f"  CAND {jid} | {r['released']} | {r['type']} | {t}")

for label in ("dxc_wd", "alcon_wd", "kla_wd_maybe_search"):
    print(f"== {label}")
    for j in d[label]["jobs"]:
        t = j["title"]
        sid = (j["path"] or "").split("_")[-1]
        hit = sid and sid in blob
        if not hit and len(t) > 12 and t in blob:
            hit = True
        print(f"   {'TRACKED' if hit else 'CAND   '} {sid} | {j['posted']} | {j['loc']} | {t}")
