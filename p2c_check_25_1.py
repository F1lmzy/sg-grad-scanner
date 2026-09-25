#!/usr/bin/env python3
"""Phase-2C: recurring-portal checks (alcon, kla, gic, ailytics, espressif, vsmc) + accenture sanity."""
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def req(url, headers=None, data=None, timeout=35, method=None):
    h = {"User-Agent": UA, "Accept": "text/html,application/json,*/*"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


def workday(host, tenant, site, queries):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "Referer": f"https://{host}/en-US/{site}"}
    rows, total = [], None
    for q in queries:
        code, body = req(base + "/jobs", headers=hdr,
                         data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0,
                                          "searchText": q}).encode())
        if code != 200:
            return {"http": code, "error": str(body)[:200]}
        d = json.loads(body)
        total = d.get("total", total)
        for j in d.get("jobPostings", []):
            if "singapore" in str(j.get("locationsText", "")).lower():
                rows.append({"t": j.get("title"), "l": j.get("locationsText"), "p": j.get("postedOn"),
                             "x": j.get("externalPath")})
    return {"http": 200, "total": total, "sg_rows": rows}


out = {}
out["accenture"] = workday("accenture.wd103.myworkdayjobs.com", "accenture", "AccentureCareers",
                           ["Singapore"])
out["alcon"] = workday("alcon.wd5.myworkdayjobs.com", "alcon", "careers_alcon",
                       ["Singapore", "Singapore associate", "Singapore engineer"])
out["kla"] = workday("kla.wd1.myworkdayjobs.com", "kla", "Search",
                     ["Singapore", "Singapore engineer"])

for name, url in [("gic", "https://careers.gic.com.sg/search/?q=&locationsearch=Singapore"),
                  ("ailytics", "https://www.ailytics.ai/careers/junior-devops-engineer-deployment-networking"),
                  ("espressif", "https://www.espressif.com/en/join-us/job-search?field_job_classification_tid%5B0%5D=2563"),
                  ("vsmc", "https://vsmc.applyourjobs.com/")]:
    code, body = req(url)
    titles = sorted(set(re.findall(r"Job Title[:\s]*([^<\n]{4,80})", body or "")))[:15]
    out[name] = {"http": code, "bytes": len(body or ""),
                 "titles": titles,
                 "grad_words": [w for w in ("Graduate", "Junior", "Associate", "Fresh") if w.lower() in (body or "").lower()]}

json.dump(out, open(os.path.join(RUN, "p2c-results.json"), "w"), indent=1, sort_keys=True)
for k, v in out.items():
    print(k, json.dumps(v, ensure_ascii=False)[:500], "\n")
