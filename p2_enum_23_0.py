#!/usr/bin/env python3
"""sg-grad-scanner run 2026-09-23-0 (SGT) Phase-2 enumeration over own-ATS APIs.

Phase 2A leads with enumerable boards + Phase 2C due recurring portals.
Usage: python3 p2_enum_23_0.py <RUN_DIR>
Writes <RUN_DIR>/phase2_api.json ; prints one line per source.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

GRAD = re.compile(r"graduate|fresh grad|entry[- ]level|junior|associate|no experience|"
                  r"new college|apprentice|trainee|early career", re.I)

out = {"sources": {}}


def fetch(url, headers=None, data=None, timeout=45, method=None):
    h = {"User-Agent": UA,
         "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:250]


def record(label, rec):
    out["sources"][label] = rec
    n = len(rec.get("jobs") or rec.get("rows") or [])
    print(f"[{label}] status={rec.get('status')} total={rec.get('total')} "
          f"rows={n} err={rec.get('error')}")


# ---------------- Workday CXS ----------------
def workday(label, host, tenant, site, walk_all=True, cap=600):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "site": site, "status": None, "total": None,
           "jobs": [], "error": None}

    def post(payload):
        return fetch(base + "/jobs", headers=hdr, data=json.dumps(payload).encode())

    st, body = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    rec["status"] = st
    if st != 200:
        rec["error"] = f"HTTP {st}: {body[:200]}"
        record(label, rec)
        return rec
    try:
        d0 = json.loads(body)
    except Exception as e:  # noqa
        rec["error"] = f"parse: {e}"[:200]
        record(label, rec)
        return rec

    loc_ids, ctry_ids = [], []

    def walk(facets):
        for f in facets:
            fp = f.get("facetParameter")
            for v in f.get("values", []):
                desc = v.get("descriptor", "") or ""
                if fp in ("Location_Country", "locationCountry") and "Singapore" in desc:
                    ctry_ids.append(v["id"])
                if fp in ("locations", "primaryLocation") and desc.startswith("Singapore"):
                    loc_ids.append(v["id"])
                if isinstance(v, dict) and v.get("values"):
                    walk([v])

    walk(d0.get("facets", []))
    if not loc_ids and not ctry_ids:
        rec["error"] = f"no SG facet; board total={d0.get('total')}"
        record(label, rec)
        return rec
    key = "locations" if loc_ids else "Location_Country"
    vals = loc_ids or ctry_ids
    offset = 0
    while offset < cap:
        st, body = post({"appliedFacets": {key: vals}, "limit": 20,
                         "offset": offset, "searchText": ""})
        if st != 200:
            rec["error"] = f"HTTP {st} at offset {offset}"
            break
        dj = json.loads(body)
        rec["total"] = dj.get("total")
        posts = dj.get("jobPostings", [])
        if not posts:
            break
        for j in posts:
            rec["jobs"].append({"title": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
        offset += 20
        if not walk_all:
            break
        if rec["total"] and len(rec["jobs"]) >= rec["total"]:
            break
    record(label, rec)
    return rec


# ---------------- SmartRecruiters ----------------
def smartrecruiters(label, slug, maxpages=6):
    rec = {"slug": slug, "status": None, "total": None, "jobs": [], "error": None}
    offset = 0
    while offset < maxpages * 100:
        st, body = fetch(f"https://api.smartrecruiters.com/v1/companies/{slug}"
                         f"/postings?limit=100&offset={offset}")
        rec["status"] = st
        if st != 200:
            rec["error"] = f"HTTP {st}: {body[:200]}"
            break
        try:
            d = json.loads(body)
        except Exception as e:  # noqa
            rec["error"] = f"parse: {e}"[:200]
            break
        rec["total"] = d.get("totalFound")
        content = d.get("content", [])
        if not content:
            break
        for p in content:
            loc = p.get("location") or {}
            ctry = (loc.get("country") or "").lower()
            city = (loc.get("city") or "").lower()
            if "singapore" in ctry or "singapore" in city:
                rec["jobs"].append({"title": p.get("name"), "id": p.get("id"),
                                    "released": p.get("releasedDate"),
                                    "exp": (p.get("experienceLevel") or {}).get("label"),
                                    "type": (p.get("typeOfEmployment") or {}).get("label")})
        offset += 100
    record(label, rec)
    return rec


# ---------------- Greenhouse ----------------
def greenhouse(label, slug):
    st, body = fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    rec = {"slug": slug, "status": st, "total": None, "jobs": [], "error": None}
    if st != 200:
        rec["error"] = f"HTTP {st}: {body[:150]}"
        record(label, rec)
        return rec
    try:
        d = json.loads(body)
    except Exception as e:  # noqa
        rec["error"] = f"parse: {e}"[:150]
        record(label, rec)
        return rec
    for j in d.get("jobs", []):
        loc = ((j.get("location") or {}).get("name") or "")
        if "singapore" in loc.lower():
            rec["jobs"].append({"title": j.get("title"), "id": j.get("id"),
                                "loc": loc, "updated": j.get("updated_at")})
    rec["total"] = len(d.get("jobs", []))
    record(label, rec)
    return rec


# ---------------- Phenom /widgets ----------------
def phenom(label, host, lang, keywords="", sel=None):
    payload = {
        "lang": lang, "deviceType": "desktop", "country": "global",
        "pageName": "search-results", "ddoKey": "refineSearch", "sortBy": "",
        "subsearch": "", "from": 0, "jobs": True, "counts": True,
        "all_fields": ["category", "country", "state", "city", "type"],
        "size": 100, "clicks": 0, "isSliderEnable": False, "pageId": "page20",
        "siteType": "external", "keywords": keywords, "global": False,
        "selected_fields": sel if sel is not None else {"country": ["Singapore"]},
        "sort": [{"order": "desc", "field": "dateCreated"}],
        "locationData": {},
    }
    st, body = fetch(f"https://{host}/widgets",
                     headers={"Content-Type": "application/json",
                              "Referer": f"https://{host}/"},
                     data=json.dumps(payload).encode())
    rec = {"host": host, "keywords": keywords, "status": st, "total": None,
           "jobs": [], "error": None}
    if st == 200:
        try:
            d = json.loads(body)
            data = d.get("refineSearch") or d.get("data") or {}
            rec["total"] = data.get("totalHits") if isinstance(data, dict) else None
            jl = data.get("jobs")
            if jl is None:
                jl = (data.get("data") or {}).get("jobs", [])
            for j in (jl or []):
                rec["jobs"].append({
                    "title": j.get("title"), "city": j.get("city"),
                    "country": j.get("country"),
                    "id": j.get("jobId") or j.get("reqId") or j.get("jobSeqNo"),
                    "posted": j.get("postedDate"), "type": j.get("type"),
                    "cat": j.get("category"),
                })
        except Exception as e:  # noqa
            rec["error"] = f"parse: {e}"[:200]
    else:
        rec["error"] = f"HTTP {st}: {body[:200]}"
    record(label, rec)
    return rec


# ---------------- SuccessFactors HTML ----------------
def sf(label, url):
    st, body = fetch(url)
    rec = {"url": url, "status": st, "total": None, "jobs": [], "error": None}
    if st != 200:
        rec["error"] = f"HTTP {st}: {body[:200]}"
        record(label, rec)
        return rec
    titles = re.findall(r'class="jobTitle-link"[^>]*>(.*?)</a>', body, re.S)
    seen = set()
    for t in titles:
        t2 = re.sub(r"<[^>]+>", " ", t)
        t2 = re.sub(r"&amp;", "&", t2)
        t2 = re.sub(r"\s+", " ", t2).strip()
        if len(t2) < 4 or t2 in seen:
            continue
        seen.add(t2)
        rec["jobs"].append({"title": t2[:160]})
    rec["total"] = len(rec["jobs"])
    if not rec["jobs"]:
        rec["error"] = (f"no parsable rows in static HTML (JS board) - bodylen={len(body)}")
    record(label, rec)
    return rec


# ---------------- Eightfold pcsx ----------------
def pcsx(label, host, domain, location="Singapore", maxstart=300):
    rec = {"host": host, "status": None, "total": None, "jobs": [], "error": None}
    for start in range(0, maxstart, 10):
        st, body = fetch(f"https://{host}/api/pcsx/search?domain={domain}"
                         f"&query=&location={location}&start={start}"
                         f"&sort_by=relevance&hl=en")
        rec["status"] = st
        if st != 200:
            rec["error"] = f"HTTP {st} start={start}: {body[:150]}"
            break
        try:
            j = json.loads(body)
        except Exception as e:  # noqa
            rec["error"] = f"parse start={start}: {e}"[:150]
            break
        data = j.get("data") or {}
        positions = data.get("positions") or []
        rec["total"] = data.get("count")
        for p in positions:
            rec["jobs"].append({"id": p.get("id"), "title": p.get("name"),
                                "loc": p.get("location"), "posted": p.get("postedTs"),
                                "dept": p.get("department"),
                                "workType": p.get("workLocationType")})
        if not positions or (rec["total"] and len(rec["jobs"]) >= rec["total"]):
            break
    record(label, rec)
    return rec


# ---------------- Shopee workatsea ----------------
def shopee():
    base = "https://ats.workatsea.com/ats/api/v1/user"
    rec = {"status": None, "total": None, "jobs": [], "error": None}
    offset = 0
    while offset < 2700:
        st, body = fetch(f"{base}/job/list/?limit=100&offset={offset}",
                         headers={"Referer": "https://careers.shopee.sg/"})
        rec["status"] = st
        if st != 200:
            rec["error"] = f"HTTP {st} offset={offset}: {body[:200]}"
            break
        try:
            j = json.loads(body)
        except Exception as e:  # noqa
            rec["error"] = f"parse: {e}"[:200]
            break
        d = j.get("data") or j
        lst = d.get("job_list") or []
        rec["total"] = d.get("total_count")
        if not lst:
            break
        for r in lst:
            rec["jobs"].append({"title": r.get("job_name"),
                                "id": r.get("job_id") or r.get("id"),
                                "city": r.get("city_id"),
                                "dept": r.get("department_id"),
                                "type": r.get("post_type")})
        offset += 100
        if rec["total"] and len(rec["jobs"]) >= rec["total"]:
            break
    record("shopee", rec)
    return rec


# ---------------- static pages ----------------
def static(label, url, must=None):
    st, body = fetch(url)
    rec = {"url": url, "status": st, "total": None, "jobs": [], "error": None}
    if st != 200:
        rec["error"] = f"HTTP {st}: {body[:200]}"
        record(label, rec)
        return rec
    hits = []
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', body, re.S | re.I):
        href, raw = m.group(1), m.group(2)
        t = re.sub(r"<[^>]+>", " ", raw)
        t = re.sub(r"&amp;", "&", t)
        t = re.sub(r"\s+", " ", t).strip()
        if len(t) < 3 or len(t) > 160:
            continue
        if must and not must.search(t):
            continue
        hits.append({"title": t, "path": href})
    rec["jobs"] = hits[:100]
    rec["total"] = len(hits)
    rec["bodylen"] = len(body)
    if not hits:
        rec["error"] = f"no matching links (bodylen={len(body)})"
    record(label, rec)
    return rec


# ================= run =================
print("--- Phase 2A leads (enumerable own boards) ---")
greenhouse("govtech_gh", "govtech")
workday("mbs_workday", "marinabaysands.wd102.myworkdayjobs.com", "marinabaysands", "External")
workday("alcon_workday", "alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon")
workday("dxc_workday", "dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs")
workday("kla_workday", "kla.wd1.myworkdayjobs.com", "kla", "Search")
smartrecruiters("ncs_sr", "NCS3")
phenom("roche_phenom", "careers.roche.com", "en_global")
phenom("hcltech_phenom", "careers.hcltech.com", "en_global")
phenom("exyte_phenom", "careers.exyte.net", "en_global")
phenom("rtx_phenom", "careers.rtx.com", "en_global")
phenom("tuvsud_phenom", "jobs.tuvsud.com", "en_US")
sf("singtel_sf", "https://groupcareers.singtel.com/search/?q=&locationsearch=Singapore&num=100")
sf("synapxe_sf", "https://careers-public-healthtech-jobs.synapxe.sg/search/"
                "?q=&locationsearch=Singapore&num=100")
sf("arup_sf", "https://jobs.arup.com/search/?q=graduate&locationsearch=Singapore&num=100")
static("blocktech_static", "https://www.block-tech.io/careers")
static("augmentus_static", "https://www.augmentus.tech/careers/")
static("avetics_static", "https://www.avetics.com/careers")
static("h2games_static", "https://www.h2games.com/jobs")
shopee()
pcsx("gf_pcsx", "careers.gf.com", "globalfoundries.com")

print("--- Phase 2C recurring portals due ---")
static("ailytics_static", "https://www.ailytics.ai/careers")
static("espressif_static", "https://www.espressif.com/en/join-us/job-search")
sf("gic_sf", "https://careers.gic.com.sg/search/?q=&locationsearch=Singapore&num=100")
workday("keppel_workday", "keppel.wd3.myworkdayjobs.com", "keppel", "KeppelCareers")
workday("rakuten_workday", "rakuten.wd1.myworkdayjobs.com", "rakuten", "RakutenVikiSingapore")
for host, tenant, site in [("careers.kpmg.com.sg", "kpmg", "KPMG"),
                           ("careers.kpmg.com.sg", "kpmg", "Careers"),
                           ("kpmg.wd3.myworkdayjobs.com", "kpmg", "KPMG_Careers"),
                           ("kpmg.wd3.myworkdayjobs.com", "kpmg", "External")]:
    r = workday(f"kpmg_probe_{host}_{site}", host, tenant, site, walk_all=False)
    if r.get("jobs"):
        break
static("vsmc_static", "https://vsmc.applyourjobs.com/")

with open(os.path.join(RUN, "phase2_api.json"), "w") as f:
    json.dump(out, f, indent=1)
print("wrote phase2_api.json")
