#!/usr/bin/env python3
"""Diff Workday/Phenom/SF fix-up results against the tracked corpus."""
import glob
import json
import re
import sys

RUN = sys.argv[1]
fix = json.load(open(RUN + "/phase2_fix.json"))

corpus = ""
for f in ["/home/kavin/obsidian-vault/Master_List.md"] + glob.glob("/home/kavin/obsidian-vault/Scans/*.md"):
    corpus += open(f, encoding="utf-8", errors="ignore").read()


def norm(s):
    s = (s or "").lower().replace("&amp;", "&")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


CN = norm(corpus)
GRAD = re.compile(r"graduate|fresh grad|entry[- ]level|junior|associate|new college|early career", re.I)
TARGET = re.compile(r"software|engineer|developer|data|machine learning|ml\b|ai\b|algorithm|"
                    r"robotic|embedded|electrical|electronic|quant|research|cyber|security|"
                    r"backend|frontend|full[- ]stack|platform|cloud|devops|network|systems|"
                    r"automation|analyst|scientist|sre|mechatronic|firmware", re.I)

for label, rec in fix.items():
    jobs = rec.get("jobs") or []
    if not label.startswith("wd_"):
        continue
    print(f"\n===== {label} ({len(jobs)} SG rows) =====")
    shown = 0
    for j in jobs:
        t = j.get("title") or ""
        if not (GRAD.search(t) and TARGET.search(t)):
            continue
        n = norm(t)
        mark = "tracked" if n and n in CN else "NEW?"
        print(f"  [{mark}] {t[:95]} | {j.get('path')} | {j.get('loc')} | {j.get('posted')}")
        shown += 1
    if not shown:
        print("   (no grad+target titles)")
