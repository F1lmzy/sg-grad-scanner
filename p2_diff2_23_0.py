#!/usr/bin/env python3
"""Normalised diff of Phase-2 enumerated jobs vs tracked corpus."""
import glob
import json
import re
import sys

RUN = sys.argv[1]
ALL = "--all" in sys.argv
d = json.load(open(RUN + "/phase2_api.json"))["sources"]
meta = json.load(open(RUN + "/shopee_meta.json"))
city = {k: v for k, v in meta.get("flat_locations", {}).items()}
flat = []
try:
    raw = json.load(open(RUN + "/shopee_meta.json"))
except Exception:
    raw = {}
print("city 25 ->", json.dumps(meta.get("flat_locations", {}).get("25")))

corpus = ""
for f in ["/home/kavin/obsidian-vault/Master_List.md"] + glob.glob("/home/kavin/obsidian-vault/Scans/*.md"):
    corpus += open(f, encoding="utf-8", errors="ignore").read()


def norm(s):
    s = (s or "").lower()
    s = s.replace("&amp;", "&").replace("&#39;", "'")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


CN = norm(corpus)

GRADHINT = re.compile(r"graduate|fresh grad|entry[- ]level|junior|associate|new college|"
                      r"early career|trainee|no experience", re.I)
BAD = re.compile(r"intern|co-?op|attachment|part[- ]time|contract|temporary|casual|"
                 r"senior|principal|staff |lead |director|manager|head of|vp\b|fellow|"
                 r"phd|postdoc", re.I)
TARGET = re.compile(r"software|engineer|developer|data|machine learning|ml\b|ai\b|"
                    r"algorithm|robotic|embedded|electrical|electronic|quant|research|"
                    r"cyber|security|backend|frontend|full[- ]stack|platform|cloud|devops|"
                    r"network|systems|automation|analyst|scientist|sre|chip|silicon|"
                    r"mechatronic|firmware|asIC", re.I)

SKIP = {"vsmc_static", "avetics_static", "h2games_static", "augmentus_static",
        "blocktech_static", "espressif_static", "ailytics_static"}

for src, rec in d.items():
    jobs = rec.get("jobs") or []
    if not jobs:
        print(f"\n===== {src}: 0 rows (status={rec.get('status')} err={rec.get('error')}) =====")
        continue
    if src in SKIP and not ALL:
        continue
    out = []
    for j in jobs:
        t = j.get("title") or ""
        loc = str(j.get("loc") or "")
        if src == "shopee":
            if str(j.get("city")) != "25":
                continue
        if not ALL and not GRADHINT.search(t):
            continue
        if not ALL and BAD.search(t):
            continue
        if not ALL and not TARGET.search(t):
            continue
        nt = norm(t)
        tracked = nt and nt in CN
        out.append((tracked, t, j))
    print(f"\n===== {src}: {len(jobs)} rows, {len(out)} in-band =====")
    for tracked, t, j in sorted(out, key=lambda x: x[0]):
        mark = "tracked" if tracked else "NEW?"
        print(f"  [{mark}] {t[:95]} | {j.get('id') or j.get('path')} | loc={j.get('loc') or j.get('city')} "
              f"| posted={j.get('posted') or j.get('released')} | type={j.get('type')}")
