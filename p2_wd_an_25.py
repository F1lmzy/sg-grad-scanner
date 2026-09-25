#!/usr/bin/env python3
"""Diff Workday rows vs vault; flag candidate new SG entry-level target roles."""
import json, re, sys, glob

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-ry5pckgn"
d = json.load(open(sys.argv[1]))
vault = ""
for p in ["/home/kavin/obsidian-vault/Master_List.md"] + sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")):
    vault += open(p, encoding="utf-8", errors="ignore").read()
vlow = vault.lower()

GRAD = re.compile(r"graduate|entry[- ]level|junior|associate|fresh|campus|analyst\b|engineer|developer|scientist|software|data|ai\b|ml\b|robotic|embedded|electr", re.I)
BAD = re.compile(r"intern|contract|temporary|part[- ]time|apprentice|attachment|co-?op|casual|senior|sr\.|lead\b|principal|manager|director|head of|vp\b|president|architect|technician", re.I)

for portal, qs in d.items():
    seen, keep = {}, []
    for q, v in qs.items():
        if not isinstance(v, dict) or "rows" not in v: continue
        for r in v["rows"]:
            if r["url"] in seen: continue
            seen[r["url"]] = 1
            keep.append(r)
    print("=" * 25, portal, f"({len(keep)} unique rows)")
    for r in keep:
        if not re.search(r"singapore", r["loc"] or "", re.I):
            continue
        tk = any(t and t.lower() in vlow for t in [r["title"]])
        if tk: continue
        flag = "GRAD-ISH" if GRAD.search(r["title"]) and not BAD.search(r["title"]) else "other"
        if flag == "other" and not GRAD.search(r["title"]):
            continue
        print(f"  [{flag}] {r['title']} | {r['loc']} | {r['posted']} | {r['url']}")
