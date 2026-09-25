#!/usr/bin/env python3
"""Phase-2A run 2026-09-22 ~16:00 SGT: SF-style boards + SmartRecruiters + Workday.
argv[1] = RUN_DIR. Writes phase2a_api.json"""
import html as H
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def fetch(url, headers=None, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


def clean(t):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


SF_BOARDS = {
    "singtel": ("groupcareers.singtel.com", "https://groupcareers.singtel.com/search/?q=&locationsearch=Singapore"),
    "synapxe": ("careers-public-healthtech-jobs.synapxe.sg",
                "https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore"),
    "ey": ("careers.ey.com", "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore"),
    "arup": ("jobs.arup.com", "https://jobs.arup.com/search/?q=&locationsearch=Singapore"),
    "astar": ("careers.a-star.edu.sg", "https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore"),
}

out = {}


def parse_sf(text, host):
    rows = []
    for m in re.finditer(r'<tr class="data-row">(.*?)</tr>', text, re.S):
        blk = m.group(1)
        a = re.search(r'<a[^>]+href="(/job/[^"]+)"[^>]*class="jobTitle-link"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            a = re.search(r'<a[^>]+class="jobTitle-link"[^>]+href="(/job/[^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            continue
        url, title = a.group(1), clean(a.group(2))
        loc = re.search(r'<span class="jobLocation">(.*?)</span>', blk, re.S)
        date = re.search(r'<span class="jobDate">(.*?)</span>', blk, re.S)
        jid = re.search(r'/(\d+)/?$', url)
        rows.append({"title": title, "id": jid.group(1) if jid else None,
                     "url": "https://" + host + url,
                     "loc": clean(loc.group(1)) if loc else "",
                     "date": clean(date.group(1)) if date else ""})
    return rows


for label, (host, base) in SF_BOARDS.items():
    all_rows, seen = [], set()
    err = None
    for start in range(0, 700, 25):
        url = base + (f"&startrow={start}" if start else "")
        st, body = fetch(url)
        if st != 200:
            err = f"HTTP {st} startrow={start}: {body[:150]}"
            break
        rows = parse_sf(body, host)
        if not rows:
            break
        new = [r for r in rows if r["id"] not in seen]
        for r in new:
            seen.add(r["id"])
        all_rows.extend(new)
        if len(rows) < 25:
            break
    out[label] = {"rows": all_rows, "error": err, "count": len(all_rows)}
    print(f"== {label}: {len(all_rows)} rows {err or ''}")

# SmartRecruiters NCS
st, body = fetch("https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100")
ncs = {"status": st, "total": None, "sg": [], "error": None}
if st == 200:
    d = json.loads(body)
    ncs["total"] = d.get("totalFound")
    for p in d.get("content", []):
        loc = p.get("location") or {}
        ctry = (loc.get("country") or "").lower()
        city = (loc.get("city") or "").lower()
        if "singapore" in ctry or "singapore" in city:
            ncs["sg"].append({"title": p.get("name"), "id": p.get("id"),
                              "released": p.get("releasedDate")})
else:
    ncs["error"] = f"HTTP {st}: {body[:200]}"
out["ncs_sr"] = ncs
print("== ncs:", st, ncs["total"], "sg=", len(ncs["sg"]), ncs["error"] or "")


def workday(host, tenant, site, label, search=""):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rec = {"host": host, "site": site, "error": None, "total_sg": None, "jobs": []}

    def post(payload):
        return fetch(base + "/jobs", headers=hdr, data=json.dumps(payload).encode())

    st, body = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    if st != 200:
        rec["error"] = f"HTTP {st}: {body[:200]}"
        out[label] = rec
        print("==", label, "ERR", st, body[:120])
        return
    d0 = json.loads(body)
    loc_ids, ctry_ids = [], []

    def walk(facets):
        for f in facets:
            fp = f.get("facetParameter")
            for v in f.get("values", []):
                desc = v.get("descriptor", "")
                if fp == "Location_Country" and "Singapore" in desc:
                    ctry_ids.append(v["id"])
                if fp == "primaryLocation" and desc.startswith("Singapore"):
                    loc_ids.append(v["id"])
                if isinstance(v, dict) and "values" in v:
                    walk([v])

    walk(d0.get("facets", []))
    d = None
    if loc_ids:
        d = post({"appliedFacets": {"locations": loc_ids}, "limit": 100, "offset": 0, "searchText": search})
    if (d is None or d[0] != 200) and ctry_ids:
        d = post({"appliedFacets": {"Location_Country": ctry_ids}, "limit": 100, "offset": 0, "searchText": search})
    if d is None:
        rec["error"] = f"no SG facet; total={d0.get('total')}"
    elif d[0] != 200:
        rec["error"] = f"HTTP {d[0]}: {d[1][:200]}"
    else:
        dj = json.loads(d[1])
        rec["total_sg"] = dj.get("total")
        for j in dj.get("jobPostings", []):
            rec["jobs"].append({"title": j.get("title"), "loc": j.get("locationsText"),
                                "path": j.get("externalPath"), "posted": j.get("postedOn")})
    out[label] = rec
    print("==", label, rec.get("total_sg"), rec["error"] or "", "jobs=", len(rec["jobs"]))


workday("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc_workday")
workday("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon", "alcon_workday")
workday("kla.wd1.myworkdayjobs.com", "kla", "KLA", "kla_workday")

json.dump(out, open(os.path.join(RUN, "phase2a_api.json"), "w"), indent=1)
print("wrote phase2a_api.json")
