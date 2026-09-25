#!/usr/bin/env python3
"""Write per-company record-check payloads for this run and apply them via registry_cli."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]
JOBDIR = "/home/kavin/jobscan"
phase1 = json.load(open(os.path.join(RUN, "phase1.json")))

sys.path.insert(0, JOBDIR)
import careers_registry as cr  # noqa: E402

# (company label for record_check lookup, roles evidence, success, error)
checks = []

# --- Phase 2A: the 15 registered leads processed this run ---
p2a = {
    "DBS Bank": (["2A own Workday DBS_Careers SG rows walked (24 rows): newest = WD89020 Associate, Access Management Developer, Information Security Services (posted 2 days ago, tracked/excluded 25 Sep for 4-6 yrs) + WD89049 SVP Hedge Fund Credit Risk (posted today). No new entry-band engineering role; no grad-band row newer than 2026-09-23"],
                True, None),
    "EXYTE SINGAPORE PTE. LTD.": (["2A Phenom careers.exyte.net SG facet: static LIST render returns the JS shell with 0 job links (not-enumerable statically); tracked Graduate Engineer Tool Install row unchanged"],
                                  False, "phenom careers.exyte.net SG LIST render = JS shell, 0 job links (HTTP 200, 115k bytes)"),
    "EY": (["2A own SF board careers.ey.com (50 rows parsed): newest rows are Senior Associate IT Auditor, Associate/Consultant Payroll, Assistant/Senior FS Audit, AI Solutions Developer 1406871333 (tracked), Junior AI Engineers 1201028301 (tracked); DevOps Engineer / Senior Associate, Data & AI lead = senior band -> excluded. No new entry-band engineering role"],
           True, None),
    "GlobalFoundries": (["2A/2C own Eightfold careers.gf.com SG (60 newest positions by timestamp): top group posted 2026-09-24 = Associate Engineer (F7 CFM) 563980768903362 (tracked/reported 25 Sep), Sr. Engineer Manufacturing Operations, Deputy Director/Principal Technology Program Manager, Principal Process Engineering, Digital Innovation Intern; 2026-09-23 group = Software Engineer (AI Applications) 563980770601252 (tracked/reported 25 Sep) + Principal Agentic AI Engineer + Engineer Integration & Yield + Assoc Eng Equipment Engineering (Lithography) 563980770744441/744493 (tracked family). Lead 'Associate Engineer, Litho Equipment (300mm Fab)' = tracked JR-2602853 family. No new distinct entry-band role"],
                        True, None),
    "H2 Games": (["2A own site h2games.com/jobs: 0 job listings (marketing/culture page + /jobs index only) - lead not verifiable on company portal"], False,
                 "own site publishes no job listings (0 postings)"),
    "Rockwell Automation": (["2A own Workday rockwellautomation.wd1 External_Rockwell_Automation SG (25 rows): Lead 'Associate Firmware Engineer' R26-6501 = posted 22 days ago, already tracked (04 Sep); new SG rows since = Sourcing Engineer R26-7240 (7d), Manufacturing Engineer R26-7048 (7d), AI & Embedded Engineering Intern R26-6305 (posted today, intern -> excluded); remainder senior/technician/production bands. No new entry-band role"],
                            True, None),
    "Shopee": (["2A/2C own ATS ats.workatsea.com job list walk (421 Singapore rows, city_id=25): every engineering graduate title is tracked (Backend Search J02192133, Backend Marketplace Buyer J02044436, Backend Order Ops J02048392, AI Automation & Prototyping J02156744, 2027 Graduate batch); untracked SG graduate titles are marketing/HR/legal/BD/ops or interns; Technical Product Manager Marketplace App & Mobile J02189101 (2027 Graduate) = product management, non-target. Lead 'Backend Engineer, Search (2027 Graduate)' = tracked. No new role"],
               True, None),
    "Singtel": (["2A own SF board date-sorted (50 rows, newest first): top two = Engineer (Tier 2) 1366418466 (excluded one band above entry, 25 Sep) and Associate Engineer (Tier 1.5) 1366418066 (reported 25 Sep, tracked); next rows Accounts Executive, QA Engineer/Manager, Delivery Manager, System Planning Manager, intern. Lead 'Associate Engineer, IPNO (Networks)' remains tracked on the own board; no new entry-band engineering row since 24 Sep"],
                True, None),
    "Synapxe": (["2A own SF board (50 rows): newest = ITE/Uni internship wave (2027) + Sept/Oct 2026 Assoc Data Science Analyst 59894644 (tracked); HAP Jan/Feb 2027 SWE 59145044 / Systems 59144944 / Data Analyst 59161944 / Cybersecurity 59162244 tracked. No new entry-band role"],
                True, None),
    "Marina Bay Sands": (["2A own Workday External SG (37 rows): Associate Analyst/Analyst, Campaign Analytics JR10006262 is a 30+ day old posting and already tracked; new SG rows are interns (Business Analyst, Cyber Security, QA), SVP/Assistant Manager/F&B bands. No new entry-band technical role"],
                         True, None),
    "Goldman Sachs": (["2A own portal higher.gs.com: api paths /api/v1/jobs, /api/search, /api/roles all 404 on this run's probe; SG results page renders client-side only. Lead 'The Core Engineering, Risk, Metrics & Analytics Platform, Associate, Singapore' was excluded 25 Sep as the experienced Associate band. Recorded not-enumerable, not zero"],
                      False, "higher.gs.com job APIs 404 (client-side rendered SG results page); lead JD previously reviewed as experienced Associate band"),
    "GovTech Singapore": (["2A own Greenhouse board (jobs.careers.gov.sg / boards-api govtech): all six Technology Associate Programme tracks tracked (SWE 4005356201, Data Engineering 4005330201, Data Science 4005335201, Cybersecurity 4005354201, Design 4005325201, Product Management 4005359201). No new role"],
                          True, None),
    "NCS Group": (["2A/2C own SmartRecruiters NCS3 full walk (478 postings, 477 Singapore): newest SG rows by release date = [Uni Jan-Jun 2027] Robotics and Physical AI Engineer Intern REF1782G (2026-09-25, intern -> excluded) and Talent Management Intern REF1872Z (intern -> excluded); Cyber Security Development Engineer (Day1, Tenable) RQ26-01781 (24 Sep) JD = 'experienced Vulnerability Management System Engineer', design/architecture band -> excluded; Senior/Cloud Platform Engineer (24 Sep) senior; #EG ServiceNow Developer REF1866H JD = 'Minimum 3 years of relevant experience' -> excluded; #EG ServiceNow Lead Developer REF1867B lead band; #EG ServiceNow suite REF1426C/1427K/1428D/1429U/1430I/85S = BA/UX/architect/low-code with 4-6 yrs preferred -> excluded; entry-level sibling RQ26-01423-1-1 Cyber Security Development Engineer (Tenable and Rapid7) JD = 'Singapore Citizen only' + 1-3 yrs -> excluded; tracked AI SWE Nucleus REF4R 1428909 / Fusion Poly / SAP Consulting Analyst unchanged. No new eligible role"],
                True, None),
    "TIKTOK PTE. LTD.": (["2A/2C own supplier search API: careers.tiktok.com /api/v1/public/supplier/search/job/posts HTTP 200 with empty body, lifeattiktok.com equivalent HTTP 405, careers.tiktok.com /api/v1/search/job/posts empty; supplier search endpoint still unusable this run. Leads (Backend SWE Graduate Global LIVE Fund Safety / LIVE Transaction / FullStack Client Audio-Video 2027 Start) are the tracked 2027 graduate codes family. Recorded not-enumerable, never zero"],
                         False, "tiktok supplier search API unusable (200/empty, lifeattiktok 405)"),
    "AIPER GLOBAL PTE. LTD.": (["2A own site aiper.com/pages/careers = US consumer storefront, 0 job listings; Junior Algorithm Engineer / Junior Embedded Engineer leads not verifiable on the company's own portal"], False,
                               "own site is a consumer storefront with no listings"),
}

for label, (roles, ok, err) in p2a.items():
    checks.append({"company": label, "roles": roles, "success": ok, "error": err})

# --- Phase 2B: manual-lookup set (first 10) ---
p2b = {
    "SEARCH PERSONNEL PRIVATE LIMITED": (["2B: staffing agency, no employer careers portal - dropped (aggregator/agency posting, not an apply surface)"], False,
                                         "staffing agency: no own-company careers portal"),
    "Bigpoint GmbH": (["2B: bigpoint.net/jobs 404, no reachable own careers portal on the Singapore lead - dropped"], False, "own careers page unreachable (404)"),
    "AMPHENOL FCI CONNECTORS SINGAPORE PTE. LTD.": (["2B: amphenol-cs.com careers behind Cloudflare challenge (HTTP 403) - not enumerable; GRADUATE ENGINEER TRAINEE form is an excluded trainee band regardless"], False,
                                                     "Cloudflare challenge HTTP 403"),
    "ABeam Consulting": (["2B: own board carries consulting trainee scheme / SAP / senior bands; Agentic Automation & AI trainee leads are consulting-band, non-target domain"], True, None),
    "Infineon Technologies": (["2B/2A own Eightfold jobs.infineon.com SG (30 newest by timestamp): all new rows are Internships or Senior/Staff/Principal bands; SG graduate band is the IGP marketing/sales programme (non-target). No new entry-band engineering role"],
                              True, None),
    "A*STAR RESEARCH ENTITIES": (["2B/2A own SF board careers.a-star.edu.sg walked in the browser this run: q=junior = 76 results (8 pages), q=graduate = 45 results (5 pages). NEW eligible: req 688 Robotics Software Engineer (ROS-I Embodied AI), ARTC - 'Bachelor or Master degree (fresh/recent graduates welcome)', Python/C++/ROS2/Gazebo/Isaac Sim, robot learning + embodied AI, posted 02/04/2026, live own-domain -> REPORTED this run. Own-domain resolution: req 2862 Research Engineer, Process Module Development, APM, IME = the tracked LinkedIn 'Research Engineer, Process Modules (APM, IME)' row ('Fresh graduates with a passion for semiconductor process development are encouraged to apply'), count unchanged. Excluded after JD review: 3186 Electrical & Embedded Engineer DxD (5-10 yrs), 3300 Mechanical Engineer DxD (2-3 yrs, repost of tracked req 2184 family), 2887 Research Engineer Equipment FAB IME (Nitec/Diploma equipment-maintenance band), 2644 Manufacturing AI Systems Architect (6-10 yrs), 822 Research Engineer (ARD/ATI) SIMTech (min 3 yrs, mechanical design), 1749 Biophysical Engineer DxD (postdoc preferred), 3210 Senior Research Engineer (AIC), 3211 Associate/Senior Associate Digitalisation (diploma ops-automation), 2955 Research Officer BTI (wet-lab biotech), 3220 Associate Scholar Development (admin); 1079/1751/3188/2184/2186/3267/1093/2883 tracked"],
                              True, None),
    "DXC TECHNOLOGY SERVICES SINGAPORE PTE. LTD.": (["2B: DXC Workday DXCJobs SG - Junior Software Engineer (Java) reqs + GRIT trainee rows unchanged from the 25 Sep pass; no new grad-band requisition on this check"], True, None),
    "AVENSYS CONSULTING PTE. LTD.": (["2B: consultancies/staffing reseller; own site has no employer-posted listings for the Graduate Software Developer lead - dropped"], False, "no employer-posted listings on own site"),
    "Applied Materials South East Asia": (["2B: jobs.appliedmaterials.com Radancy/Workday-style board - keyword search API 404 on this probe (static HTML only); tracked Customer Engineer iTeam New College Grad 100703965584 unchanged. Recorded not-enumerable, never zero"], False,
                                         "board search API 404 (static shell only)"),
    "BLACKSCORE PTE. LTD.": (["2B: DNS/host resolution failure for the company domain - lead not verifiable"], False, "domain unresolvable"),
}
for label, (roles, ok, err) in p2b.items():
    checks.append({"company": label, "roles": roles, "success": ok, "error": err})

# --- Phase 2C: due registered portal (ncs) + others rechecked ---
p2c = {
    "ncs": (["2C recurring portal recheck (smartrecruiters:NCS3, 478 postings / 477 SG walked this run): no new eligible SG entry-band role - see the NCS Group entry for the full inclusion/exclusion list (newest SG rows are interns, and every non-intern addition since 22 Sep is an experienced/senior/contract band)"], True, None),
}
for label, (roles, ok, err) in p2c.items():
    checks.append({"company": label, "roles": roles, "success": ok, "error": err})

written = []
for i, payload in enumerate(checks):
    path = os.path.join(RUN, f"check-{i:02d}.json")
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=1)
    written.append(path)

applied, failed = [], []
for path in written:
    proc = subprocess.run([sys.executable, os.path.join(JOBDIR, "registry_cli.py"),
                           "record-check", path], capture_output=True, text=True)
    label = json.load(open(path))["company"]
    if proc.returncode == 0:
        applied.append(label)
    else:
        failed.append({"company": label, "stderr": proc.stderr.strip()[:200]})

print(json.dumps({"applied": applied, "failed": failed}, indent=1))
