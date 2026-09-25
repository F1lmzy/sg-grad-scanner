#!/usr/bin/env python3
"""Shopee meta id map + full JD text for run 2026-09-22-6 candidates."""
import json
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def fetch(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9,*/*;q=0.8"}
    if headers:
        h.update(headers)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:200]


out = {}
st, body = fetch("https://ats.workatsea.com/ats/api/v1/user/meta/slice/?flags=2147851120&from_career=true",
                 headers={"Referer": "https://careers.shopee.sg/"})
meta = json.loads(body) if st == 200 else {}
out["meta_status"] = st
data = meta.get("data") or meta
maps = {}
for k, v in data.items():
    lst = v if isinstance(v, list) else (v.get("list") if isinstance(v, dict) else None)
    if isinstance(lst, list) and lst and isinstance(lst[0], dict):
        maps[k] = lst
out["map_keys"] = {k: len(v) for k, v in maps.items()}
ids = {}
for k, v in maps.items():
    for it in v:
        ids.setdefault(k, {})[str(it.get("id"))] = (it.get("name") or it.get("value")
                                                    or it.get("title") or it.get("en_name"))
out["ids"] = ids
print("meta keys:", list(maps)[:20])

for k in ("region", "city", "employment", "department", "post_type", "job_type"):
    if k in ids:
        print(k, json.dumps(ids[k])[:700])

JOBS = {"elec_spx": "J02174233", "assoc_proddev": "J02178795", "assoc_ai": "J02156744"}
for label, jid in JOBS.items():
    st, body = fetch(f"https://ats.workatsea.com/ats/api/v1/user/job/?job_id={jid}",
                     headers={"Referer": "https://careers.shopee.sg/"})
    rec = {"status": st}
    if st == 200:
        d = (json.loads(body).get("data") or {})
        txt = re.sub(r"<[^>]+>", "\n", d.get("job_description") or "")
        txt = re.sub(r"&nbsp;?", " ", txt)
        txt = re.sub(r"\n\s*\n+", "\n", txt)
        rec.update({"job_name": d.get("job_name"), "dept": d.get("department_id"),
                    "employment": d.get("employment_id"), "region": d.get("region_id"),
                    "city": d.get("city_id"), "desc": txt.strip()[:3000]})
    out["jd_" + label] = rec
    print("\n=====", label, rec.get("job_name"))
    print("dept", rec.get("dept"), "employment", rec.get("employment"),
          "region", rec.get("region"), "city", rec.get("city"))
    print(rec.get("desc", "")[:1600])

with open(RUN + "/shopee_detail.json", "w") as f:
    json.dump(out, f, indent=1)
print("\nwrote shopee_detail.json")
