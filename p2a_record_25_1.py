#!/usr/bin/env python3
"""Write Phase-2A check payloads (registry company names) and record them."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]
CLI = "/home/kavin/jobscan/registry_cli.py"

PAYLOADS = [
    ("ncs group", ["NCS SmartRecruiters NCS3 HTTP 200: 478 postings, 477 SG; entry-band set unchanged (Nucleus AI SWE 1428909 tracked, Communications Engineer 1420053 closed for 2026, Assoc Cyber GRC 1093332 = May posting)"], True, None),
    ("govtech", ["GovTech Greenhouse 276 open, all Singapore; TAP tracks 4005356201/4005330201/4005335201/4005354201/4005325201/4005359201 all already tracked"], True, None),
    ("maybell quantum", ["Maybell Quantum Greenhouse 22 open, 3 Singapore; Junior Mechanical Engineer 5433462008 tracked 25 Sep"], True, None),
    ("tiktok", [], False, "careers.tiktok.com supplier search API HTTP 400 (EOF) - board not enumerable this run"),
    ("aiper global", ["aiper.com/pages/careers HTTP 200 but publishes no own-portal job listings (consumer storefront/marketing page) - MCF lead not verifiable on own portal"], True, None),
    ("hcltech", ["careers.hcltech.com Phenom SG-facet list render HTTP 200, 132613 bytes; no new SG graduate full-time role (Developer 155740 SG Citizen/PR-gated, Developer 25722 non-graduate band)"], True, None),
    ("pwc singapore", ["PwC Workday Global_Campus_Careers HTTP 200: 133 reqs, 9 SG rows; all reviewed - 741283WD tracked, 741174WD/740909WD/741166WD/727272WD Risk/Assurance advisory, remainder internships"], True, None),
    ("talentsis", ["talentsis.com HTTP 200, marketing/agency site with no own-portal job listings - MCF lead not verifiable"], True, None),
    ("arup", ["jobs.arup.com SG search HTTP 200; SG set = Graduate Civil Engineer + Jan-Apr 2027 interns, non-target"], True, None),
    ("augmentus", ["augmentus.tech/careers index HTTP 200; tracked Graduate Engineer/Software Developer/Unity Developer/Robotics Developer/Application Engineer/Product Engineer/QA Engineer unchanged; remainder interns/sales/HR"], True, None),
    ("avetics global", ["avetics.com/careers HTTP 200 but no own-portal listings captured"], True, None),
    ("bit official", ["bit.com/sg/careers-students HTTP 200; publishes graduate-programme description only, no own job listings for the Graduate Hiring Golang lead"], True, None),
    ("bw offshore", ["bwoffshore.csod.com careersite HTTP 200 but CSOD SPA shell (5332 bytes) with no parsable reqs - not enumerable"], True, None),
    ("bytedance", [], False, "jobs.bytedance.com search API HTTP 405 (method not allowed) - board not enumerable this run"),
    ("collins aerospace", ["careers.rtx.com job 01847809 Operations Engineering Associate HTTP 200 (398439 bytes) - tracked row live"], True, None),
]

results = []
for i, (company, roles, ok, err) in enumerate(PAYLOADS, 1):
    path = os.path.join(RUN, f"chk-{i:02d}.json")
    with open(path, "w") as fh:
        json.dump({"company": company, "roles": roles, "success": ok, "error": err}, fh, indent=1)
    p = subprocess.run([sys.executable, CLI, "record-check", path],
                       capture_output=True, text=True, cwd="/home/kavin/jobscan")
    results.append({"company": company, "rc": p.returncode,
                    "out": (p.stdout or "").strip()[:200], "err": (p.stderr or "").strip()[:200]})
    print(f"{company:20s} rc={p.returncode} {results[-1]['err'] or 'ok'}")

json.dump(results, open(os.path.join(RUN, "p2a-record-results.json"), "w"), indent=1)
