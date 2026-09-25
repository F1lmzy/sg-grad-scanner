#!/usr/bin/env python3
"""Enumerate now-reachable boards: GovTech greenhouse, MBS workday, NCS3 smartrecruiters."""
import json
import urllib.request
import urllib.error

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0"}
OUT = {}


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"__error__": f"{type(e).__name__}: {e}"}


def post(url, payload, timeout=30):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={**UA, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"__error__": f"{type(e).__name__}: {e}"}


# --- GovTech greenhouse
g = get("https://boards-api.greenhouse.io/v1/boards/govtech/jobs")
if isinstance(g, dict) and "jobs" in g:
    OUT["govtech"] = [{"id": j.get("id"), "title": j.get("title"),
                       "loc": (j.get("location") or {}).get("name"),
                       "updated": j.get("updated_at")} for j in g["jobs"]]
else:
    OUT["govtech"] = g

# --- MBS workday full enumeration
mbs = post("https://marinabaysands.wd102.myworkdayjobs.com/wday/cxs/marinabaysands/External/jobs",
           {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Singapore"})
rows = []
if isinstance(mbs, dict) and "jobPostings" in mbs:
    total = mbs.get("total", 0)
    rows.extend(mbs["jobPostings"])
    off = 20
    while off < min(total, 200):
        page = post("https://marinabaysands.wd102.myworkdayjobs.com/wday/cxs/marinabaysands/External/jobs",
                    {"appliedFacets": {}, "limit": 20, "offset": off, "searchText": "Singapore"})
        if not isinstance(page, dict) or not page.get("jobPostings"):
            break
        rows.extend(page["jobPostings"])
        off += 20
    OUT["mbs_total"] = total
    OUT["mbs_rows"] = [{"title": r.get("title"), "loc": r.get("locationsText"),
                        "path": r.get("externalPath"), "posted": r.get("postedOn"),
                        "id": (r.get("bulletFields") or [None])[0]} for r in rows]
else:
    OUT["mbs"] = mbs

# --- NCS3 recent postings (all, then flag newest)
allp = []
off = 0
while off < 600:
    p = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}")
    if not isinstance(p, dict) or not p.get("content"):
        break
    allp.extend(p["content"])
    off += 100
OUT["ncs_total"] = len(allp)
recent = [p for p in allp if (p.get("releasedDate") or "") >= "2026-09-24"]
OUT["ncs_recent"] = [{"id": p.get("id"), "name": p.get("name"), "ref": p.get("refNumber"),
                      "released": p.get("releasedDate"),
                      "city": (p.get("location") or {}).get("city"),
                      "type": (p.get("typeOfEmployment") or {}).get("label")} for p in recent]

with open("/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn/boards.json", "w") as fh:
    json.dump(OUT, fh, indent=1)
print("ok", {k: (len(v) if isinstance(v, list) else v) for k, v in OUT.items() if k != "mbs_rows"})
