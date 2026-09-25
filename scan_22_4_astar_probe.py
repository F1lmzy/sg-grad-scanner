#!/usr/bin/env python3
"""Probe A*STAR SF board URL variants for an enumerable listing (argv[1]=run dir)."""
import html as H
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

VARIANTS = [
    "https://careers.a-star.edu.sg/search/?q=&sortColumn=referencedate&sortDirection=desc",
    "https://careers.a-star.edu.sg/search/?q=&jobRecordsPerPage=100",
    "https://careers.a-star.edu.sg/search/?q=&jobRecordsPerPage=100&startrow=0",
    "https://careers.a-star.edu.sg/search/?q=&rss=1",
    "https://careers.a-star.edu.sg/search/?q=&sortColumn=referencedate&sortDirection=desc&startrow=10",
    "https://careers.a-star.edu.sg/search/?q=junior",
    "https://careers.a-star.edu.sg/search/?q=graduate",
    "https://careers.a-star.edu.sg/search/?q=engineer&startrow=0",
]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                              "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                                              "Accept-Language": "en-SG,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}
for u in VARIANTS:
    st, body = fetch(u)
    titles = re.findall(r'class="jobTitle-link"[^>]*>(.*?)</a>', body, re.S)
    titles2 = re.findall(r'href="(/[^"]*/job/[^"]+)"', body)
    total = re.search(r"1 to (\d+) of (\d+) results", re.sub(r"<[^>]+>", " ", body))
    out[u] = {"status": st, "bytes": len(body), "titles": len(titles),
              "job_links": len(titles2), "total": total.groups() if total else None}
    print(st, len(body), "titles", len(titles), "links", len(titles2),
          "total", total.groups() if total else None, "::", u)
    if titles:
        for t in titles[:12]:
            print("     ", re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t))).strip())

json.dump(out, open(os.path.join(RUN, "astar_probe.json"), "w"), indent=1)
