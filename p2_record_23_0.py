#!/usr/bin/env python3
"""Write per-company record-check payloads for run 2026-09-23-0 and apply them."""
import json
import os
import subprocess
import sys

RUN = sys.argv[1]
REPO = "/home/kavin/jobscan"

CHECKS = [
    ("govtech", True, None,
     ["Technology Associate Programme SWE 4005356201 / Data Science 4005335201 / Data Engineering 4005330201 live on own Greenhouse jobs.careers.gov.sg, tracked; Cybersecurity track 4005354201 live but out-of-scope/holding; programme is SG citizen/PR gated; no new"]),
    ("marina bay sands", True, None,
     ["Own Workday (marinabaysands.wd102 / External, searchText=Singapore): 350 SG reqs walked; tracked JR10007408 Data Analytics, JR10007821 Customer Analytics, JR10006262 Campaign Analytics; untracked SG cyber rows excluded on experience (Analyst Cyber Threat Intelligence JR10006850 1-3 yrs, Cyber Defense Analyst JR10008021 5-10 yrs); no new"]),
    ("blocktech", True, None,
     ["block-tech.io/careers live (16 listings rendered of 43 advertised): SG = Junior Quantitative Researcher Crypto Delta One + Quantitative Trader, both tracked; new listings Amsterdam (Junior SWE Core Tech, QR Options) or internships; no new SG role"]),
    ("tiktok", True, None,
     ["lifeattiktok.com graduate search XHR captured 12 unique 2027-Start graduate codes (A08457, A11832, A148939, A163174, A16457, A169493, A239304, A42633, A86183, A19139A, A200580A, A83472) - all tracked or non-target (PM/design/product-ops); www.tiktok.com search returned 0 rows (blocked); no new"]),
    ("ncs", True, None,
     ["Own SmartRecruiters NCS3 full walk (475 postings): NEW req 6000000001428909 (REF4R) '[Nov 2026 & Jan 2027 Intake] AI Software Engineer (Nucleus Graduate Programme)' released 2026-09-22T13:08Z, Full-time, Associate band, Singapore, 'Recent graduates with up to 2 years of working experience' - REPORTED this run; Communications Engineer (Nucleus) 1420053 = application closed; Fusion Poly 1420623 / 1420099 excluded (work-study track); prior Nucleus AI SWE 1420031 no longer listed"]),
    ("bytedance", False,
     "jobs.bytedance.com/en/search and lifeattiktok supplier search API returned 0 job rows this run (requestfailed + no XHR payloads captured); board not enumerable - recorded as failed check, NOT zero",
     []),
    ("roche", True, None,
     ["Own Phenom (careers.roche.com, country=Singapore): 27 SG rows; graduate-keyword rows are all 'Attach & Train' trainee programmes (Equipment Optimization, Reliability, Facilities, Validation, Utilities Project, Design & Capital Projects Engineer Trainee) - attachment/trainee band, excluded; no new FT grad role"]),
    ("singtel", True, None,
     ["Own SuccessFactors board (date-sorted SG page): Associate Engineer family tracked (ATO-voice 1366284466, Mobile Voice 1332023266, Service Desk 1329905466); newest SG rows are senior/manager/AIDA bands; no new graduate requisition"]),
    ("arup", True, None,
     ["jobs.arup.com SG search rendered in a real browser: graduate cohort rows are non-SG (Ottawa, Toronto, Hong Kong, Sydney); Singapore rows are experienced consultancy/senior; static SF HTML yields no parsable rows (JS board); no new SG grad role"]),
    ("augmentus", True, None,
     ["augmentus.tech/careers index enumerated (20 open roles): tracked graduate/robotics/software/unity/application/product/QA rows unchanged; new index entries are internships (AI Engineering, Software Developer SG, Robotics Engineer, Engineering, Product, Marketing), sales/finance/HR and a 6-month Product Operations contract -> excluded; no new FT grad role"]),
    ("avetics global", False, "avetics.com/careers renders a marketing page with no job listings (100 links, all products/services); no employer ATS - MCF lead dropped",
     []),
    ("alcon", True, None,
     ["Own Workday (alcon.wd5 / careers_alcon, SG): 5 SG rows; Associate, Automation & Control Engineering R-2026-49581 (posted 7 days ago) + Associate, Mechanical Equipment Engineering R-2026-48493 both tracked; no new"]),
    ("collins aerospace", True, None,
     ["Own Phenom host API (careers.rtx.com/widgets, country=Singapore; public search page is Cloudflare-gated 403): 129 SG rows; tracked Operations Engineering Associate 01847809, Associate Line Support Engineer 01870730, Trainee Workshop Engineer 01863875; no new in-scope"]),
    ("exyte", True, None,
     ["Own Phenom (careers.exyte.net, country=Singapore): 21 SG rows; only graduate requisitions are the tracked Graduate Engineer Tool Install 24015 and 24013; no new"]),
    ("synapxe", True, None,
     ["Own SuccessFactors board (date-sorted SG page, 170 rows referenced): HAP Jan/Feb 2027 Software Engineer 59145044, Systems Engineer 59144944, Data Analyst 59161944, Cybersecurity Analyst 59162244 all tracked; Sept/Oct 2026 Assoc Data Science Analyst 59894644 tracked; Sep additions senior band; no new"]),
    ("hcltech", True, None,
     ["Own Phenom SG facet (q=graduate, LIST view rendered in browser): exactly 1 SG row - Developer 155740, requires Singapore Citizen or PR -> excluded; /widgets API returns HTML for this host this run; no new"]),
    ("tüv süd", True, None,
     ["Own Phenom SG list rendered in browser: 24 SG results; graduate/associate rows are tracked (Higher Associate Test Engineer (Industrial Products) 6898, Higher Associate Engineer (Climatic Lab) 7191) or non-target (Inspectors, Lift & Escalator, Quality Management Consultant) + Talent Acquisition Intern excluded; no new"]),
    ("dxc technology", True, None,
     ["Own Workday (dxctechnology.wd1 / DXCJobs, searchText=Singapore): 21 SG reqs; Junior Software Engineer (Java) 51587968 / 51587969 tracked; the rest are trainee programmes (GRIT, Data & AI Solutions, Onsite) / 24x7 support / senior bands -> excluded; no new"]),
    ("kla", True, None,
     ["Own Workday (kla.wd1 / Search, searchText=Singapore): 156 SG-containing rows walked; tracked Junior/Manufacturing Design Engineer 2110116; Associate Test Engineer / Product Test Technician 2105211 is the tracked test-technician family (technicians excluded); other associate rows are Chennai/Milpitas -> non-SG; no new"]),
    ("keppel", True, None,
     ["Own Workday (keppel.wd3 / KeppelCareers, searchText=Singapore): 156 SG rows; no graduate-band SG posting beyond tracked Associate Programme 2027 mech/cooling roles; untracked Associate, Value Creation 10016198 and Associate, Investment 10015785 are non-target business/investment bands; no new in-scope"]),
    ("kpmg", True, None,
     ["Own SuccessFactors board careers.kpmg.com.sg (search 'Graduate AND Singapore', 56 results rendered): tracked Digital Village (Developer) GA 2027, DV-AI 58710844, FS Advisory (Data Analyst) 58746744, Forensic Data Analytics GA; new GA 2027 rows (Audit 59003644, Audit Technology Assurance 59012244, Explore Programme 58852044, Cyber Response 58747644, Cyber Defence 58747244, Cyber OT 58747444, Cyber Strategy & Governance 58748044, Technology Risk 58748244, SAP Tech Enablement 58748444, Customer Transformation 58842844/58746444, Fintech & Ventures 58744444, Economics & Regulation 58746844, Healthcare & Life Sciences 58748544, Risk & Regulatory 58740544, AAS 58746144) are audit/tax/advisory consulting tracks outside the target domains -> no new in-scope"]),
    ("shopee", True, None,
     ["Own workatsea ATS walk (2583 postings, city=Singapore filter): 33 SG graduate-band engineering titles; all map to tracked rows (incl. Backend ShopeePay J00356912, Multimodal AI & Trust Intelligence J02169839, AZPE J02045744, Business Security Data Platform J02047407); IT Compliance & Cybersecurity Analyst, Financial Service (2026 Graduate) J02044472 is the 2026-intake sibling of the tracked 2027 req J02170388; Associate, AI Automation & Prototyping J02156744 is Entry Level SG but Marketing/SEO no-code prototyping (non-engineering scope, not previously reported, judged non-target); no new in-scope"]),
    ("globalfoundries", True, None,
     ["Own Eightfold pcsx search (careers.gf.com, location=Singapore): 153 SG positions walked; associate family tracked (Equipment Litho 563980770563872, Process Litho 563980770464526, F7 Implant 563980768903319, Reliability Lab 563980770459433, Semicon SEA 2026 563980768975535, Backgrind 563980768904238, Jul 2026 drive 563980770153113); untracked rows are Sr. Associate Engineer (senior band) or the tracked Analyst Digital Mfg Data Science 563980770102203; no new"]),
    ("gic", True, None,
     ["Own SuccessFactors board (date-sorted SG): all current rows are AVP/VP/SVP bands; Analyst/Associate rows are Contract or 2-year contract -> excluded; no graduate-band requisition"]),
    ("rakuten viki", True, None,
     ["Own Workday (rakuten.wd1 / RakutenVikiSingapore): 14 SG reqs; tracked Associate/Software Engineer Data Platform 1033642, Associate Engineer SRE 1036735, Associate Engineer QA (Apps) 1033894; remainder senior/manager/intern; no new"]),
    ("ailytics", True, None,
     ["ailytics.ai/careers enumerated: Junior DevOps Engineer (Deployment & Networking) tracked (08 Sep, out-of-target domain); Operations Analyst Customer Success & Operations is Jakarta -> non-SG; Backend/Technical Solutions roles APAC Remote, not SG-located; no new"]),
    ("espressif systems", True, None,
     ["espressif.com Graduates page rendered in browser (20 postings; graduates filter): tracked AI Compiler Engineer, Graduate Engineer (Singapore | Shanghai, 2026.09.03) and the Embedded Software GE / Digital IC Design GE family; other visible rows are Experienced band (Senior Design Verification Engineer); no new FT graduate SG role"]),
    ("vsmc", True, None,
     ["vsmc.applyourjobs.com live (200): board renders 3 nav links only, no job listings and no SG grad target roles"]),
    ("h2 games", False, "h2games.com/jobs renders no job listings (14 links, nav only) - LinkedIn lead dropped, no employer ATS enumerable",
     []),
    ("interfood group", False, "interfood.com/en/careers/all-vacancies renders 200 with vacancies (Junior Trader NL, Supply Chain Planner Uruguay, Junior HR NL) - no Singapore vacancy; LinkedIn 'Junior Quant Trader' SG lead not on the company's own board -> dropped",
     []),
    ("abeam", True, None,
     ["abeamconsultingsingapore.applytojob.com enumerated (64 titles): consulting trainee scheme roles (Consulting Trainee Agentic Automation & AI, Consulting Trainee SAP, Junior Specialist Trainee Agentic AI Automation) are trainee band -> excluded; Agentic AI Specialist is Malaysia; remaining are senior consultant/SAP/BA bands -> no new in-scope"]),
    ("applied materials", True, None,
     ["Own Eightfold/Radancy board SG search rendered: tracked New College Graduate 2027 family + Customer Engineer - iTeam (New College Graduate) 100703965584; the SG-filtered view returned only Senior Internal Auditor (non-target) plus US roles; no new in-scope"]),
    ("a*star", True, None,
     ["careers.a-star.edu.sg live (200); junior family tracked (Junior Software Engineer DDx 1093, Junior Systems Engineer DxD Hub 1079, Junior Optics Engineer 1751, Junior Mechanical 2184, Junior Electrical 2186, Research Engineer MEMS 3188); nothing new since the 12:00 and 16:00 passes today"]),
]

applied = []
for i, (company, success, error, roles) in enumerate(CHECKS):
    path = os.path.join(RUN, f"check_{i:02d}.json")
    with open(path, "w") as fh:
        json.dump({"company": company, "roles": roles, "success": success,
                   "error": error}, fh)
    cp = subprocess.run(["python3", os.path.join(REPO, "registry_cli.py"),
                         "record-check", path], capture_output=True, text=True, cwd=REPO)
    ok = cp.returncode == 0
    applied.append((company, ok, cp.stdout.strip()[:120] or cp.stderr.strip()[:160]))
    print(f"{'OK ' if ok else 'ERR'} {company:24} {cp.stdout.strip()[:100] or cp.stderr.strip()[:140]}")

print(f"\nrecord-check applied: {sum(1 for a in applied if a[1])}/{len(applied)}")
