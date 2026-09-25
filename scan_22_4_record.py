#!/usr/bin/env python3
"""Phase-2 record-check payload writer + runner for run 2026-09-22-4 (argv[1]=run dir)."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]

checks = [
    # Phase 2A — registered leads, all attempted on their OWN portals this run
    ("tiktok", True, None),
    ("exyte", True, None),
    ("ey", True, None),
    ("globalfoundries", True, None),
    ("hcltech", True, None),
    ("ncs group", True, None),
    ("ncs", True, None),
    ("bytedance", False, "jobs.bytedance.com / lifeattiktok.com /api/v1/search/job/posts return HTTP 405 for this host and 0 XHR rows captured in a real browser; own board not enumerable this run - not zero"),
    ("roche", True, None),
    ("singtel", True, None),
    ("synapxe", True, None),
    ("arup", True, None),
    ("augmentus", True, None),
    ("avetics global", False, "avetics.com/careers HTTP 200 marketing page, 0 job listings; MCF Junior Technical Program Manager Robotics lead absent from own domain - dropped"),
    ("h2 games", False, "own domain www.h2games.com/jobs is a marketing page with 0 job listings; MCF/LinkedIn Full-Stack Engineer (2026/2027 Graduate) lead absent from own domain - dropped"),
    ("alcon", True, None),
    ("collins aerospace", True, None),
    ("dxc technology", True, None),
    ("kla", True, None),
    ("societe generale", True, None),
    ("tüv süd", True, None),
    # Phase 2B — manual-lookup leads processed
    ("a*star", True, None),
    ("amphenol fci", False, "amphenol-cs.com/careers blocked by Cloudflare challenge (HTTP 403); Greenhouse slug probe 404; not enumerable - trainee-form lead excluded anyway"),
    ("meinhardt", False, "agency/MCF listing only, no own-domain requisition list; dropped"),
    ("applied materials", True, None),
    # Phase 2C — due recurring portal
    ("bit official", True, None),
]

roles = {
    "tiktok": ["12 SG graduate codes captured from own search API (A08457, A11832, A148939, A16457, A169493, A19139A, A200580A, A213033, A239304, A42633, A83472, A86183) - all tracked or non-target"],
    "exyte": ["92 SG rows rendered (Phenom LIST view): Senior Engineer Civil/Structural 23675, Senior Manager Regional Strategic Sourcing 23470, Expert Corporate Controlling 23683, Senior Engineer I&C 22608, Senior Specialist Treasury 24566 - no graduate-level SG posting"],
    "ey": ["SG engineer slice 59 results; AI Solutions Developer 1406871333, Junior AI Engineers 1201028301, Cloud & Platform Engineer 1243496101 tracked; new rows are Manager/Senior Associate bands and (Contract - Renewable) roles - excluded"],
    "globalfoundries": ["first full SG enumeration this run: 150 postings via careers.gf.com/careers?start=N&location=Singapore",
                        "associate family unchanged incl. newest req 563980770744439 Assoc Eng Equipment Engineering (Lithography) posted 1 day ago = repost of tracked Lithography associate role",
                        "tracked: 563980770563873, 563980769721429, 563980770464526, 563980770563870, 563980770464500, 563980769499787, 563980770464489"],
    "hcltech": ["Phenom SG facet: q=graduate returns only Developer req 155740 (Singapore Citizen or Permanent Resident required) - excluded",
                "Developer req 25722 Singapore is a generic delivery Developer JD with no graduate/entry indicator - non-graduate band"],
    "ncs group": ["SmartRecruiters NCS3 full walk: 471 postings / 470 SG",
                  "NEW #EG Software Engineer (Java & OutSystems Preferred) 6000000001426250 posted 22 Sep - Contract type AND 'only Singaporeans will be considered' - excluded",
                  "NEW #EG AI Security Specialist 6000000001424463 (mid-senior), #EG AI Consultant Lead 6000000001422161 (lead) - excluded",
                  "tracked: #EG Talend Developer 6000000001080411, #EG Data Engineer 6000000001407353, #EG Prompt Engineer/Designer 6000000001358921, Engineer Digital Resilience Nucleus 6000000001421776"],
    "ncs": ["same NCS3 SmartRecruiters board walk as ncs group - no new eligible SG graduate role"],
    "roche": ["Attach & Train trainee programmes only (Equipment Optimization / Reliability Engineer Trainee) - excluded"],
    "singtel": ["own SF board walked with pagination: 283 SG rows, nothing newer than 21 Sep beyond tracked Associate Engineer, Service Desk (Networks) 1329905466",
                "Associate Engineer pool (1331004866, 1331951466/1566/1866/1966/2666, 1362670766, 1367137266, 1363222366, 1328344566 IPNO) tracked or senior"],
    "synapxe": ["own SF board walked: 170 SG rows",
                "NEW Senior Systems Analyst - Machine Learning Engineer (NGEMR) 59966544 (22 Sept) and Senior Systems Engineer - DLP 59927644 (21 Sept) - senior bands, excluded",
                "tracked: HAP Aug/Sept SWE 51254344, HAP Sept/Oct Assoc Data Science Analyst 59894644, CRM System Analyst 59887744"],
    "arup": ["Graduate Engineer leads civil/structural/geotechnical and graduate cohort rows non-SG - excluded"],
    "augmentus": ["careers index live; tracked Graduate Engineer, Software Developer, Unity Developer, Robotics Developer, Application Engineer, Product Engineer, QA Engineer; new index entries are sales/HR/finance - non-target"],
    "alcon": ["Associate, Automation & Control Engineering R-2026-49543/49581 (1-2 yrs) - excluded; Associate, Mechanical Equipment Engineering tracked"],
    "collins aerospace": ["Operations Engineering Associate 01847809 live on careers.rtx.com (Singapore, FT) - tracked"],
    "dxc technology": ["Junior Software Engineer (Java) 51587968/51587969 tracked; Analyst II Software Engineering 51587720 (2+ yrs) and the trainee family - excluded"],
    "kla": ["Junior/Manufacturing Design Engineer tracked; System Design Engineer 2638456 + Electrical Design Engineer R&D 2638553 non-entry band - excluded"],
    "societe generale": ["Associate - Java Developer, Global Transaction Banking req 26000HU1 tracked; no new SG graduate req"],
    "tüv süd": ["Higher Associate Engineer (Climatic Lab) req 7191 + Higher Associate Test Engineer (Industrial Products) req 6898 tracked"],
    "a*star": ["own board enumerable in a real browser this run: 688 postings (q=junior -> 77, q=graduate -> 43)",
               "NEW Junior Systems Engineer, DxD Hub req 1079",
               "NEW Junior Optics Engineer, Integrated Medical Technology req 1751",
               "NEW Research Engineer, Device Characterization (MEMS), IME req 3188",
               "tracked: Junior Software Engineer (DDx) req 1093, Junior Electrical Engineer req 2186 (own-domain link added; JD titles it 1-year contract), Junior Mechanical Engineer req 2184 (own-domain link added), Research Officer (Bioinformatics SWE) req 2883"],
    "applied materials": ["Customer Engineer - iTeam (New College Graduate) 100703965584 tracked"],
    "bit official": ["bit.com/sg/careers-students HTTP 200 client-rendered; only the BIT Rising Star Graduates Program graduate track; graduate reqs still hosted on LinkedIn only, no own-domain listing - no new"],
}

written = []
for i, (company, success, error) in enumerate(checks):
    payload = {"company": company, "roles": roles.get(company, []), "success": success, "error": error}
    path = os.path.join(RUN, f"check_{i:02d}.json")
    with open(path, "w") as fh:
        json.dump(payload, fh)
    written.append(path)

ok = failed = 0
for path in written:
    r = subprocess.run(["python3", "/home/kavin/jobscan/registry_cli.py", "record-check", path],
                       capture_output=True, text=True)
    if r.returncode == 0:
        ok += 1
    else:
        failed += 1
    print(os.path.basename(path), "OK" if r.returncode == 0 else "FAIL",
          (r.stderr or "").strip()[:160])
print("recorded", ok, "of", len(written), "failed", failed)
