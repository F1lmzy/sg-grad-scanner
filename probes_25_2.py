#!/usr/bin/env python3
"""Second-phase targeted probes: date-sorted SF boards, Shopee ATS, TikTok,
A*STAR, HCLTech phenom shape, Goldman API discovery. Writes probes.json."""
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
out = {}


def get(url, headers=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, headers=h)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def post(url, payload, headers=None, timeout=45):
    h = {"User-Agent": UA, "Content-Type": "application/json",
         "Accept": "application/json"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=h,
                               method="POST")
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def txt(html):
    t = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"&amp;", "&", t)
    t = re.sub(r"&nbsp;?", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---- 1. Singtel date-sorted own SF board ----
u = ("https://groupcareers.singtel.com/search/?q=&locationsearch=Singapore"
     "&sortColumn=referencedate&sortDirection=desc&num=100")
code, body = get(u)
rows = []
for m in re.finditer(r'href="([^"]*?/job/[^"]+?/(\d+)/?)"[^>]*>(.*?)</a>', body, flags=re.S | re.I):
    rows.append({"id": m.group(2), "title": txt(m.group(3))[:120], "path": m.group(1)})
# dedupe + pull the visible date next to each link
flat = txt(body)
out["singtel_date"] = {"http": code, "n": len(rows), "jobs": rows[:60],
                       "text_head": flat[:1200]}

# ---- 2. NCS location shape ----
code, body = get("https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=5")
out["ncs_shape"] = {"http": code, "sample": body[:1200]}

# ---- 3. Shopee ATS ----
code, body = get("https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=20&offset=0")
out["shopee_raw"] = {"http": code, "head": body[:800]}
code2, body2 = get("https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=20&offset=0&city_id=25")
out["shopee_city"] = {"http": code2, "head": body2[:800]}

# ---- 4. TikTok lifeattiktok ----
for label, url, payload in [
    ("tt_life", "https://lifeattiktok.com/api/v1/search/job/posts",
     {"keyword": "graduate", "limit": 30, "offset": 0, "job_category_id_list": [],
      "location_code_list": ["CT_163"]}),
    ("tt_careers", "https://careers.tiktok.com/api/v1/search/job/posts",
     {"keyword": "graduate", "limit": 30, "offset": 0, "job_category_id_list": [],
      "location_code_list": ["CT_163"]}),
]:
    code, body = post(url, payload, headers={"website-path": "/en",
                                             "Referer": "https://careers.tiktok.com/search?location=Singapore"})
    out[label] = {"http": code, "head": body[:600]}

# ---- 5. A*STAR SF board ----
for q in ["junior", "graduate"]:
    u = f"https://careers.a-star.edu.sg/search/?q={q}&locationsearch=Singapore&num=100"
    code, body = get(u)
    rows = [{"id": m.group(2), "title": txt(m.group(3))[:120]}
            for m in re.finditer(r'href="([^"]*?/job/[^"]+?/(\d+)[^"]*?)"[^>]*>(.*?)</a>',
                                 body, flags=re.S | re.I)]
    out[f"astar_{q}"] = {"http": code, "n": len(rows), "jobs": rows[:60],
                         "text_head": txt(body)[:500]}

# ---- 6. Arup SF board ----
u = "https://jobs.arup.com/search/?q=&locationsearch=Singapore&num=100"
code, body = get(u)
rows = [{"id": m.group(2), "title": txt(m.group(3))[:120]}
        for m in re.finditer(r'href="([^"]*?/job/[^"]+?/(\d+)/?)"[^>]*>(.*?)</a>',
                             body, flags=re.S | re.I)]
out["arup"] = {"http": code, "n": len(rows), "jobs": rows[:40], "text_head": txt(body)[:600]}

# ---- 7. HCLTech phenom LIST view shape ----
facet = urllib.parse.quote(json.dumps({"custCountryRegion": ["Singapore"]}))
u = (f"https://careers.hcltech.com/search/?q=&locationsearch=&searchResultView=LIST"
     f"&facetFilters={facet}&pageNumber=0")
code, body = get(u)
out["hcltech"] = {"http": code, "len": len(body),
                  "hrefs": sorted(set(re.findall(r'href="([^"]*)"', body)))[:60],
                  "text_head": txt(body)[:1200]}

# ---- 8. Exyte phenom ----
facet = urllib.parse.quote(json.dumps({"custCountryRegion": ["Singapore"]}))
u = (f"https://careers.exyte.net/search/?q=&locationsearch=Singapore&searchResultView=LIST"
     f"&facetFilters={facet}&pageNumber=0")
code, body = get(u)
out["exyte2"] = {"http": code, "len": len(body),
                 "hrefs": sorted(set(re.findall(r'href="([^"]*)"', body)))[:60],
                 "text_head": txt(body)[:1200]}

# ---- 9. Goldman API discovery ----
for u in ["https://higher.gs.com/api/v1/jobs?LOCATION=Singapore&limit=20",
          "https://higher.gs.com/api/search?LOCATION=Singapore",
          "https://higher.gs.com/api/roles?LOCATION=Singapore"]:
    code, body = get(u)
    out["gs_" + u.rsplit("/", 1)[-1][:30]] = {"http": code, "head": body[:200]}

# ---- 10. Accenture workday retry with GET-ish POST ----
base = "https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers/jobs"
code, body = post(base, {"appliedFacets": {}, "limit": 20, "offset": 0,
                         "searchText": "Singapore"},
                  headers={"Referer": "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers"})
out["accenture"] = {"http": code, "head": body[:600]}

json.dump(out, open(os.path.join(RUN, "probes.json"), "w"), indent=1)
print("WROTE probes.json")
for k, v in out.items():
    print(f"{k:22s} http={v.get('http')} n={v.get('n') or v.get('len') or '-'}")
