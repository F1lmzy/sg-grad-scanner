#!/usr/bin/env python3
"""Inspect gf_browser.json captures (argv[1]=file)."""
import json
import re
import sys

d = json.load(open(sys.argv[1]))
for key in ("gf_sg", "synapxe_59966544", "ey_sg"):
    rec = d.get(key, {})
    print("=" * 20, key, rec.get("status"), rec.get("error"))
    print("BODY:", rec.get("body", "")[:3000])
    print("LINKS:", (rec.get("links") or [])[:25])
    for x in rec.get("xhr", []):
        print("XHR:", x.get("url", "")[:160], "len", len(x.get("body", "")))
        b = x.get("body", "")
        if "positions" in b or "job_post" in b or "jobTitle" in b:
            print("   sample:", b[:800])
    print()
