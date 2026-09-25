#!/usr/bin/env python3
"""ID diff for Singtel SF rows (run 2026-09-22-6)."""
import json
import re
import subprocess
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/details.json"))
OBS = "/home/kavin/obsidian-vault"
seen, rows = set(), []
for p in d["singtel_paged"]:
    for r in p["rows"]:
        m = re.search(r"/(\d+)/?$", r["path"])
        jid = m.group(1) if m else ""
        if not jid or jid in seen:
            continue
        seen.add(jid)
        rows.append({"title": r["title"], "jid": jid, "url": "https://groupcareers.singtel.com" + r["path"]})


def rg(t):
    try:
        r = subprocess.run(["rg", "-c", "-F", t, OBS], capture_output=True, text=True, timeout=40)
        s = r.stdout.strip()
        return sum(int(x.split(":")[-1]) for x in s.splitlines() if x) if s else 0
    except Exception:  # noqa
        return -1


GRAD = re.compile(r"associate|graduate|junior|trainee|engineer", re.I)
BAD = re.compile(r"senior|manager|director|head\b|lead\b", re.I)
untracked = []
for r in rows:
    if not GRAD.search(r["title"]) or BAD.search(r["title"]):
        continue
    h = rg(r["jid"])
    tag = "OK " if h else "NEW"
    if not h:
        untracked.append(r)
    print(f"{tag} hits={h:<3} {r['title'][:80]} | {r['jid']}")
print("\nuntracked:", len(untracked))
json.dump(untracked, open(RUN + "/singtel_untracked.json", "w"), indent=1)
