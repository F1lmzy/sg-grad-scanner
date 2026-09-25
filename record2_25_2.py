#!/usr/bin/env python3
"""Second pass: record checks for companies whose registry keys differ from lead labels."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]
JOBDIR = "/home/kavin/jobscan"

checks = [
    {"company": "a*star",
     "roles": ["2B/2A own SF board careers.a-star.edu.sg walked in a real browser: q=junior = 76 results (8 pages), q=graduate = 45 results (5 pages). NEW eligible: req 688 Robotics Software Engineer (ROS-I Embodied AI), ARTC - 'Bachelor or Master degree (fresh/recent graduates welcome)', Python/C++ + ROS/ROS2 + Gazebo/Isaac Sim, robot learning / imitation + reinforcement learning / embodied AI, posting start 02/04/2026, live own-domain -> REPORTED this run. Own-domain resolution: req 2862 Research Engineer, Process Module Development, APM, IME = tracked LinkedIn 'Research Engineer, Process Modules (APM, IME)' row ('Fresh graduates with a passion for semiconductor process development are encouraged to apply'), count unchanged. Excluded after JD review: 3186 Electrical & Embedded Engineer DxD (5-10 yrs, mentors juniors), 3300 Mechanical Engineer DxD (2-3 yrs; repost of tracked req 2184 family), 2887 Research Engineer Equipment FAB IME (Nitec/Diploma equipment-maintenance band), 2644 Manufacturing AI Systems Architect (6-10 yrs), 822 Research Engineer (ARD/ATI) (min 3 yrs, mechanical design), 1749 Biophysical Engineer DxD (postdoc preferred), 3210 Senior Research Engineer (AIC), 3211 Associate/Senior Associate Digitalisation (diploma ops-automation), 2955 Research Officer BTI (wet-lab biotech), 3220 Associate Scholar Development (admin). Tracked: 1093/1079/1751/2184/2186/2883/3188/3267"],
     "success": True, "error": None},
    {"company": "infineon",
     "roles": ["2B/2A own Eightfold jobs.infineon.com SG (30 newest by timestamp): every recent SG row is an Internship (Data Management, IT BA, Agentic AI for Hardware Test Automation, Data Scientist, Full Stack Developer) or a Senior/Staff/Principal/Director band; the SG graduate band is the IGP marketing/sales programme (non-target). No new entry-band engineering role; LinkedIn IGP leads resolved and excluded"],
     "success": True, "error": None},
    {"company": "dxc technology",
     "roles": ["2B DXC Workday dxctechnology SG: Junior Software Engineer (Java) reqs 51587968/51587969 and GRIT trainee rows unchanged from the 25 Sep pass; Public Cloud Engineer 51588501 excluded (5+ yrs). No new grad-band requisition on this check"],
     "success": True, "error": None},
    {"company": "applied materials",
     "roles": ["2B jobs.appliedmaterials.com (radancy:jobs.appliedmaterials.com): keyword-search API path 404 on this probe, static shell only; tracked Customer Engineer - iTeam (New College Graduate) req 100703965584 unchanged. Recorded not-enumerable, never zero"],
     "success": False, "error": "radancy board keyword-search API 404 on this probe (static shell only)"},
    {"company": "abeam",
     "roles": ["2B ABeam own board (applytojob:abeamconsultingsingapore): current rows are the consulting trainee scheme, SAP functional and senior consultant bands; the 'Consulting Trainee - Agentic Automation & AI' lead is a consulting-advisory band, non-target domain -> excluded"],
     "success": True, "error": None},
    {"company": "amphenol fci",
     "roles": ["2B: amphenol-cs.com careers behind a Cloudflare challenge (HTTP 403) - not enumerable; the GRADUATE ENGINEER TRAINEE posting is an excluded trainee band regardless"],
     "success": False, "error": "Cloudflare challenge HTTP 403 on own careers site"},
]
written = []
for i, payload in enumerate(checks):
    path = os.path.join(RUN, f"check2-{i:02d}.json")
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=1)
    written.append(path)

applied, failed = [], []
for path in written:
    proc = subprocess.run([sys.executable, os.path.join(JOBDIR, "registry_cli.py"),
                           "record-check", path], capture_output=True, text=True)
    label = json.load(open(path))["company"]
    (applied if proc.returncode == 0 else failed).append(label)
print(json.dumps({"applied": applied, "failed": failed}))
