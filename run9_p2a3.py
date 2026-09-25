#!/usr/bin/env python3
"""GF Eightfold pcsx walk + Phenom retry (hcltech/tuvsud) + Arup/EY SF row counts."""
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def req(url, headers=None, data=None, timeout=45):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
         "Accept-Language": "en-SG,en;q=0.9"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}

# ---- GF Eightfold pcsx
gf_jobs = []
err = None
for start in range(0, 200, 10):
    st, body = req(f"https://careers.gf.com/api/pcsx/search?domain=globalfoundries.com"
                   f"&query=&location=Singapore&start={start}&sort_by=relevance&hl=en")
    if st != 200:
        err = f"HTTP {st} start={start}: {body[:150]}"
        break
    try:
        j = json.loads(body)
    except Exception as e:  # noqa
        err = f"parse start={start}: {e}"[:150]
        break
    data = j.get("data") or {}
    positions = data.get("positions") or []
    total = data.get("count")
    for p in positions:
        gf_jobs.append({"id": p.get("id"), "name": p.get("name"),
                        "loc": (p.get("location") or ""), "posted": p.get("postedTs"),
                        "dept": p.get("department"), "workType": p.get("workLocationType")})
    if not positions or (total and len(gf_jobs) >= total):
        out["gf_total"] = total
        break
    out["gf_total"] = total
out["gf"] = {"jobs": gf_jobs, "error": err, "count": len(gf_jobs)}
print("GF jobs", len(gf_jobs), "total", out.get("gf_total"), err or "")

# ---- Phenom retry with country facet variants
for label, (host, domain, lang) in {
    "hcltech": ("careers.hcltech.com", "hcltech.com", "en_global"),
    "tuvsud": ("jobs.tuvsud.com", "tuvsud.com", "en_US"),
}.items():
    recs = []
    for sel in ({"country": ["Singapore"]}, {},):
        payload = {"lang": lang, "deviceType": "desktop", "country": "global",
                   "pageName": "search-results", "ddoKey": "refineSearch", "sortBy": "",
                   "subsearch": "", "from": 0, "jobs": True, "counts": True,
                   "all_fields": ["category", "country", "state", "city"],
                   "size": 100, "clicks": 0, "isSliderEnable": False, "pageId": "page20",
                   "siteType": "external", "keywords": "graduate",
                   "selected_fields": sel, "sort": [{"order": "", "field": ""}],
                   "locationData": {}}
        st, body = req(f"https://{host}/widgets", headers={"Content-Type": "application/json",
                                                           "Referer": f"https://{host}/"},
                       data=json.dumps(payload).encode())
        ok = False
        try:
            j = json.loads(body)
            data = j.get("refineSearch") or {}
            n = data.get("totalHits")
            js = ((data.get("data") or {}).get("jobs") or [])[:40]
            recs.append({"sel": sel, "status": st, "total": n,
                         "jobs": [{"t": x.get("title"), "c": x.get("city"), "co": x.get("country"),
                                   "id": x.get("jobId")} for x in js]})
            ok = True
            print(f"{label} sel={sel} total={n} n={len(js)}")
            for x in js:
                print("    ", x.get("jobId"), "|", x.get("city"), "|", x.get("country"), "|", x.get("title"))
        except Exception:
            recs.append({"sel": sel, "status": st, "raw": body[:200]})
            print(f"{label} sel={sel} status={st} nonjson: {body[:120]}")
    out["phenom2_" + label] = recs

# ---- Arup / EY SF rows
for label, url in {"arup": "https://jobs.arup.com/search/?q=graduate&locationsearch=Singapore",
                   "ey": "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc"}.items():
    st, body = req(url)
    rows = re.findall(r'<tr class="data-row">', body)
    out["sf_" + label] = {"status": st, "rows": len(rows), "len": len(body)}
    print(label, "status", st, "data-rows", len(rows), "len", len(body))
    titles = re.findall(r'class="jobTitle-link"[^>]*>(.*?)</a>', body, re.S)
    for t in titles[:25]:
        print("    ", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t)).strip()[:110])
    out["sf_" + label]["titles"] = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t)).strip()[:120] for t in titles]

json.dump(out, open(os.path.join(RUN, "phase2a_api3.json"), "w"), indent=1)
print("wrote phase2a_api3.json")
