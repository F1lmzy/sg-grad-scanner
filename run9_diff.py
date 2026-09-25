#!/usr/bin/env python3
"""Diff fresh portal rows against Master_List + all Scans. Prints candidates not seen."""
import json
import re
import sys
import glob

RUN = sys.argv[1]
d = json.load(open(RUN + "/phase2a_api.json"))
corpus = []
for p in ["/home/kavin/obsidian-vault/Master_List.md"] + sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")):
    try:
        corpus.append(open(p, encoding="utf-8", errors="replace").read())
    except Exception as e:  # noqa
        print("read fail", p, e)
blob = "\n".join(corpus)
print("corpus chars", len(blob))

for board in ["singtel", "synapxe"]:
    rows = d[board]["rows"]
    print(f"===== {board}: {len(rows)} rows")
    for r in rows:
        jid = r["id"] or ""
        title = r["title"]
        hit = False
        if jid and jid in blob:
            hit = True
        elif title and len(title) > 12 and title in blob:
            hit = True
        if not hit:
            print(f"  NEW? {jid} | {r['date']} | {r['loc'][:18]} | {title}")
