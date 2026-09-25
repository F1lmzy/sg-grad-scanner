#!/usr/bin/env python3
"""Fetch candidate JDs: NCS ServiceNow dev + Cyber dev eng, Accenture Strategy Analyst."""
import json
import os
import re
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


def get(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9"}
    if headers:
        h.update(headers)
    try:
        resp = urllib.request.urlopen(urllib.request.Request(url, headers=h),
                                      timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:500]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def clean(s):
    t = re.sub(r"<script.*?</script>", " ", s, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"&amp;", "&", t)
    t = re.sub(r"&nbsp;?", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# find NCS ids
jobs = []
off = 0
while off < 600:
    code, body = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}")
    if code != 200:
        break
    c = json.loads(body).get("content", [])
    if not c:
        break
    jobs += c
    off += 100

targets = {}
for j in jobs:
    nm = (j.get("name") or "")
    if "ServiceNow" in nm or "Tenable" in nm:
        targets[j.get("refNumber") or j.get("id")] = j

out = {}
for ref, j in targets.items():
    pid = j["id"]
    code, body = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings/{pid}")
    jd = {}
    if code == 200 and body.strip().startswith("{"):
        d = json.loads(body)
        jd = {
            "name": d.get("name"), "ref": d.get("refNumber"),
            "released": d.get("releasedDate"),
            "location": (d.get("location") or {}).get("fullLocation"),
            "type": (d.get("typeOfEmployment") or {}).get("label"),
            "exp": (d.get("experienceLevel") or {}).get("label"),
            "url": f"https://jobs.smartrecruiters.com/NCS3/{pid}",
            "own_url": f"https://www.ncs.co/careers/job-details/?jobSource=sm&jobId={pid}",
            "text": clean(json.dumps(d.get("jobAd", {})))[:4000],
        }
    else:
        jd = {"error": f"HTTP {code}", "head": body[:300]}
    out[ref] = jd
    print("\n#####", ref, j.get("name"), jd.get("released"), jd.get("type"), jd.get("exp"))
    print("   ", (jd.get("text") or jd.get("error"))[:1800])

# Accenture Strategy Analyst R00356361
code, body = get("https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers/job/Singapore/Strategy-Analyst_R00356361")
out["accenture_R00356361"] = {"http": code, "text": clean(body)[:3000]}
code2, body2 = get("https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers/job/Singapore/Strategy-Analyst_R00356361")
out["accenture_R00356361_api"] = {"http": code2, "text": clean(body2)[:3000]}
print("\n##### ACCENTURE Strategy Analyst", code, code2)
print(clean(body2)[:1500] or clean(body)[:1500])

json.dump(out, open(os.path.join(RUN, "jds.json"), "w"), indent=1)
print("\nWROTE jds.json")
