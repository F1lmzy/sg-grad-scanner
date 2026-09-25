#!/usr/bin/env python3
import glob
import json
import re

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-4ab2uuv9"
blob = "\n".join(open(p, encoding="utf-8", errors="replace").read()
                 for p in ["/home/kavin/obsidian-vault/Master_List.md"] +
                 sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")))
d = json.load(open(RUN + "/shopee_jobs.json"))
rows = d["rows"]
pat = re.compile(r"2026 graduate|2027 graduate|2026 graduates", re.I)
eng = re.compile(r"backend|software|algorithm|machine learning|\bai\b|data engineer|embedded|"
                 r"electrical|robotics|quant|frontend|full.?stack|platform engineer|"
                 r"security engineer|cybersecurity|data scien", re.I)
for r in rows:
    t = r["job_name"]
    if not (pat.search(t) and eng.search(t)):
        continue
    inblob = t in blob
    print(f"{'TRACKED' if inblob else 'CAND   '} | {r['id']} | {r['job_id']} | {t}")
