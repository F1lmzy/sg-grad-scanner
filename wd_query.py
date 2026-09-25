#!/usr/bin/env python3
"""Query Workday CXS JSON API for a tenant/site, filter by search text."""
import sys, json, urllib.request

def wd(host, tenant, site, search="", limit=20, offset=0):
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"appliedFacets": {}, "limit": limit, "offset": offset, "searchText": search}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    })
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode())

if __name__ == "__main__":
    host, tenant, site = sys.argv[1], sys.argv[2], sys.argv[3]
    search = sys.argv[4] if len(sys.argv) > 4 else ""
    try:
        d = wd(host, tenant, site, search)
        posts = d.get("jobPostings", [])
        print("TOTAL", d.get("total"))
        for p in posts:
            print("|", p.get("title"), "|", (p.get("locationsText") or ""), "|", p.get("externalPath"), "|", p.get("postedOn"))
    except Exception as e:
        print("ERROR", type(e).__name__, e)
