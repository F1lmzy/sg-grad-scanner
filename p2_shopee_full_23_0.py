#!/usr/bin/env python3
"""Full Shopee JD for J02156744 / J02044472 + meta maps (employment, dept)."""
import json
import re
import sys
import urllib.request

RUN = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"


def get(url, ref="https://careers.shopee.sg/"):
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json",
                                            "Referer": ref})
    return json.loads(urllib.request.urlopen(r, timeout=45).read().decode())


meta = get("https://ats.workatsea.com/ats/api/v1/user/meta/slice/?flags=2147851120&from_career=true")
data = meta.get("data") or meta
for key in ("employment_level_list", "dept_list", "job_types"):
    lst = data.get(key) or []
    print(f"== {key}")
    for it in lst[:40]:
        print("   ", json.dumps(it)[:160])

for jid in ("J02156744", "J02044472"):
    d = get(f"https://ats.workatsea.com/ats/api/v1/user/job/?job_id={jid}").get("data") or {}
    txt = re.sub(r"<[^>]+>", "\n", d.get("job_description") or "")
    txt = re.sub(r"&nbsp;?", " ", txt)
    txt = re.sub(r"&amp;", "&", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    print(f"\n===== {jid} {d.get('job_name')} | emp={d.get('employment_id')} dept={d.get('department_id')} "
          f"city={d.get('city_id')}")
    print(txt.strip()[:4000])
