#!/usr/bin/env python3
"""Print self-ordered static-portal link dumps for manual review."""
import json
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/phase2_api.json"))["sources"]
for src in ("augmentus_static", "avetics_static", "h2games_static", "blocktech_static",
            "espressif_static", "ailytics_static", "vsmc_static", "arup_sf",
            "singtel_sf", "synapxe_sf", "gic_sf", "roche_phenom", "rtx_phenom"):
    rec = d.get(src) or {}
    print(f"\n===== {src} status={rec.get('status')} rows={len(rec.get('jobs') or [])} "
          f"err={rec.get('error')}")
    for j in (rec.get("jobs") or [])[:60]:
        print("   ", (j.get("title") or "")[:110], "|", (j.get("path") or j.get("id") or "")[:90])
