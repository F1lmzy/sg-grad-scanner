#!/usr/bin/env python3
"""Filter enumerated SG rows to entry-band candidates and grep the vault for each."""
import json
import os
import re
import subprocess
import sys

RUN = sys.argv[1]
VAULT = "/home/kavin/obsidian-vault"
data = json.load(open(os.path.join(RUN, "p2a-enum.json")))

ENTRY = re.compile(r"graduate|grad\b|junior|associate|entry|fresh|trainee|campus|analyst i\b|assistant engineer",
                   re.I)
TARGET_DOMAIN = re.compile(
    r"software|engineer|developer|data|machine learning|ml\b|ai\b|artificial|robotics|robot|"
    r"embedded|firmware|electronic|electrical|quant|algorithm|cloud|devops|platform|backend|"
    r"front|full.?stack|systems|cyber|network|research|technology|tech",
    re.I)

# preload vault text once
txt = []
for root, _dirs, files in os.walk(VAULT):
    if "/.git" in root:
        continue
    for f in files:
        if f.endswith(".md"):
            try:
                txt.append(open(os.path.join(root, f), errors="ignore").read())
            except OSError:
                pass
blob = "\n".join(txt)
blob_n = "".join(ch.lower() for ch in blob if ch.isalnum())
print("vault chars:", len(blob))

report = {}
for key in ("ncs", "govtech", "pwc"):
    rows = data.get(key) or []
    cands = []
    for r in rows:
        t = r.get("title") or ""
        if not ENTRY.search(t):
            continue
        if not TARGET_DOMAIN.search(t):
            continue
        tn = "".join(ch.lower() for ch in t if ch.isalnum())
        tracked = tn in blob_n
        cands.append({"title": t, "tracked": tracked, **{k: v for k, v in r.items() if k != "title"}})
    report[key] = {"total_sg": len(rows), "candidates": cands,
                   "untracked": [c for c in cands if not c["tracked"]]}
    print(f"\n== {key}: sg={len(rows)} candidates={len(cands)} untracked={len(report[key]['untracked'])}")
    for c in report[key]["untracked"]:
        print("   UNTRACKED:", json.dumps(c, ensure_ascii=False)[:200])

json.dump(report, open(os.path.join(RUN, "p2a-diff.json"), "w"), indent=1)
