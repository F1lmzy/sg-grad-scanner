#!/usr/bin/env python3
"""Run 2026-09-26-4: registered ATS API sweeps (greenhouse/lever/workable/smartrecruiters)."""
import json, sys, urllib.request, urllib.error

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"

def get(url, hdr=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(hdr or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=45) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"_err": e.read().decode(errors="ignore")[:200]}
    except Exception as e:
        return None, {"_err": f"{type(e).__name__}: {e}"}

out = {}

# Greenhouse boards
for slug in ["dvtrading", "govtech", "maybellquantum", "avepoint", "jumptrading"]:
    st, d = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    if st != 200:
        out[f"gh:{slug}"] = {"status": st, "err": d}
        continue
    rows = [{"id": j.get("id"), "t": j.get("title"), "l": (j.get("location") or {}).get("name"),
             "u": j.get("absolute_url"), "up": j.get("updated_at", "")[:10]} for j in d.get("jobs", [])]
    out[f"gh:{slug}"] = {"n": len(rows), "sg": [r for r in rows
                                                if "singapore" in (r["l"] or "").lower()]}
    print(f"## gh:{slug} n={len(rows)} sg={len(out[f'gh:{slug}']['sg'])}")
    for r in out[f"gh:{slug}"]["sg"]:
        print("   ", r["t"], "|", r["l"], "|", r["up"], "|", r["u"])

# Workable
for slug in ["qcp-group"]:
    st, d = get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true")
    if st != 200:
        out[f"wk:{slug}"] = {"status": st, "err": d}
        print(f"## wk:{slug} ERR {st}")
        continue
    jobs = d.get("jobs", [])
    sg = [{"t": j.get("title"), "sc": j.get("shortcode"), "city": j.get("city"),
           "loc": (j.get("location") or {}), "type": j.get("employment_type"),
           "u": j.get("url"), "on": j.get("published_on")} for j in jobs]
    out[f"wk:{slug}"] = {"n": len(jobs), "rows": sg}
    print(f"## wk:{slug} n={len(jobs)}")
    for r in sg:
        print("   ", r["t"], "|", r["city"], "|", r["type"], "|", r["on"])

# SmartRecruiters
for ident, extra in [("NCS3", None), ("careers.roche.com", "Roche")]:
    st, d = get(f"https://api.smartrecruiters.com/v1/companies/{ident}/postings?limit=100")
    if st != 200:
        out[f"sr:{ident}"] = {"status": st, "err": d}
        print(f"## sr:{ident} ERR {st}")
        continue
    rows = [{"t": p.get("name"), "id": p.get("id"), "city": (p.get("location") or {}).get("city"),
             "country": (p.get("location") or {}).get("country"), "released": p.get("releasedDate", "")[:10]}
            for p in d.get("content", [])]
    sg = [r for r in rows if (r["country"] or "").lower().startswith("singapore") or
          "singapore" in (r["city"] or "").lower()]
    grad = [r for r in sg if any(w in (r["t"] or "").lower() for w in
                                 ["graduate", "junior", "associate", "entry", "fresh", "#eg"])]
    out[f"sr:{ident}"] = {"total": d.get("totalFound"), "sg_n": len(sg), "sg_grad": grad}
    print(f"## sr:{ident} total={d.get('totalFound')} sg={len(sg)}")
    for r in grad:
        print("   ", r["t"], "|", r["city"], "|", r["released"], "|", r["id"])

json.dump(out, open(sys.argv[1], "w"), indent=1)
