#!/usr/bin/env python3
"""Diff Phase-2 enumerated jobs against tracked corpus (Master_List + all Scans)."""
import glob
import json
import re
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/phase2_api.json"))["sources"]

corpus = ""
for f in ["/home/kavin/obsidian-vault/Master_List.md"] + glob.glob("/home/kavin/obsidian-vault/Scans/*.md"):
    corpus += open(f, encoding="utf-8", errors="ignore").read()
low = corpus.lower()

GRADHINT = re.compile(r"graduate|fresh grad|entry[- ]level|junior|associate|no experience|"
                      r"new college|early career|trainee|analyst", re.I)
BAD = re.compile(r"intern|co-?op|attachment|part[- ]time|contract|temporary|casual|"
                 r"senior|principal|staff |lead |director|manager|head of|vp\b|fellow|"
                 r"technician|phd|postdoc", re.I)
TARGET = re.compile(r"software|engineer|developer|data|machine learning|ml\b|ai\b|"
                    r"algorithm|robotics|embedded|electrical|electronic|quant|research|"
                    r"cyber|security|backend|frontend|full[- ]stack|platform|cloud|devops|"
                    r"network|systems|automation|analyst|scientist|sre", re.I)


def probe(tid, title):
    t = (title or "").strip()
    hits = []
    if tid:
        hits.append((f"id:{tid}", str(tid).lower() in low))
    if t:
        hits.append((f"title:{t[:70]}", t.lower() in low))
    return hits


print(f"{'SOURCE':22} {'GRAD+TARGET CANDIDATES (untracked first)':70}")
for src, rec in d.items():
    jobs = rec.get("jobs") or []
    cands = []
    for j in jobs:
        t = j.get("title") or ""
        if not GRADHINT.search(t) or BAD.search(t):
            continue
        if not TARGET.search(t):
            continue
        cands.append(j)
    if not cands:
        continue
    print(f"\n===== {src} ({len(jobs)} rows enumerated, {len(cands)} grad+target) =====")
    for j in cands:
        tid = j.get("id") or j.get("path") or ""
        hits = probe(tid if not str(tid).startswith("/") else "", j.get("title"))
        tracked = any(h[1] for h in hits)
        flag = "TRACKED" if tracked else "** NEW? **"
        print(f"  {flag} | {j.get('title')} | id={tid} | loc={j.get('loc') or j.get('city')} | "
              f"posted={j.get('posted') or j.get('released')} | type={j.get('type')} | "
              f"exp={j.get('exp')}")
