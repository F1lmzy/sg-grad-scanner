#!/usr/bin/env python3
"""Direct ATS slug probes + own-domain probes. argv[1]=out json."""
import json, sys, urllib.request, urllib.error

OUT = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
URLS = {
    "abaxx_gh_abaxxtech": "https://boards-api.greenhouse.io/v1/boards/abaxxtech/jobs",
    "abaxx_gh_abaxx": "https://boards-api.greenhouse.io/v1/boards/abaxx/jobs",
    "abaxx_lever": "https://api.lever.co/v0/postings/abaxx?mode=json",
    "abaxx_workable": "https://apply.workable.com/api/v1/widget/accounts/abaxx",
    "abaxx_ashby": "https://api.ashbyhq.com/posting-api/job-board/abaxx",
    "abaxx_www": "https://www.abaxx.tech/",
    "abaxx_sitemap": "https://abaxx.tech/sitemap.xml",
    "amphenol_gh": "https://boards-api.greenhouse.io/v1/boards/amphenol/jobs",
    "amphenol_careers": "https://www.amphenol-cs.com/careers",
    "astar_search": "https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore",
    "xiaomi_careers": "https://careers.xiaomi.com/",
}
out = {}
for k, u in URLS.items():
    rec = {"url": u, "status": None, "error": None, "text": ""}
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            u, headers={"User-Agent": UA, "Accept": "*/*"}), timeout=35)
        rec["status"] = r.status
        rec["text"] = r.read().decode("utf-8", errors="ignore")[:3000]
    except urllib.error.HTTPError as e:
        rec["status"] = e.code
        rec["error"] = e.read().decode(errors="ignore")[:200]
    except Exception as e:
        rec["error"] = str(e)[:180]
    out[k] = rec
    print(k, rec["status"], rec["error"] or "", "len", len(rec["text"]))
json.dump(out, open(OUT, "w"), indent=1)
