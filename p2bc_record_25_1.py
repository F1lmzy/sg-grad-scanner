#!/usr/bin/env python3
"""Record Phase-2B/2C check payloads."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]
CLI = "/home/kavin/jobscan/registry_cli.py"

PAYLOADS = [
    # Phase 2B
    ("infineon", ["Infineon Eightfold SG board fully paged: 128 SG rows; only 3 entry-band rows are International Graduate Program (IGP) marketing/sales - non-target"], True, None),
    ("accenture", ["Accenture AccentureCareers SG rows enumerated (40 via Singapore query): all manager/associate-director/senior bands + internship; tracked Software Engineer Associate 14599712 unchanged, no entry-band new"], True, None),
    ("applied materials", [], False, "jobs.appliedmaterials.com Radancy /api/jobs returns HTML not JSON - SG board not enumerable this run"),
    ("a*star", [], False, "careers.a-star.edu.sg/search JS shell in static fetch (52470 bytes, no listing rows) - not enumerable without browser; Junior SWE (DDx) 1093 tracked"),
    ("jpmorgan chase", ["JPMorgan Oracle CX_1001 SG: 85 reqs; 2027 Software Engineer Program Full Time Analyst 210780870 tracked; QTR Associate rows 210788975/210788998/210789012 require Associate/VP band + advanced degree; Commodities Quant Trading Analyst 210738947 requires at least 1 year - excluded"], True, None),
    ("abeam", ["ABeam Singapore JazzHR board HTTP 200: Consulting Trainee (SAP / SuccessFactors) + Agentic AI Specialist (Malaysia) + manager roles - no new in-scope SG engineering role"], True, None),
    ("xiaomi", [], False, "careers.xiaomi.com DNS resolution failure - own board not reachable this run"),
    # Phase 2C
    ("alcon", ["Alcon Workday careers_alcon: 26 SG rows enumerated; associate band = manufacturing/QC/MS&T/supply-chain + technician/production; no new in-scope graduate engineering role"], True, None),
    ("ailytics", ["Junior DevOps Engineer (Deployment & Networking) live on ailytics.ai, tracked 08 Sep - no new"], True, None),
    ("espressif systems", ["Espressif SG graduate classification index live: Embedded Software, Graduate Engineer + AI Compiler Engineer, Graduate Engineer both tracked - no new"], True, None),
    ("gic", ["GIC SuccessFactors SG board IS enumerable via static fetch: 20 SG rows; all AVP/VP/SVP bands or contract Analyst/Associate (contract) - no entry-level full-time grad role"], True, None),
    ("kla", ["KLA Workday Search: 73 SG rows enumerated; tracked Junior/Manufacturing Design Engineer 2110116; newest SG rows are Applications Development Engineer, Optical Systems Engineer, System Design Engineer, Manufacturing Design Engineer (electrical/optics) - non-entry bands, no new"], True, None),
    ("vsmc", [], False, "vsmc.applyourjobs.com serves a JS template with !JOBCODE placeholders - no parsable reqs"),
]

results = []
for i, (company, roles, ok, err) in enumerate(PAYLOADS, 1):
    path = os.path.join(RUN, f"chk2-{i:02d}.json")
    with open(path, "w") as fh:
        json.dump({"company": company, "roles": roles, "success": ok, "error": err}, fh, indent=1)
    p = subprocess.run([sys.executable, CLI, "record-check", path],
                       capture_output=True, text=True, cwd="/home/kavin/jobscan")
    results.append({"company": company, "rc": p.returncode,
                    "err": (p.stderr or "").strip()[:200]})
    print(f"{company:20s} rc={p.returncode} {results[-1]['err'] or 'ok'}")

json.dump(results, open(os.path.join(RUN, "p2bc-record-results.json"), "w"), indent=1)
