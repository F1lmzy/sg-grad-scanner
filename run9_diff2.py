#!/usr/bin/env python3
"""Filter fresh rows to grad/entry-target band only and diff vs corpus."""
import json
import re
import sys
import glob

RUN = sys.argv[1]
d = json.load(open(RUN + "/phase2a_api.json"))
blob = "\n".join(open(p, encoding="utf-8", errors="replace").read()
                 for p in ["/home/kavin/obsidian-vault/Master_List.md"] +
                 sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")))
BAND = re.compile(r"\bgraduate|junior|entry[- ]level|fresh grad|trainee|associate engineer|"
                  r"new grad|software engineer|data scientist|machine learning|algorithm|"
                  r"embedded|robotics|electrical|electronic|research engineer|research officer|"
                  r"associate\b", re.I)
BAD = re.compile(r"senior|director|lead\b|manager|head of|principal|staff\b|intern|"
                 r"contract|part[- ]time|architect|consultant", re.I)
for board in ["singtel", "synapxe"]:
    rows = d[board]["rows"]
    print(f"===== {board}: {len(rows)}")
    for r in rows:
        t = r["title"]
        if not BAND.search(t) or BAD.search(t):
            continue
        jid = r["id"] or ""
        if (jid and jid in blob) or (len(t) > 12 and t in blob):
            continue
        print(f"  CAND {jid} | {r['date']} | {r['loc'][:18]} | {t}")
