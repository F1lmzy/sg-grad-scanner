#!/usr/bin/env python3
"""Fetch posting details for Phase-3 candidate verification (run 2026-09-22-6).

Usage: python3 p2_detail_22_6.py <RUN_DIR>
Writes <RUN_DIR>/details.json ; prints compact summaries.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def fetch(url, headers=None, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:250]


out = {}

# ---- NCS SmartRecruiters posting detail ----
for label, pid in [("ncs_junior_cloud_cc", "6000000000959216"),
                   ("ncs_assoc_cyber_grc", "6000000001093332"),
                   ("ncs_eg_junior_ds", "6000000001418925"),
                   ("ncs_ai_swe_nucleus", "6000000001420031")]:
    st, body = fetch(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings/{pid}")
    rec = {"status": st, "error": None}
    if st == 200:
        d = json.loads(body)
        ad = d.get("jobAd") or {}
        sections = ad.get("sections") or {}
        txt = " ".join((sections.get(k) or {}).get("text", "") for k in sections)
        txt = re.sub(r"<[^>]+>", " ", txt)
        txt = re.sub(r"&nbsp;?", " ", txt)
        txt = re.sub(r"\s+", " ", txt)
        rec.update({"name": d.get("name"),
                    "type": (d.get("typeOfEmployment") or {}).get("label"),
                    "exp": (d.get("experienceLevel") or {}).get("label"),
                    "released": d.get("releasedDate"),
                    "loc": json.dumps(d.get("location")),
                    "text_len": len(txt),
                    "text": txt[:2600]})
    else:
        rec["error"] = f"HTTP {st}: {body[:200]}"
    out[label] = rec

# ---- Shopee job detail ----
SHOPEE_IDS = {"shopee_elec_engineer_spx": "J02174233",
              "shopee_assoc_product_dev": "J02178795",
              "shopee_assoc_ai_automation": "J02156744",
              "shopee_backend_search_2027": "J02192133"}
for label, jid in SHOPEE_IDS.items():
    rec = {"id": jid, "variants": []}
    for u in [f"https://ats.workatsea.com/ats/api/v1/user/job/detail/?job_id={jid}",
              f"https://ats.workatsea.com/ats/api/v1/user/job/detail/?job_id={jid}&from_career=true",
              f"https://ats.workatsea.com/ats/api/v1/user/job/?job_id={jid}"]:
        st, body = fetch(u, headers={"Referer": "https://careers.shopee.sg/"})
        rec["variants"].append({"url": u, "status": st, "head": body[:600], "len": len(body)})
        if st == 200 and body.strip().startswith("{"):
            break
    out[label] = rec

# ---- Singtel job pages (HTML text) ----
SINGTEL = {"singtel_tac_maintenance": "/job/Associate-Engineer%2C-TAC%2C-Maintenance-%28Networks%29-Sing/1331860766/",
           "singtel_satellite": "/job/Associate-Engineer%2C-Satellite-Sing/1360187066/"}
for label, path in SINGTEL.items():
    st, body = fetch("https://groupcareers.singtel.com" + path)
    txt = re.sub(r"<script.*?</script>", " ", body, flags=re.S | re.I)
    txt = re.sub(r"<style.*?</style>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"&amp;", "&", txt)
    txt = re.sub(r"\s+", " ", txt)
    out[label] = {"status": st, "len": len(txt), "text": txt[:2600]}

# ---- Singtel SF listing pagination (q=Associate Engineer) ----
paged = []
for start in (0, 25, 50, 75):
    st, body = fetch("https://groupcareers.singtel.com/search/?q=Associate%20Engineer"
                     f"&locationsearch=Singapore&num=25&startrow={start}")
    rows = []
    for m in re.finditer(r'href="(/job/[^"]+)"[^>]*>(.*?)</a>', body, re.S | re.I):
        t = re.sub(r"<[^>]+>", " ", m.group(2))
        t = re.sub(r"\s+", " ", re.sub(r"&amp;", "&", t)).strip()
        if len(t) > 3:
            rows.append({"title": t[:120], "path": m.group(1)})
    paged.append({"startrow": start, "status": st, "n": len(rows), "rows": rows})
out["singtel_paged"] = paged

# ---- RTX / Pratt & Whitney Associate Line Support Engineer ----
for label, u in [("rtx_01870730_1", "https://careers.rtx.com/global/en/job/01870730/"
                                    "Associate-Line-Support-Engineer"),
                 ("rtx_01870730_2", "https://careers.rtx.com/global/en/job/01870730")]:
    st, body = fetch(u)
    txt = re.sub(r"<script.*?</script>", " ", body, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    out[label] = {"status": st, "len": len(txt), "text": txt[:1200]}

# ---- workday detail for Rockwell / Alcon (path from phase2 json) ----
p2 = json.load(open(os.path.join(RUN, "phase2_api.json")))["sources"]


def wd_detail(label, host, tenant, site, path):
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    st, body = fetch(base + path, headers={"Accept": "application/json",
                                           "Referer": f"https://{host}/en-US/{site}"})
    rec = {"status": st, "path": path, "error": None}
    if st == 200:
        try:
            d = json.loads(body).get("jobPostingInfo") or {}
            txt = re.sub(r"<[^>]+>", " ", d.get("jobDescription") or "")
            txt = re.sub(r"\s+", " ", txt)
            rec.update({"title": d.get("title"), "loc": d.get("location"),
                        "start": d.get("startDate"), "posted": d.get("postedOn"),
                        "time": d.get("timeType"), "id": d.get("jobReqId"),
                        "text": txt[:1800]})
        except Exception as e:  # noqa
            rec["error"] = f"parse: {e}"[:200]
    else:
        rec["error"] = f"HTTP {st}: {body[:200]}"
    out[label] = rec


for j in (p2.get("rockwell_workday", {}).get("jobs") or []):
    if j.get("title") == "Associate Project Engineer (Electrical)":
        wd_detail("rockwell_ape", "rockwellautomation.wd1.myworkdayjobs.com",
                  "rockwellautomation", "External_Rockwell_Automation", j["path"])
        break
for j in (p2.get("alcon_workday", {}).get("jobs") or []):
    if "Mechanical Equipment" in (j.get("title") or ""):
        wd_detail("alcon_mech_equip", "alcon.wd5.myworkdayjobs.com", "alcon",
                  "careers_alcon", j["path"])
        break

with open(os.path.join(RUN, "details.json"), "w") as f:
    json.dump(out, f, indent=1)

for k, v in out.items():
    if k == "singtel_paged":
        print("singtel_paged:", [(p["startrow"], p["n"]) for p in v])
        continue
    if "variants" in v:
        print(k, [(x["status"], x["len"]) for x in v["variants"]])
        continue
    print(k, v.get("status"), v.get("type") or v.get("time") or "", v.get("name") or v.get("title") or "",
          v.get("error") or "")
