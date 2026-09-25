#!/usr/bin/env python3
"""Fix-ups: A*STAR key, register Goldman own portal, retry the checks that failed."""
import json, os, subprocess, sys

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-ry5pckgn"
CLI = "/home/kavin/jobscan/registry_cli.py"
reg = json.load(open("/home/kavin/jobscan/careers_registry.json"))

# 1. A*STAR is registered under 'a*star'
src = open(os.path.join(RUN, "check_astar.json")).read()
d = json.loads(src)
d["company"] = "a*star"
p = os.path.join(RUN, "check_a_star.json")
json.dump(d, open(p, "w"), indent=1)
r = subprocess.run([sys.executable, CLI, "record-check", p], capture_output=True, text=True)
print("a*star:", "OK" if r.returncode == 0 else "FAIL", (r.stdout or r.stderr).strip()[:120])

# 2. Goldman Sachs own portal (higher.gs.com) -> register then record
gadd = {"company": "goldman sachs", "url": "https://higher.gs.com/results?LOCATION=Singapore",
        "portal": "gs:higher.gs.com",
        "roles": ["SG search = 35 matches; no entry-band engineering role (Core Engineering Associate /roles/180915 is the experienced Associate band)"]}
p = os.path.join(RUN, "add_goldman.json")
json.dump(gadd, open(p, "w"), indent=1)
r = subprocess.run([sys.executable, CLI, "add", p], capture_output=True, text=True)
print("add goldman:", "OK" if r.returncode == 0 else "FAIL", (r.stdout or r.stderr).strip()[:160])
gchk = {"company": "goldman sachs", "success": True, "roles": gadd["roles"], "error": None}
p = os.path.join(RUN, "check_goldman.json")
json.dump(gchk, open(p, "w"), indent=1)
r = subprocess.run([sys.executable, CLI, "record-check", p], capture_output=True, text=True)
print("check goldman:", "OK" if r.returncode == 0 else "FAIL", (r.stdout or r.stderr).strip()[:120])

# 3. report which payload companies are absent from the registry (no persistence possible)
missing = []
for f in sorted(os.listdir(RUN)):
    if not f.startswith("check_"): continue
    c = json.load(open(os.path.join(RUN, f)))["company"]
    if c not in reg:
        missing.append(c)
print("UNREGISTERED (no record persisted):", ", ".join(missing))
