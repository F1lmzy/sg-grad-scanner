#!/usr/bin/env python3
"""Shopee workatsea ATS: meta slice + full job list paging, filter Singapore graduate."""
import json
import os
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
BASE = "https://ats.workatsea.com/ats/api/v1/user"


def req(url, timeout=45, referer="https://careers.shopee.sg/"):
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json",
                                             "Referer": referer,
                                             "Accept-Language": "en-SG,en;q=0.9"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


st, body = req(f"{BASE}/meta/slice/?flags=2147851120&from_career=true")
meta = json.loads(body) if st == 200 else {}
data = meta.get("data") or meta
print("meta keys", list(data)[:30])

# build maps
def as_list(x):
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        for k in ("list", "items", "data", "slices"):
            if isinstance(x.get(k), list):
                return x[k]
    return []


maps = {}
for k, v in data.items():
    lst = as_list(v)
    if lst and isinstance(lst[0], dict):
        maps[k] = lst
print("map tables:", {k: len(v) for k, v in maps.items()})
json.dump(meta, open(os.path.join(RUN, "shopee_meta.json"), "w"), indent=1)

# find singapore id
sg_ids = []
for k, v in maps.items():
    for it in v:
        s = json.dumps(it)
        if "singapore" in s.lower():
            sg_ids.append((k, it.get("id"), it.get("name") or it.get("value") or it.get("title")))
print("singapore-ish meta:", sg_ids[:20])

rows = []
offset = 0
err = None
while offset < 2700:
    st, body = req(f"{BASE}/job/list/?limit=100&offset={offset}")
    if st != 200:
        err = f"HTTP {st} offset={offset}: {body[:200]}"
        break
    j = json.loads(body)
    d = j.get("data") or j
    lst = d.get("job_list") or []
    total = d.get("total_count")
    rows.extend(lst)
    if not lst or len(rows) >= (total or 0):
        break
    offset += 100
out = {"total": total if rows else None, "rows": rows, "error": err, "count": len(rows)}
json.dump(out, open(os.path.join(RUN, "shopee_jobs.json"), "w"), indent=1)
print("shopee job rows", len(rows), "total", out["total"], err or "")

GRAD = ("graduate", "2026", "2027")
for r in rows:
    name = r.get("job_name") or ""
    if any(g in name for g in GRAD):
        print("  GRAD", r.get("job_id") or r.get("id"), "|", name, "| post_type", r.get("post_type"),
              "| city", r.get("city_id"), "| dept", r.get("department_id"))
