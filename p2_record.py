#!/usr/bin/env python3
"""Phase-2A/2B record-check payload writer + runner (argv[1]=run dir)."""
import json, os, subprocess, sys

RUN = sys.argv[1]

checks = [
    # Phase 2A — first 15 registered leads, all attempted on their OWN portals this run
    ("h2 games", False, "own domain www.h2games.com/jobs is a marketing page: 0 job listings rendered (1 nav link only); MCF/LinkedIn Full-Stack Engineer (2026/2027 Graduate) lead absent from own domain - dropped"),
    ("societe generale", True, None),
    ("tüv süd", True, None),
    ("ncs group", True, None),
    ("bytedance", False, "jobs.bytedance.com /api/v1/search/job/posts returns a CN headhunter shell (HTTP 200, no job schema); own board not enumerable this run - not zero"),
    ("roche", True, None),
    ("singtel", True, None),
    ("synapxe", True, None),
    ("arup", True, None),
    ("augmentus", True, None),
    ("avetics global", False, "avetics.com/careers HTTP 200 marketing page, 0 job listings; MCF Junior Technical Program Manager Robotics lead absent from own domain - dropped"),
    ("alcon", True, None),
    ("collins aerospace", True, None),
    ("dxc technology", True, None),
    ("kla", True, None),
    # Phase 2B — manual-lookup leads processed
    ("a*star", False, "careers.a-star.edu.sg (SuccessFactors ASTARPRD) search + /api/jobs return JS shell, 0 parsable job rows; not enumerable this run - not zero"),
    ("amphenol fci", False, "amphenol-cs.com/careers blocked by Cloudflare challenge (HTTP 403); greenhouse slug probe 404; not enumerable - trainee-form lead excluded anyway"),
    ("applied materials", True, None),
]

roles = {
    "societe generale": ["Associate - Java Developer, Global Transaction Banking (SG) - tracked"],
    "tüv süd": ["Higher Associate Test Engineer (Industrial Products) req 6898 (retitle of tracked 6898)",
                "Higher Associate Engineer (Climatic Lab) req 7191 - own-domain link",
                "Associate Engineer (Electrical & Electronics) req 3720 - tracked"],
    "ncs group": ["469 postings / 100 SG sampled: #EG Junior Data Engineer (Databricks) 6000000001418787 tracked",
                  "#EG Business Analyst 6000000001333248 non-target",
                  "Junior Amazon Connect Solutions Associate 6000000001349184 tracked"],
    "roche": ["Attach & Train trainee programmes only (Buyer/Facilities/QC/Biotechnologist) - excluded"],
    "singtel": ["Associate Engineer, Service Desk (Networks) 1329905466 - NEW",
                "Associate Engineer family + Data Analyst 1366644366 tracked"],
    "synapxe": ["Uni Internship Jan-Jul 2027 wave (20+) + ITE internship - excluded",
                "Associate EUC Engineer / Assoc Systems Engr 59845144/59845844/59854744/59858444/59759244 tracked",
                "Assistant Lead Engineer .Net 59885544 is a 1-year contract - excluded"],
    "arup": ["Graduate Engineer leads are civil/structural/geotech/tunnels and non-SG (HK, KL, Toronto, Ottawa) - excluded"],
    "augmentus": ["Graduate Engineer, Software Developer, Unity Developer, Robotics Developer, Application Engineer (SG) tracked",
                  "Product Engineer / QA Engineer / AI Strategy Associate SG live on own domain"],
    "alcon": ["Associate, Automation & Control Engineering R-2026-49543/49581 (1-2 yrs exp) - excluded",
              "Associate, Mechanical Equipment Engineering tracked"],
    "collins aerospace": ["Operations Engineering Associate 01847809 live on careers.rtx.com (Singapore, FT) - tracked"],
    "dxc technology": ["Junior Software Engineer (Java) 51587968/51587969 tracked",
                       "Analyst II Software Engineering 51587720 (2+ yrs) - excluded",
                       "Data & AI Solutions Trainee / Onsite Engineer Trainee / GRIT trainees - excluded"],
    "kla": ["Junior/Manufacturing Design Engineer tracked",
            "System Design Engineer 2638456 + Electrical Design Engineer R&D 2638553 non-entry band - excluded"],
    "applied materials": ["Customer Engineer - iTeam (New College Graduate) 100703965584 tracked"],
}

written = []
for i, (company, success, error) in enumerate(checks):
    payload = {"company": company, "roles": roles.get(company, []), "success": success, "error": error}
    path = os.path.join(RUN, f"check_{i:02d}.json")
    with open(path, "w") as fh:
        json.dump(payload, fh)
    written.append(path)

for path in written:
    r = subprocess.run(["python3", "/home/kavin/jobscan/registry_cli.py", "record-check", path],
                       capture_output=True, text=True)
    name = os.path.basename(path)
    ok = r.returncode == 0
    print(name, "OK" if ok else "FAIL", (r.stderr or "")[:160].strip())
print("recorded", len(written))
