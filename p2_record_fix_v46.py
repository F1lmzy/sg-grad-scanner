#!/usr/bin/env python3
"""Re-record checks with registry-canonical company keys."""
import json
import os
import subprocess

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn"
CLI = "/home/kavin/jobscan/registry_cli.py"

FIX = [
    ("A*STAR", True,
     ["Junior Software Engineer (DDx), DxD Hub, req 1093, own-domain posting start 24/09/2026 (tracked)"], None),
    ("ABeam", False, [], "own SG careers page carries no trainee/junior listings"),
    ("JPMorgan Chase", False, [], "own-domain Oracle recruiting REST returned no Singapore quant rows this run"),
]

for company, success, roles, error in FIX:
    path = os.path.join(RUN, "checkfix-" + company.lower().replace("*", "star").replace(" ", "_") + ".json")
    with open(path, "w") as fh:
        json.dump({"company": company, "success": success, "roles": roles, "error": error}, fh)
    proc = subprocess.run(["python3", CLI, "record-check", path], capture_output=True, text=True)
    print(company, "|", proc.returncode, "|", (proc.stdout.strip() or proc.stderr.strip())[:220])

# unregistered 2B drops: not persisted, recorded only here for the report
print(json.dumps({"dropped_unregistered": [
    "Search Personnel", "Bigpoint", "Airetec", "Avensys Consulting",
    "Blackscore", "ITCAN"]}))
