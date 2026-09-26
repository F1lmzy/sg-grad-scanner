#!/usr/bin/env python3
"""Run 2026-09-26-4: write and apply registry record-check payloads."""
import json, subprocess, sys

RUN = sys.argv[1]
CLI = "/home/kavin/jobscan/registry_cli.py"

CHECKS = [
    ("DV Trading", True, None,
     "own Greenhouse board enumerated (72 postings, 8 Singapore): Junior Trader/Trading Assistant 4686253005 tracked (own-domain, 0-3 yrs); new row Trade Support Engineer (Hong Kong/Singapore, updated 24/09/2026) is an experienced trade-support/systems band; no new grad target"),
    ("HCLTech", False, "Phenom careers.hcltech.com country-facet render returned cookie-consent chrome only (1667 chars, 0 requisitions captured)", []),
    ("NCS Group", True, None,
     "SmartRecruiters NCS3 full board re-enumerated live (478 postings, 477 Singapore): AI SWE Nucleus 6000000001428909 + Digital Resilience Nucleus 6000000001421776 tracked; Fusion Poly 6000000001420623 / SAP Consulting Analyst 6000000001420146 poly/consulting tracks; #EG Junior Data Scientist 6000000001418925 + #EG Junior Data Engineer 6000000001418787 require SG Citizen/SPR; #EG Software Engineer (Java/OutSystems) 6000000001426250 recorded 22 Sep; #EG ServiceNow Developer 6000000001428241 = Minimum 3 years (excluded); Cloud Support Associate 6000000001357218 / Junior Amazon Connect Solutions Associate 6000000001349184 support bands; Robotics+Physical AI Engineer Intern 6000000001436844 internship; no new"),
    ("ByteDance", False, "jobs.bytedance.com/api/v1/search/job/posts returns HTTP 405 for GET and POST (supplier search API not exposed); render returns marketing shell", []),
    ("TikTok", False, "careers.tiktok.com search render returns the marketing shell (0 requisitions); no own-domain API exposed this run", []),
    ("Shopee", True, None,
     "own workatsea ATS list enumerated exhaustively this run (2589 postings walked, 421 rows city_id 25 = Singapore, requirements text read): NEW Procurement & Agency Data Analyst SPX Singapore J02129155 (Level Entry Level, Singapore, Bachelor's in Business/Business Analytics/Supply Chain, Excel+SQL, Python a plus, no years floor) - counted; excluded after rendering: Agent Application Algorithm Engineer J02134394, LLM Algorithm Engineer Post Training J02133944, AI Engineer Large Language Model J01990178, BI Analyst Marketplace Operations J02169230, BI Analyst (AI & Data Analytics) J02111716, Data Analyst Brand Analytics J00124639, Data Analyst Regional BI & Planning J01989475 (all Experienced / 1yr+ / postgraduate floors)"),
    ("Talentsis", False, "staffing agency own site carries no own-company posting list (no own-board surface)", []),
    ("DBS Bank", True, None,
     "own Workday CXS DBS_Careers Singapore search re-enumerated (112 SG rows): today's new rows are Senior Associate/AVP/VP/SVP bands or non-target functions; Group Technology entry rows unchanged - Associate Access Management Developer WD89020 (4-6 yrs, excluded 25 Sep), Associate CyArk/SOC/Cyber Security Engineer WD87204-1/WD88817/WD88825, Associate Business/Technical Business Analyst WD89004/WD88331-1, Associate SRE WD88695; no new"),
    ("Equinix", True, None,
     "own Workday CXS External Singapore search (17 SG rows): Facility Engineer (Entry Level) JR-162907 live at SG6 Singapore and tracked since 05 Sep; remainder Critical Facilities III-V / Network Engineer III / Staff Engineer / Director / Assistant PM / Logistics; no new"),
    ("Marina Bay Sands", True, None,
     "own Workday CXS External Singapore search (118 SG rows): F&B service, housekeeping, casino floor, concierge, events, Intern rows and accounting/facilities director bands; no live own-board row for the Campaign Analytics lead (tracked MBS Campaign Analytics dates from 13 Aug); no new"),
    ("Proofpoint", True, None,
     "own Workday tenant proofpoint.wd5/proofpointcareers re-queried: exactly 1 Singapore role, Associate Data Engineer R13389-1 (Posted 30+ Days Ago), tracked; no new"),
    ("Rockwell Automation", True, None,
     "own Workday CXS External_Rockwell_Automation Singapore search (22 SG rows): tracked Associate Firmware Engineer R26-6501 + Associate Project Engineer (Electrical) R26-5659 unchanged; newest rows = AI & Embedded Engineering Intern (internship, excluded) and Production Operator (non-target); no new"),
    ("GovTech", True, None,
     "own Greenhouse board enumerated (272 SG rows): Technology Associate Programme SWE 4005356201, Data Science 4005335201, Data Engineering 4005330201 tracked; Cybersecurity/Design/Product Management tracks non-target; Internship Programme 2026 Cycle 2 4005236201 is an internship; no new"),
    ("BlackRock", True, None,
     "own Radancy board careers.blackrock.com/search-jobs/Singapore enumerated: 18 Singapore roles, page 1 read with links; lead Analyst, DevOps Engineer - Service Management Group (92953471968) rendered in full = 2-4 years of experience, excluded; other SG rows Compliance/Wealth VP, Associate Infrastructure Credit, Aladdin Solutions Engineering VP, Aladdin Delivery Lead VP, Associate Database Administrator, ETF Change Manager VP, Data Engineer AWS VP, 2028 Full-Time Analyst Program (Tokyo); page 2 (8 further SG rows) unreachable - site pagination drops the location filter and reloads the unfiltered 332-job list (partial enumeration, not zero)"),
    ("QCP Group", True, None,
     "own Workable account API re-enumerated (14 postings): Junior Trader 359FDB688B tracked (counted 16:00 pass); Quantitative Risk Analyst 316DDE6B85 excluded on 'Proven experience in FX and Rates markets ... essential'; Quantitative Researcher 939A547F99 MPhil/PhD floor; AVP/VP Sales; Jan-Jun 2027 interns Temporary; no new"),
    ("AvePoint", True, None,
     "Greenhouse 6943742 Business Analyst cum Software Tester still live on own ATS (Singapore, updated 14 Sep 2026): JD requires three (3) years' experience as BA/Scrum Master/PO plus 2 years software testing - excluded on stated floor; no new"),
    ("Jump Trading", True, None,
     "Greenhouse 7460950 Quantamental Research Analyst | Trading Team still live (Singapore): Bachelor's in Finance/Economics/Mathematics + 3-6 years - excluded on stated floor; no new"),
    ("Synapxe", True, None,
     "due registered portal re-checked live on own SuccessFactors board: q='associate AND Singapore' -> 16 results; HealthTech Associate Programme rows Jan/Feb 2027 Systems 13986, Software 13985, Data Analyst 13987, Cybersecurity 13988, Aug/Sept 2026 Software Engineer 13431 and Sept/Oct 2026 Assoc Data Science Analyst 14040 all tracked; Associate Network Engineer - Operations (Cluster Office) 12962, Associate Network Engineer - Ops Support 14017, Associate Systems Engineer - Virtualisation 14026, Assistant Lead Analyst Business Analyst (Diagnostics) 13981 are IT-infra/BA bands with no fresh-graduate language; no new"),
    ("Roche", False, "SmartRecruiters company identifiers Roche/roche return totalFound 0 (careers site not served by that identifier); own search applies no location filter server-side; the live lead Equipment Optimization Engineer Trainee is an Attach & Train trainee programme (excluded)", []),
    ("Merck Group", False, "careers.merckgroup.com/en/search?q=graduate&location=Singapore redirects to /global/en marketing landing page (no requisition list rendered)", []),
    ("H2 Games", False, "h2games.com/jobs renders corporate culture/testimonial marketing copy only (4056 chars), no posting list or application surface", []),
]

results = []
for company, success, error, roles in CHECKS:
    payload = {"company": company, "success": bool(success),
               "error": error if isinstance(error, str) else None,
               "roles": roles if isinstance(roles, list) else []}
    path = f"{RUN}/check_{company.replace(' ', '_').replace('/', '_')}.json"
    with open(path, "w") as fh:
        json.dump(payload, fh)
    proc = subprocess.run(["python3", CLI, "record-check", path],
                          capture_output=True, text=True, timeout=90)
    ok = proc.returncode == 0
    results.append({"company": company, "ok": ok,
                    "out": (proc.stdout or proc.stderr).strip()[:160]})
    print(("OK  " if ok else "FAIL"), company, results[-1]["out"])
print(json.dumps({"checks": len(results), "ok": sum(1 for r in results if r["ok"])}))
