#!/usr/bin/env python3
"""Phase 2B + remaining Phase 2A probes: own-domain reachability for manual-lookup leads."""
import json
import urllib.request
import urllib.error

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"}
OUT = {}


def get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read().decode("utf-8", "replace")
            return {"status": r.status, "len": len(b), "body": b}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": f"HTTP {e.code}"}
    except Exception as e:
        return {"status": None, "error": f"{type(e).__name__}: {e}"}


def probe(name, url, needles, headers=None):
    r = get(url, headers=headers)
    res = {"url": url, "status": r.get("status"), "len": r.get("len"), "error": r.get("error")}
    body = (r.get("body") or "").lower()
    for n in needles:
        res[n] = n.lower() in body
    OUT[name] = res
    return r


# BlackRock APAC grad page + known program URL
probe("blackrock_grad", "https://careers.blackrock.com/students-and-graduates-apac",
      ["aladdin", "full-time analyst", "singapore", "graduate analyst"])
probe("blackrock_job", "https://careers.blackrock.com/job/sydney/2027-full-time-analyst-program-apac/45831/90599500976",
      ["2027 full-time analyst", "aladdin"])

# A*STAR own domain (SuccessFactors) - Junior Software Engineer DDx
probe("astar_ddx", "https://careers.a-star.edu.sg/search/?q=Junior%20Software%20Engineer",
      ["junior software engineer", "ddx"])

# Applied Materials own board
probe("applied", "https://jobs.appliedmaterials.com/api/jobs?keywords=&location=Singapore&stretchUnit=MILES&stretch=10&page=1",
      ["new college graduate", "singapore"])

# JPMorgan own careers
probe("jpm", "https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber=CX_1001,facetsList=LOCATIONS%3BWORK_LOCATIONS%3BWORKPLACE_TYPES%3BTITLES%3BCATEGORIES%3BORGANIZATIONS%3BPOSTING_DATES%3BFLEX_FIELDS,limit=50,sortBy=POSTING_DATES_DESC",
      ["quantitative trading"])

# DXC own careers
probe("dxc", "https://dxc.wd1.myworkdayjobs.com/wday/cxs/dxc/DXC_Jobs/jobs", ["software engineer"]) 
probe("dxc_get", "https://dxc.com/us/en/careers", ["software engineer"])

# Bigpoint
probe("bigpoint", "https://www.bigpoint.com/careers", ["platform developer", "junior"])

# ABeam Consulting
probe("abeam", "https://www.abeam.com/sg/en/careers", ["trainee", "junior"])

# Amphenol FCI
probe("amphenol", "https://www.amphenol-cs.com/careers", ["graduate engineer"])

# Interfood
probe("interfood", "https://www.interfoodgroup.com/careers/", ["quant trader", "junior"])

# Search Personnel / ITCAN / Avensys / Blackscore / Percept / Airetec / Ilaser
for name, url in [
    ("searchpersonnel", "https://www.searchpersonnel.com.sg/"),
    ("itcan", "https://www.itcan.com.sg/"),
    ("avensys", "https://www.avensys.com/careers"),
    ("blackscore", "https://blackscore.io/careers"),
    ("percept", "https://www.percept.sg/careers"),
    ("airetec", "https://airetec.sg/"),
    ("ilaser", "https://www.ilaser.com.sg/"),
]:
    r = get(url)
    OUT[name] = {"url": url, "status": r.get("status"), "len": r.get("len"), "error": r.get("error")}

with open("/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn/p2b_probe.json", "w") as fh:
    json.dump(OUT, fh, indent=1)
for k, v in OUT.items():
    print(k, json.dumps(v)[:300])
