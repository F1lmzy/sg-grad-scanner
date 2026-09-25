#!/usr/bin/env python3
"""Fetch Shopee JD detail + NCS req detail for run 2026-09-23-0."""
import json
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def fetch(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json", "Accept-Language": "en-SG,en;q=0.9"}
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
for jid in ("J02044472", "J02156744", "J02059357", "J02186085", "J02169839"):
    st, body = fetch(f"https://ats.workatsea.com/ats/api/v1/user/job/?job_id={jid}",
                     headers={"Referer": "https://careers.shopee.sg/"})
    rec = {"status": st}
    if st == 200:
        d = (json.loads(body).get("data") or {})
        txt = re.sub(r"<[^>]+>", "\n", d.get("job_description") or "")
        txt = re.sub(r"&nbsp;?", " ", txt)
        txt = re.sub(r"&amp;", "&", txt)
        txt = re.sub(r"\n\s*\n+", "\n", txt)
        rec.update({"name": d.get("job_name"), "city": d.get("city_id"),
                    "dept": d.get("department_id"), "emp": d.get("employment_id"),
                    "region": d.get("region_id"), "desc": txt.strip()[:2500],
                    "total": d.get("total_count")})
    out[jid] = rec
    print(f"\n===== {jid} {rec.get('name')} | status={st} city={rec.get('city')} "
          f"emp={rec.get('emp')} dept={rec.get('dept')}")
    print((rec.get("desc") or "")[:1400])

# NCS reqs via SmartRecruiters
for rid in ("6000000001428909", "6000000001420031"):
    st, body = fetch(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings/{rid}")
    rec = {"status": st}
    if st == 200:
        d = json.loads(body)
        jd = d.get("jobAd") or {}
        sections = jd.get("sections") or {}
        text = "\n".join(
            (sections.get(k) or {}).get("text", "") for k in
            ("companyDescription", "jobDescription", "qualifications", "additionalInformation"))
        text = re.sub(r"<[^>]+>", "\n", text)
        text = re.sub(r"\n\s*\n+", "\n", text)
        rec.update({"name": d.get("name"), "loc": d.get("location"),
                    "type": (d.get("typeOfEmployment") or {}).get("label"),
                    "exp": (d.get("experienceLevel") or {}).get("label"),
                    "released": d.get("releasedDate"), "text": text.strip()[:2500],
                    "apply": d.get("applyUrl"), "ref": d.get("ref"),
                    "postingUrl": d.get("postingUrl")})
    out["ncs_" + rid] = rec
    print(f"\n===== NCS {rid} {rec.get('name')} | status={st} type={rec.get('type')} "
          f"exp={rec.get('exp')} released={rec.get('released')}")
    print("loc:", json.dumps(rec.get("loc")))
    print((rec.get("text") or body[:300])[:1500])
    print("apply:", rec.get("apply"))

json.dump(out, open(RUN + "/detail_23_0.json", "w"), indent=1)
print("\nwrote detail_23_0.json")
