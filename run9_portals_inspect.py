#!/usr/bin/env python3
"""Inspect captured portal XHR bodies, print text + any job-like entries."""
import json
import re
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/portals.json"))
for name, rec in d.items():
    print(f"===== {name} status={rec['status']} err={rec['error']} textlen={len(rec['text'])}")
    print("TEXT:", rec["text"][:900].replace("\n", " | "))
    # find widget bodies that look like job lists
    for f in rec["captured"]:
        u = f["url"]
        if "/widgets" in u and len(f["body"]) > 500:
            try:
                j = json.loads(f["body"])
            except Exception:
                continue
            s = json.dumps(j)
            if re.search(r'"jobTitle"|"title"|"jobSeqNo"|"reqId"', s) and re.search(r"singapore", s, re.I):
                print("  WIDGET", u, len(f["body"]))
                print("   ", s[:1500])
