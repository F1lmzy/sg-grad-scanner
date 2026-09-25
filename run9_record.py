#!/usr/bin/env python3
"""Write per-company check payloads into RUN_DIR and invoke registry_cli.py record-check."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]
CLI = "/home/kavin/jobscan/registry_cli.py"

CHECKS = [
    ("shopee", ["Backend Engineer, Search (2027 Graduate)",
                "Cybersecurity Engineer (Web Security) - Information Security (2027 Graduate)",
                "Security Engineer (Security Operation Center), Information Security (2027 Graduate)"], True, None),
    ("ncs group", ["Software Engineer (Kotlin & React Preferred)",
                   "Engineer, Digital Resilience Fusion (January 2027 Intake)"], True, None),
    ("bytedance", [], False, "own board API 405 on jobs.bytedance.com / lifeattiktok.com; SG graduate board not enumerable this run"),
    ("roche", ["Manufacturing Biotechnologist - Train & Place"], True, None),
    ("singtel", ["Associate Engineer pool (field/OSP network infrastructure)"], True, None),
    ("arup", ["Graduate engineer cohort rows are non-SG only"], True, None),
    ("augmentus", ["Graduate Engineer", "Software Developer", "Robotics Developer", "Product Engineer", "QA Engineer"], True, None),
    ("avetics global", [], False, "own domain is a marketing page with 0 job listings"),
    ("alcon", ["Associate, Automation & Control Engineering"], True, None),
    ("collins aerospace", ["Operations Engineering Associate"], True, None),
    ("exyte", ["Graduate Engineer Tool Install"], True, None),
    ("ey", [], True, None),
    ("globalfoundries", ["Assoc Eng Equipment Engineering (Litho)", "Associate Engineer, Reliability Lab",
                         "Assoc Eng Equipment Engineering (Metrology)"], True, None),
    ("h2 games", [], False, "own jobs page renders no listings (marketing content only)"),
    ("hcltech", ["Developer (Singapore Citizen/PR required)"], True, None),
    ("synapxe", ["Associate Network Engineer - Ops Support (Infra Operations)",
                 "Assoc Business Analyst - Electronic Medical Record (EMR) systems (NGEMR)"], True, None),
    ("tiktok", [], False, "supplier search API returns unfiltered global results; SG graduate filter not enumerable this run"),
    ("dxc technology", ["Junior Software Engineer (Java)"], True, None),
    ("kla", ["Junior/Manufacturing Design Engineer (Mechanical / Systems)"], True, None),
    ("tüv süd", ["Higher Associate Engineer (Climatic Lab)", "Associate Engineer, Battery Lab",
                 "Engineer (Switchgears)"], True, None),
    ("search personnel", [], False, "staffing agency, no employer ATS"),
    ("xiaomi", [], False, "careers.xiaomi.com DNS failure"),
    ("abeam", [], False, "no own-domain SG graduate engineering requisition enumerated this run"),
    ("amphenol fci", [], False, "HTTP 403 Cloudflare challenge"),
    ("aiper global", [], False, "consumer hardware storefront, no employer ATS"),
    ("recruitflash", [], False, "HTTP 404, staffing agency"),
    ("astar", ["Junior Systems Engineer (DxD Hub) 1079", "Junior Software Engineer (DDx) 1093",
               "Junior Optics Engineer 1751", "Junior Mechanical Engineer 2184",
               "Junior Electrical Engineer 2186"], True, None),
    ("accenture", ["Software Engineering New Associate (Fresh Diploma Graduate Program)"], True, None),
    ("applied materials", ["New College Graduate 2027", "Customer Engineer - iTeam (New College Graduate)"], True, None),
    ("bigpoint", [], False, "bigpoint.net/jobs 404; no SG careers presence"),
    ("house of amber nectar", [], False, "no reachable employer ATS"),
]

ok = fail = 0
for company, roles, success, error in CHECKS:
    payload = {"company": company, "roles": roles, "success": success, "error": error}
    path = os.path.join(RUN, "check.json")
    with open(path, "w") as fh:
        json.dump(payload, fh)
    res = subprocess.run(["python3", CLI, "record-check", path], capture_output=True, text=True)
    line = (res.stdout or res.stderr).strip()
    if res.returncode == 0:
        ok += 1
    else:
        fail += 1
    print(f"{company}: rc={res.returncode} {line[:160]}")
print(f"record-check ok={ok} fail={fail}")
