#!/usr/bin/env python3
"""Final step: write application-queue.json, enqueue, then commit acknowledged direct-ATS ids."""
import json, os, subprocess, sys

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-ry5pckgn"
JOBS = [
 {"company": "GlobalFoundries", "title": "Software Engineer (AI Applications)",
  "location": "Singapore", "url": "https://careers.gf.com/careers/job/563980770601252",
  "job_id": "563980770601252", "source": "eightfold:careers.gf.com", "priority": 5},
 {"company": "Singtel", "title": "Associate Engineer (Tier 1.5)",
  "location": "Singapore", "url": "https://groupcareers.singtel.com/job/Associate-Engineer-%28Tier-1.5%29-Sing/1366418066/",
  "job_id": "1366418066", "source": "sf:groupcareers.singtel.com", "priority": 4},
 {"company": "GlobalFoundries", "title": "Associate Engineer (F7 CFM)",
  "location": "Singapore", "url": "https://careers.gf.com/careers/job/563980768903362",
  "job_id": "563980768903362", "source": "eightfold:careers.gf.com", "priority": 4},
 {"company": "A*STAR (IHDP)", "title": "Research Officer, Bioinformatics",
  "location": "Singapore", "url": "https://careers.a-star.edu.sg/default/job/Research-Officer%2C-Bioinformatics-%28Institute-for-Human-Development-&-Potential-A%2ASTAR%29/3267-en_GB/",
  "job_id": "3267", "source": "sf:careers.a-star.edu.sg", "priority": 3},
 {"company": "Maybell Quantum", "title": "Junior Mechanical Engineer",
  "location": "Singapore", "url": "https://job-boards.greenhouse.io/maybellquantum/jobs/5433462008",
  "job_id": "5433462008", "source": "greenhouse:maybellquantum", "priority": 2},
]
p = os.path.join(RUN, "application-queue.json")
json.dump(JOBS, open(p, "w"), indent=1)
r = subprocess.run([sys.executable, "/home/kavin/jobscan/application_queue.py", "enqueue", p],
                   capture_output=True, text=True)
print("ENQUEUE rc=", r.returncode)
print((r.stdout or "").strip()[:2000])
print((r.stderr or "").strip()[:800])

ack = os.path.join(RUN, "seen-ack.json")
json.dump(["greenhouse:maybellquantum:5433462008"], open(ack, "w"), indent=1)
r2 = subprocess.run([sys.executable, "/home/kavin/jobscan/sg_ats_fetch.py", "--commit-seen", ack],
                    capture_output=True, text=True)
print("COMMIT rc=", r2.returncode)
print((r2.stdout or "").strip()[:800])
print((r2.stderr or "").strip()[:400])
print("seen_ids now:", open("/home/kavin/jobscan/seen_ids.json").read()[:400])
