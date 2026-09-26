#!/usr/bin/env python3
"""Run 2026-09-26-4: NCS SmartRecruiters full enum + Shopee workatsea graduate rows."""
import json, re, sys, time, urllib.request, urllib.error

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0", "Accept": "application/json",
      "Origin": "https://careers.shopee.sg", "Referer": "https://careers.shopee.sg/"}
RUN = sys.argv[1]
out = {}

# --- NCS SmartRecruiters full enumeration ---
rows, off = [], 0
while off < 500:
    u = f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}"
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=45) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        out["ncs_err"] = f"{type(e).__name__}: {e}"
        break
    content = d.get("content", [])
    if not content:
        break
    for p in content:
        loc = p.get("location") or {}
        rows.append({"t": (p.get("name") or "").strip(), "id": p.get("id"),
                     "city": loc.get("city"), "country": loc.get("country"),
                     "released": (p.get("releasedDate") or "")[:10]})
    off += 100
    if off >= d.get("totalFound", 0):
        break
sg = [r for r in rows if (r["country"] or "").lower().startswith("sg") or
      "singapore" in (r["city"] or "").lower()]
kw = re.compile(r"engineer|developer|analyst|scientist|graduate|junior|associate|programme|trainee", re.I)
ncs_hits = [r for r in sg if kw.search(r["t"])]
out["ncs"] = {"total": len(rows), "sg_n": len(sg), "hits_n": len(ncs_hits), "hits": ncs_hits}
print(f"NCS total={len(rows)} sg={len(sg)} hits={len(ncs_hits)}")
for r in ncs_hits:
    print("   ", r["released"], "|", r["t"], "|", r["id"])

# --- Shopee workatsea ---
total, offset, hits, sg_count = None, 0, [], 0
while True:
    u = f"https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=100&offset={offset}"
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45) as r:
            d = json.loads(r.read().decode()).get("data", {})
    except Exception as e:
        out["shopee_err"] = f"{type(e).__name__}: {e}"
        break
    if total is None:
        total = d.get("total_count")
    jobs = d.get("job_list", [])
    if not jobs:
        break
    for j in jobs:
        nm = j.get("job_name") or ""
        is_sg = j.get("city_id") == 6 or (j.get("city_name") or "").lower().startswith("singapore")
        if is_sg:
            sg_count += 1
        if is_sg and (kw.search(nm) or "2027" in nm or "campus" in nm.lower()):
            hits.append({"n": nm, "id": j.get("job_id"), "cityn": j.get("city_name"),
                         "post": j.get("post_type"), "emp": j.get("employment_id")})
    offset += len(jobs)
    if offset >= (total or 0) or len(jobs) < 100:
        break
    time.sleep(0.2)
out["shopee"] = {"total": total, "sg_n": sg_count, "hits_n": len(hits), "hits": hits}
print(f"\nSHOPEE total={total} sg={sg_count} hits={len(hits)}")
for h in hits:
    print("   ", h["n"], "|", h["cityn"], "|", h["post"], "|", h["id"])

json.dump(out, open(f"{RUN}/ncs_shopee.json", "w"), indent=1)
