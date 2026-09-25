#!/usr/bin/env python3
import json
import re
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/phase2a_api.json"))
KEY = re.compile(r"graduate|associate|junior|entry|trainee|fresh|apprentice|intern", re.I)
for board in ["singtel", "synapxe"]:
    rows = d[board]["rows"]
    print(f"===== {board}: {len(rows)} rows; keyword-matching:", file=sys.stderr)
    for r in rows:
        t = r["title"]
        if KEY.search(t):
            print(f"{r['id']} | {r['date']} | {r['loc'][:20]} | {t[:100]}")
    print(f"----- {board} dated rows (last 60 by date field):")
    dated = [r for r in rows if r["date"]]
    def key(r):
        return r["date"]
    for r in sorted(dated, key=key, reverse=True)[:45]:
        print(f"{r['id']} | {r['date']} | {r['loc'][:20]} | {r['title'][:100]}")
