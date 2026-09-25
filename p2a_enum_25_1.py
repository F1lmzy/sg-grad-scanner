#!/usr/bin/env python3
"""Enumerate SG rows for the enumerable Phase-2A leads, dump to RUN_DIR/p2a-enum.json."""
import json
import os
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
out = {}


def req(url, headers=None, data=None, timeout=35):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:500]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


# NCS full board
rows = []
off = 0
while off < 600:
    code, body = req(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}")
    if code != 200:
        out["ncs_error"] = f"HTTP {code} at offset {off}"
        break
    d = json.loads(body)
    content = d.get("content", [])
    for p in content:
        loc = p.get("location") or {}
        blob = f"{loc.get('country','')} {loc.get('city','')}".lower()
        if "singapore" in blob:
            rows.append({"id": p.get("id"), "title": p.get("name"),
                         "released": p.get("releasedDate"), "type": p.get("typeOfEmployment"),
                         "dept": ((p.get("department") or {}).get("label"))})
    off += 100
    if off >= d.get("totalFound", 0):
        break
out["ncs"] = rows

# GovTech
code, body = req("https://boards-api.greenhouse.io/v1/boards/govtech/jobs")
if code == 200:
    out["govtech"] = [{"title": j["title"], "id": j["id"], "updated": j.get("updated_at"),
                       "loc": (j.get("location") or {}).get("name")}
                      for j in json.loads(body).get("jobs", [])]
else:
    out["govtech_error"] = f"HTTP {code}"

# Maybell
code, body = req("https://boards-api.greenhouse.io/v1/boards/maybellquantum/jobs")
if code == 200:
    out["maybell"] = [{"title": j["title"], "id": j["id"], "updated": j.get("updated_at"),
                       "loc": (j.get("location") or {}).get("name")}
                      for j in json.loads(body).get("jobs", [])]
else:
    out["maybell_error"] = f"HTTP {code}"

# PwC campus (Workday)
base = "https://pwc.wd3.myworkdayjobs.com/wday/cxs/pwc/Global_Campus_Careers"
hdr = {"Content-Type": "application/json", "Accept": "application/json",
       "Referer": "https://pwc.wd3.myworkdayjobs.com/en-US/Global_Campus_Careers"}
pw = []
for off in range(0, 200, 20):
    code, body = req(base + "/jobs", headers=hdr,
                     data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": off,
                                      "searchText": ""}).encode())
    if code != 200:
        out["pwc_error"] = f"HTTP {code}: {body[:150]}"
        break
    d = json.loads(body)
    for j in d.get("jobPostings", []):
        if "singapore" in str(j.get("locationsText", "")).lower():
            pw.append({"title": j.get("title"), "path": j.get("externalPath"),
                       "posted": j.get("postedOn")})
    if off + 20 >= d.get("total", 0):
        break
out["pwc"] = pw

with open(os.path.join(RUN, "p2a-enum.json"), "w") as fh:
    json.dump(out, fh, indent=1, sort_keys=True)
for k, v in out.items():
    print(k, len(v) if isinstance(v, list) else v)
