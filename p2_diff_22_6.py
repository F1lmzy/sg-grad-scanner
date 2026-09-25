#!/usr/bin/env python3
"""Diff Singtel SF paginated rows + print JD snippets for run 2026-09-22-6."""
import json
import re
import subprocess
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/details.json"))
obs = "/home/kavin/obsidian-vault"

seen = set()
rows = []
for p in d["singtel_paged"]:
    for r in p["rows"]:
        k = r["path"].split("/")[3] if len(r["path"].split("/")) > 3 else r["path"]
        if k in seen:
            continue
        seen.add(k)
        rows.append(r)
print("singtel unique rows:", len(rows))
GRAD = re.compile(r"associate|graduate|engineer|junior|trainee|entry", re.I)
BAD = re.compile(r"senior|manager|director|head|lead\b|intern", re.I)
for r in rows:
    t = r["title"]
    if not GRAD.search(t) or BAD.search(t):
        continue
    try:
        out = subprocess.run(["rg", "-c", "-i", "-F", t[:55], obs],
                             capture_output=True, text=True, timeout=40).stdout.strip()
        hits = sum(int(x.split(":")[-1]) for x in out.splitlines() if x) if out else 0
    except Exception:  # noqa
        hits = -1
    print(f"{hits:>3} | {t[:90]} | {r['path']}")

for k in ("singtel_tac_maintenance", "singtel_satellite", "ncs_assoc_cyber_grc",
          "rtx_01870730_1", "alcon_mech_equip", "rockwell_ape"):
    v = d.get(k) or {}
    txt = (v.get("text") or "")
    print("\n#####", k, v.get("status"), "len", len(txt))
    print(re.sub(r"\s+", " ", txt)[:1500])
