#!/usr/bin/env python3
"""More 2B own-domain probes. argv[1]=out json."""
import json, sys, urllib.request, urllib.error

OUT = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
URLS = {
    "astar_sf_api1": "https://careers.a-star.edu.sg/services/jobs?q=&locationsearch=Singapore&limit=50",
    "astar_sf_api2": "https://careers.a-star.edu.sg/api/jobs?q=&locationsearch=Singapore",
    "astar_search_json": "https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore&format=json",
    "aiper_careers": "https://www.aiper.com/careers",
    "aiper_home": "https://www.aiper.com/",
    "airetec_http": "http://airetec.com.sg/",
    "airetec_com": "https://www.airetec.com.sg/careers",
    "ilaser": "https://www.ilaser.com.sg/",
    "marco_polo": "https://www.marcopoloshipyard.com/",
}
out = {}
for k, u in URLS.items():
    rec = {"url": u, "status": None, "error": None, "text": ""}
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            u, headers={"User-Agent": UA, "Accept": "*/*"}), timeout=30)
        rec["status"] = r.status
        rec["text"] = r.read().decode("utf-8", errors="ignore")[:2500]
    except urllib.error.HTTPError as e:
        rec["status"] = e.code
        rec["error"] = e.read().decode(errors="ignore")[:150]
    except Exception as e:
        rec["error"] = str(e)[:180]
    out[k] = rec
    print(k, rec["status"], (rec["error"] or "")[:80], "len", len(rec["text"]))
json.dump(out, open(OUT, "w"), indent=1)
