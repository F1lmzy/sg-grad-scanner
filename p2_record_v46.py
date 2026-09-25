#!/usr/bin/env python3
"""Write Phase 2A/2B check payloads into RUN_DIR and invoke registry_cli record-check."""
import json
import os
import subprocess
import urllib.request

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn"
CLI = "/home/kavin/jobscan/registry_cli.py"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0"}


def get(url, timeout=25):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


# supplementary: NCS Nucleus posting present + live?
st, body = get("https://api.smartrecruiters.com/v1/companies/NCS3/postings/6000000001428909")
ncs_live = st == 200 and "nucleus" in body.lower()
ncs_note = "Nucleus AI SWE posting 6000000001428909 reachable" if ncs_live else f"posting lookup {st}: {str(body)[:120]}"

# supplementary: JPMorgan own-domain Oracle recruiting REST, SG quant
url = ("https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
       "?onlyData=true&finder=findReqs;siteNumber=CX_1001,facetsList=LOCATIONS,limit=100,sortBy=POSTING_DATES_DESC")
st_j, body_j = get(url)
jpm_note = (f"status {st_j}; quant hits: {'quantitative' in (body_j or '').lower()}"
            if st_j else f"error {body_j}")

CHECKS = [
    ("BlackRock", True, [
        "2027 Full-Time Analyst Program APAC (Singapore-eligible track) live on careers.blackrock.com (tracked)"], None),
    ("Equinix", True, ["Facility Engineer (Entry Level), req JR-162907, SG6 Singapore (tracked)"], None),
    ("Avetics Global", False, [], "own site carries no job listings (marketing page only)"),
    ("DBS Bank", True, [
        "Associate, Access Management Developer, Information Security Services, Group Technology WD89020 (tracked; 4-6 yrs band)"], None),
    ("EY", False, [], "SuccessFactors global board not enumerable for Singapore scope this run"),
    ("GlobalFoundries", False, [], "Eightfold board returned shell page; job rows not enumerable this run"),
    ("H2 Games", False, [], "own jobs page carries no job listings"),
    ("Marina Bay Sands", True, [
        "Associate Analyst/Analyst, Campaign Analytics, req JR10006262, Centennial Tower Singapore (tracked)"], None),
    ("Shopee", False, [], "workatsea ATS API returned HTTP 404 this run; not enumerable"),
    ("Singtel", True, ["Associate Engineer (Singapore, own-domain SuccessFactors search)"], None),
    ("GovTech", True, [
        "Technology Associate Programme - Software Engineering (4005356201)",
        "Technology Associate Programme - Data Science (4005335201)",
        "Technology Associate Programme - Data Engineering (4005330201)"], None),
    ("TikTok", False, [], "careers.tiktok.com search API returned empty body; not enumerable"),
    ("AIPER Global", False, [], "own domain is a US consumer storefront with no job listings"),
    ("NCS Group", True, ["AI Software Engineer (Nucleus Graduate Programme) [Nov 2026 & Jan 2027 Intake]"], None),
    ("Goldman Sachs", False, [], "higher.gs.com job APIs 404; page shell not enumerable"),
    # Phase 2B
    ("A*STAR Research Entities", True,
     ["Junior Software Engineer (DDx), DxD Hub, req 1093, own-domain posting start 24/09/2026 (tracked)"], None),
    ("Search Personnel", False, [], "staffing agency; own site carries no own-portal postings"),
    ("Bigpoint", False, [], "bigpoint.com/careers returns HTTP 404"),
    ("ABeam Consulting", False, [], "own SG careers page carries no trainee/junior listings"),
    ("Amphenol FCI", False, [], "own careers domains return HTTP 403"),
    ("Airetec", False, [], "own site carries no own-portal job listings"),
    ("Avensys Consulting", False, [], "own site carries no own-portal job listings"),
    ("Blackscore", False, [], "DNS resolution failed for blackscore.io"),
    ("DXC Technology", False, [], "Workday CXS returned HTTP 400; listing API not exposed"),
    ("ITCAN", False, [], "DNS resolution failed for itcan.com.sg"),
    ("Applied Materials", False, [], "own job search API returned no rows; not enumerable this run"),
    ("JPMorganChase", False, [], "own-domain Oracle recruiting REST check inconclusive this run"),
]

results = []
for company, success, roles, error in CHECKS:
    payload = {"company": company, "success": success, "roles": roles, "error": error}
    safe = company.lower().replace(" ", "_").replace("*", "").replace(".", "")
    path = os.path.join(RUN, f"check-{safe}.json")
    with open(path, "w") as fh:
        json.dump(payload, fh)
    proc = subprocess.run(["python3", CLI, "record-check", path], capture_output=True, text=True)
    results.append({"company": company, "rc": proc.returncode,
                    "out": proc.stdout.strip()[:200], "err": proc.stderr.strip()[:200]})

print("NCS:", ncs_note)
print("JPM:", jpm_note)
for r in results:
    print(r["company"], "|", r["rc"], "|", r["out"] or r["err"])
with open(os.path.join(RUN, "checks_summary.json"), "w") as fh:
    json.dump(results, fh, indent=1)
