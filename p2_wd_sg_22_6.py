#!/usr/bin/env python3
"""KLA / DBS Workday CXS enumeration with local Singapore filtering (run 22-6)."""
import json
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def post(host, tenant, site, payload):
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"User-Agent": UA, "Content-Type": "application/json",
                                          "Accept": "application/json",
                                          "Referer": f"https://{host}/en-US/{site}"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:200]


out = {}


def walk(label, host, tenant, site, search="Singapore", maxpages=40):
    rec = {"host": host, "site": site, "status": None, "total": None,
           "sg": [], "error": None}
    offset = 0
    while offset < maxpages * 20:
        st, body = post(host, tenant, site,
                        {"appliedFacets": {}, "limit": 20, "offset": offset,
                         "searchText": search})
        rec["status"] = st
        if st != 200:
            rec["error"] = f"HTTP {st} at offset {offset}: {body[:200]}"
            break
        try:
            d = json.loads(body)
        except Exception as e:  # noqa
            rec["error"] = f"parse: {e}"[:200]
            break
        rec["total"] = d.get("total")
        jp = d.get("jobPostings", [])
        if not jp:
            break
        for j in jp:
            loc = j.get("locationsText") or ""
            if "singapore" in loc.lower():
                rec["sg"].append({"title": j.get("title"), "loc": loc,
                                  "path": j.get("externalPath"),
                                  "posted": j.get("postedOn")})
        offset += 20
        if offset >= (rec["total"] or 0):
            break
    out[label] = rec
    print(f"[{label}] status={rec['status']} total={rec['total']} sg={len(rec['sg'])} "
          f"err={rec['error']}")


walk("kla_sg", "kla.wd1.myworkdayjobs.com", "kla", "Search")
walk("dbs_sg", "dbs.wd3.myworkdayjobs.com", "dbs", "DBS_Careers")

for k in ("kla_sg", "dbs_sg"):
    print("\n##", k)
    for j in out[k]["sg"]:
        print("  ", j["title"][:80], "|", j["loc"], "|", j["posted"])

json.dump(out, open(RUN + "/workday_sg.json", "w"), indent=1)
print("wrote workday_sg.json")
