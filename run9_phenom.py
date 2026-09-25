#!/usr/bin/env python3
"""Phenom /widgets search probes + Shopee and TikTok own-API probes."""
import json
import os
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def req(url, headers=None, data=None, timeout=45, method=None):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}

PHENOM = {
    "exyte": ("careers.exyte.net", "exyte.net", "en_global"),
    "hcltech": ("careers.hcltech.com", "hcltech.com", "en_global"),
    "tuvsud": ("jobs.tuvsud.com", "tuvsud.com", "en_US"),
    "roche": ("careers.roche.com", "roche.com", "en_global"),
    "rtx": ("careers.rtx.com", "rtx.com", "en_global"),
    "collins": ("careers.rtx.com", "rtx.com", "en_global"),
}

for label, (host, domain, lang) in PHENOM.items():
    payload = {
        "lang": lang, "deviceType": "desktop", "country": "global",
        "pageName": "search-results", "ddoKey": "refineSearch", "sortBy": "",
        "subsearch": "", "from": 0, "jobs": True, "counts": True,
        "all_fields": ["category", "country", "state", "city", "type"],
        "size": 100, "clicks": 0, "isSliderEnable": False, "pageId": "page20",
        "siteType": "external", "keywords": "graduate", "global": False,
        "selected_fields": {"country": ["Singapore"]}, "sort": [{"order": "", "field": ""}],
        "locationData": {},
    }
    st, body = req(f"https://{host}/widgets", headers={"Content-Type": "application/json",
                                                       "Referer": f"https://{host}/"},
                   data=json.dumps(payload).encode())
    rec = {"status": st, "error": None, "total": None, "jobs": [], "head": body[:300]}
    if st == 200:
        try:
            d = json.loads(body)
            data = d.get("refineSearch") or d.get("data") or {}
            rec["total"] = data.get("totalHits")
            for j in (data.get("data") or {}).get("jobs", []) or data.get("jobs", []):
                rec["jobs"].append({"title": j.get("title"), "city": j.get("city"),
                                    "country": j.get("country"), "id": j.get("jobId") or j.get("reqId"),
                                    "posted": j.get("postedDate"), "url": j.get("jobSeqNo"),
                                    "type": j.get("type")})
        except Exception as e:  # noqa
            rec["error"] = f"parse: {e}"[:200]
    out["phenom_" + label] = rec
    print(f"phenom_{label} status={st} total={rec['total']} jobs={len(rec['jobs'])} err={rec['error']}")

# --- Shopee own API probes
shopee = {}
for u, hdr in [
    ("https://careers.shopee.sg/api/v1/search/job/posts?limit=20&offset=0", {"Referer": "https://careers.shopee.sg/"}),
    ("https://careers.shopee.sg/api/v1/job/list?limit=20&offset=0", {"Referer": "https://careers.shopee.sg/"}),
]:
    st, body = req(u, headers=hdr)
    shopee[u] = {"status": st, "head": body[:300]}
    print("shopee", u, st, body[:160].replace("\n", " "))
out["shopee_probe"] = shopee

# --- TikTok API probes
tt = {}
payload = {"keyword": "graduate", "limit": 50, "offset": 0, "job_category_id_list": [],
           "location_code_list": ["CT_163"], "subject_id_list": [], "recruitment_id_list": []}
for host in ("careers.tiktok.com", "lifeattiktok.com", "jobs.bytedance.com"):
    u = f"https://{host}/api/v1/search/job/posts"
    st, body = req(u, headers={"Content-Type": "application/json", "Referer": f"https://{host}/"},
                   data=json.dumps(payload).encode())
    tt[host] = {"status": st, "head": body[:200]}
    print("tiktok", host, st, body[:160].replace("\n", " "))
out["tiktok_probe"] = tt

json.dump(out, open(os.path.join(RUN, "phenom_shopee_tt.json"), "w"), indent=1)
print("wrote phenom_shopee_tt.json")
