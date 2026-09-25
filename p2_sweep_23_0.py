#!/usr/bin/env python3
"""Final sweep: date-sorted SF new pages + MBS target-domain titles + full RTX SG walk."""
import glob
import json
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
corpus = ""
for f in ["/home/kavin/obsidian-vault/Master_List.md"] + glob.glob("/home/kavin/obsidian-vault/Scans/*.md"):
    corpus += open(f, encoding="utf-8", errors="ignore").read()


def norm(s):
    s = (s or "").lower().replace("&amp;", "&")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


CN = norm(corpus)
TARGET = re.compile(r"software|engineer|developer|data|machine learning|ml\b|ai\b|algorithm|"
                    r"robotic|embedded|electrical|electronic|quant|research|cyber|security|"
                    r"programmer|scientist", re.I)
BAD = re.compile(r"intern|internship|senior|manager|director|lead\b|principal|staff|vp\b|"
                 r"head of|consultant|technician|tax|audit", re.I)

fix = json.load(open(RUN + "/phase2_fix.json"))
print("=== SF date-sorted new pages (grad/intern/entry relevant) ===")
for label in ("sf_singtel_new", "sf_synapxe_new", "sf_gic_new", "sf_ey_new", "sf_kpmg_search"):
    rec = fix.get(label) or {}
    titles = rec.get("titles") or []
    seen = []
    for t in titles:
        if t not in seen:
            seen.append(t)
    print(f"\n-- {label} status={rec.get('status')} unique_titles={len(seen)}")
    for t in seen[:30]:
        print("    ", t[:110])

print("\n=== MBS target-domain SG titles ===")
for j in (fix.get("wd_mbs") or {}).get("jobs") or []:
    t = j.get("title") or ""
    if TARGET.search(t) and not BAD.search(t):
        n = norm(t)
        mark = "tracked" if n in CN else "NEW?"
        print(f"  [{mark}] {t[:100]} | {j.get('posted')} | {j.get('path')}")

print("\n=== RTX/Collins full SG walk ===")
payload = {"lang": "en_global", "deviceType": "desktop", "country": "global",
           "pageName": "search-results", "ddoKey": "refineSearch", "sortBy": "",
           "subsearch": "", "from": 0, "jobs": True, "counts": True,
           "all_fields": ["category", "country", "state", "city", "type"],
           "size": 200, "clicks": 0, "isSliderEnable": False, "pageId": "page20",
           "siteType": "external", "keywords": "", "global": False,
           "selected_fields": {"country": ["Singapore"]},
           "sort": [{"order": "desc", "field": "dateCreated"}], "locationData": {}}
req = urllib.request.Request("https://careers.rtx.com/widgets",
                            data=json.dumps(payload).encode(),
                            headers={"Content-Type": "application/json", "User-Agent": UA,
                                     "Referer": "https://careers.rtx.com/"})
try:
    d = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
    data = d.get("refineSearch") or {}
    jobs = ((data.get("data") or {}).get("jobs")) or data.get("jobs") or []
    print("RTX SG total:", data.get("totalHits"), "rows:", len(jobs))
    for x in jobs:
        t = x.get("title") or ""
        n = norm(t)
        mark = "tracked" if n in CN else "NEW?"
        if TARGET.search(t) or re.search(r"graduate|associate|trainee|junior", t, re.I):
            print(f"  [{mark}] {t[:100]} | {x.get('city')} | {x.get('postedDate')} | {x.get('jobId')}")
except Exception as e:  # noqa
    print("RTX phenom failed:", e)
