#!/usr/bin/env python3
"""Phase 2 API sweep: JSON-API boards -> print compact SG/graduate rows."""
import json, re, sys, urllib.request, urllib.error, ssl

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

def get(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9"}
    if headers: h.update(headers)
    req = urllib.request.Request(url, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"

def post(url, payload, headers=None, timeout=45):
    h = {"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"}
    if headers: h.update(headers)
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=h, method="POST")
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"

out = {}

# ---- greenhouse: maybell quantum + govtech ----
for slug in ["maybellquantum", "govtech"]:
    s, b = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    recs = []
    if s == 200 and b.strip().startswith("{"):
        d = json.loads(b)
        for j in d.get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            recs.append({"id": j.get("id"), "title": j.get("title"), "loc": loc,
                         "updated": j.get("updated_at"), "url": j.get("absolute_url"),
                         "depts": [x.get("name") for x in j.get("departments", [])],
                         "body": re.sub(r"<[^>]+>", " ", (j.get("content") or ""))[:2500]})
    out[f"greenhouse:{slug}"] = {"http": s, "n": len(recs), "jobs": recs,
                                 "raw_head": None if recs else b[:200]}

# ---- smartrecruiters NCS3 + abbvie ----
for co in ["NCS3", "AbbVie"]:
    s, b = get(f"https://api.smartrecruiters.com/v1/companies/{co}/postings?limit=100")
    tot, jobs = None, []
    if s == 200 and b.strip().startswith("{"):
        d = json.loads(b)
        tot = d.get("totalFound")
        off = 0
        allp = d.get("content", [])
        while len(allp) < min(tot or 0, 1200):
            off += 100
            s2, b2 = get(f"https://api.smartrecruiters.com/v1/companies/{co}/postings?limit=100&offset={off}")
            if s2 != 200: break
            c = json.loads(b2).get("content", [])
            if not c: break
            allp += c
        for j in allp:
            loc = j.get("location", {})
            jobs.append({"id": j.get("id"), "name": j.get("name"),
                         "city": loc.get("city"), "country": loc.get("country"),
                         "released": j.get("releasedDate"), "type": (j.get("typeOfEmployment") or {}).get("label"),
                         "exp": (j.get("experienceLevel") or {}).get("label"),
                         "dept": (j.get("department") or {}).get("label"),
                         "url": f"https://jobs.smartrecruiters.com/{co}/{j.get('id')}"})
    out[f"smartrecruiters:{co}"] = {"http": s, "totalFound": tot, "n": len(jobs), "jobs": jobs,
                                    "raw_head": None if jobs else b[:200]}

# ---- globalfoundries eightfold ----
s, b = get("https://careers.gf.com/api/pcsx/search?domain=globalfoundries.com&query=&start=0&location=Singapore&sort_by=relevance")
gf = {"http": s}
if s == 200 and b.strip().startswith("{"):
    d = json.loads(b)
    gf["count"] = d.get("data", {}).get("count")
    locs = []
    for l in d.get("data", {}).get("positions", []):
        pass
    def _loc(p):
        ls = p.get("locations") or []
        return [x.get("name") if isinstance(x, dict) else str(x) for x in ls]
    gf["positions"] = [{"id": p.get("id"), "name": p.get("name"), "loc": _loc(p),
                        "posted": p.get("postedTs"), "url": p.get("positionUrl")}
                       for p in d.get("data", {}).get("positions", [])]
else:
    gf["raw_head"] = b[:200]
out["globalfoundries"] = gf

# ---- shopee workatsea ----
s, b = post("https://ats.workatsea.com/ats/api/v1/user/job/list/", {"page": 1, "limit": 50, "city": "Singapore", "keyword": "graduate"})
sh = {"http": s}
if s == 200 and b.strip().startswith("{"):
    d = json.loads(b)
    sh["total"] = d.get("data", {}).get("total") or d.get("total")
    jobs = d.get("data", {}).get("jobs") or d.get("data", {}).get("list") or []
    sh["rows"] = [{"id": j.get("job_id") or j.get("id"), "name": j.get("job_name") or j.get("name"),
                   "dept": j.get("department_name"), "level": j.get("level_name") or j.get("job_level"),
                   "city": j.get("city_name")} for j in jobs][:60]
else:
    sh["raw_head"] = b[:300]
out["shopee_workatsea"] = sh

# ---- plain career pages (text) ----
pages = {
    "meinhardt": "https://www.meinhardt.com.sg/graduates/",
    "circles": "https://www.circles.life/sg/job-board/",
    "bit_official": "https://www.bit.com/sg/careers-students",
    "avetics": "https://www.avetics.com/careers",
    "h2games": "https://www.h2games.com/jobs",
    "talentsis": "https://www.talentsis.com/",
    "aiper": "https://www.aiper.com/pages/careers",
    "augmentus_index": "https://www.augmentus.tech/careers/",
    "augmentus_grad": "https://www.augmentus.tech/careers/graduate-engineer/",
    "bwoffshore": "https://bwoffshore.csod.com/ux/ats/careersite/1/home?c=bwoffshore",
}
for k, u in pages.items():
    s, b = get(u)
    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", b, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    links = re.findall(r'href="([^"]*(?:job|career|position|vacanc)[^"]*)"', b, flags=re.I)
    out[k] = {"http": s, "len": len(b), "text": txt[:2200], "links": sorted(set(links))[:40]}

json.dump(out, open(sys.argv[1], "w"), indent=1)
print("WROTE", sys.argv[1])
for k, v in out.items():
    n = v.get("n") or v.get("count") or v.get("total") or (v.get("http"))
    print(f"{k}: http={v.get('http')} n={n}")
